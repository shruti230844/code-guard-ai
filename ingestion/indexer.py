"""v2 knowledge-base indexer: full build and INCREMENTAL updates.

Incremental update after a push:
  1. fetch the clone and move it to the new HEAD
  2. `git diff --name-status -M <last_indexed_sha> <HEAD>`
       A/M → re-chunk that file only     D → delete its chunks
       R   → delete old path, index new path
  3. index commits in <last>..<HEAD> (one chunk per changed file)
  4. refresh PRs/issues updated since the last run (GitHub API)
  5. store the new last_indexed_sha
Unchanged chunks are never re-embedded (chunk ids contain a content hash).
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from backend.config import Settings
from backend.redact import git_auth_args, redact
from database.db import Database, utcnow
from ingestion.chunkers import Chunk, chunk_file, commit_chunks, should_index
from rag.store import sanitize_metadata

logger = logging.getLogger(__name__)
_index_lock = threading.Lock()


class GitRepo:
    """Minimal git wrapper around a local clone."""

    def __init__(self, path: Path, token: str = ""):
        self.path = Path(path)
        self.token = token

    def git(self, *args: str, check: bool = True) -> str:
        result = subprocess.run(
            ["git", *git_auth_args(self.token), "-C", str(self.path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if check and result.returncode != 0:
            raise RuntimeError(redact(f"git {' '.join(args)} failed: {result.stderr.strip()[:500]}"))
        return result.stdout

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def is_ancestor(self, old: str, new: str) -> bool:
        result = subprocess.run(
            ["git", "-C", str(self.path), "merge-base", "--is-ancestor", old, new], capture_output=True
        )
        return result.returncode == 0

    def tracked_files(self) -> list[str]:
        return [line for line in self.git("ls-files").splitlines() if line.strip()]

    def read(self, rel_path: str) -> str | None:
        full = self.path / rel_path
        try:
            if full.stat().st_size > 200_000:
                return None
            data = full.read_bytes()
        except OSError:
            return None
        if b"\x00" in data[:4096]:
            return None
        return data.decode("utf-8", errors="replace")

    def changes(self, old: str, new: str) -> list[tuple[str, str, str | None]]:
        """[(status, path, old_path_for_renames)]"""
        out = self.git("diff", "--name-status", "-M", old, new)
        changes = []
        for line in out.splitlines():
            parts = line.split("\t")
            if not parts or not parts[0]:
                continue
            status = parts[0][0]
            if status == "R" and len(parts) == 3:
                changes.append(("R", parts[2], parts[1]))
            elif len(parts) >= 2:
                changes.append((status, parts[1], None))
        return changes

    def commits(self, rev_range: str | None, limit: int) -> list[dict[str, str]]:
        args = ["log", f"--max-count={limit}", "--format=%H%x1f%an%x1f%aI%x1f%B%x1e"]
        if rev_range:
            args.append(rev_range)
        records = []
        for record in self.git(*args).split("\x1e"):
            record = record.strip("\n")
            if not record.strip():
                continue
            sha, author, date, message = (record.split("\x1f") + ["", "", "", ""])[:4]
            records.append({"sha": sha.strip(), "author": author, "date": date, "message": message})
        return records

    def file_diffs(self, sha: str) -> list[tuple[str, str]]:
        names = [n for n in self.git("show", "--format=", "--name-only", sha).splitlines() if n.strip()]
        diffs = []
        for name in names:
            diff = self.git("show", "--format=", "--unified=2", sha, "--", name, check=False)
            diffs.append((name, diff))
        return diffs


class KnowledgeIndexer:
    def __init__(
        self,
        settings: Settings,
        collection: Any,
        embed_texts: Callable[[list[str]], list[list[float]]],
        db: Database,
        github: Any = None,
        repo: GitRepo | None = None,
        repository: str | None = None,
        branch: str | None = None,
        local: bool = False,
    ):
        self.local = local
        self.settings = settings
        self.collection = collection
        self.embed_texts = embed_texts
        self.db = db
        self.github = github
        # defaults: the primary repository from .env; added repositories pass their own
        self.repository = repository or settings.repository_full_name
        self.branch = branch or settings.github_branch
        owner, name = self.repository.split("/", 1)
        self.repo = repo or GitRepo(settings.repo_clone_dir / f"{owner}__{name}", settings.github_token)
        self.embedded = 0  # number of chunks embedded in the last run (for tests/metrics)

    # --------------------------------------------------------------- clone
    def sync_clone(self) -> str:
        if self.local:  # the user's own working copy: never fetch into it or move its branch
            return self.repo.head()
        path = self.repo.path
        branch = self.branch
        if not (path / ".git").exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://github.com/{self.repository}.git"
            result = subprocess.run(
                ["git", *git_auth_args(self.settings.github_token), "clone", "--branch", branch, url, str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if result.returncode != 0:
                # never include the command line: it carries the token
                raise RuntimeError(redact(f"git clone of {self.repository} ({branch}) failed: {result.stderr.strip()[:500]}"))
        else:
            self.repo.git("fetch", "--prune", "origin", branch)
            self.repo.git("checkout", "-q", "-B", branch, f"origin/{branch}")
        return self.repo.head()

    # -------------------------------------------------------------- storage
    def _upsert(self, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        unique = {c.id: c for c in chunks}
        ids = list(unique)
        existing = set(self.collection.get(ids=ids, include=[]).get("ids", []))
        new = [unique[i] for i in ids if i not in existing]
        for start in range(0, len(new), 64):
            batch = new[start : start + 64]
            vectors = self.embed_texts([c.text for c in batch])
            self.collection.upsert(
                ids=[c.id for c in batch],
                documents=[c.text for c in batch],
                metadatas=[sanitize_metadata(c.metadata) for c in batch],
                embeddings=vectors,
            )
        self.embedded += len(new)
        return len(new)

    @staticmethod
    def _file_filter(path: str) -> dict[str, Any]:
        return {"$and": [{"file_path": path}, {"source_type": {"$in": ["code", "doc", "config"]}}]}

    def _delete_file(self, path: str) -> None:
        self.collection.delete(where=self._file_filter(path))

    def _index_file(self, path: str, head: str) -> int:
        """Re-chunk one file; embed only chunks whose content/position changed."""
        source = self.repo.read(path)
        if source is None or not should_index(path, len(source.encode("utf-8", "ignore"))):
            self._delete_file(path)
            return 0
        chunks = chunk_file(path, source, self.repository, head)
        existing = set(self.collection.get(where=self._file_filter(path), include=[]).get("ids", []))
        stale = sorted(existing - {c.id for c in chunks})
        if stale:
            self.collection.delete(ids=stale)
        return self._upsert(chunks)

    def _index_commits(self, rev_range: str | None, limit: int) -> int:
        count = 0
        for commit in self.repo.commits(rev_range, limit):
            diffs = [(p, d) for p, d in self.repo.file_diffs(commit["sha"])]
            count += self._upsert(
                commit_chunks(self.repository, commit["sha"], commit["author"], commit["date"], commit["message"], diffs)
            )
        return count

    def _index_github(self, since: str | None) -> int:
        if self.github is None:
            return 0
        try:
            chunks = self.github.recent_pr_issue_chunks(since=since, max_items=60 if since is None else 100)
        except Exception as error:
            logger.warning("GitHub PR/issue refresh failed: %s", error)
            return 0
        # PR/issue chunks keep a stable id, so delete then insert to refresh edits
        if chunks:
            self.collection.delete(ids=[c.id for c in chunks])
        return self._upsert(chunks)

    def _finish(self, head: str, stats: dict[str, Any]) -> dict[str, Any]:
        self.db.set_repo_state(self.repository, self.branch, head, self.collection.count())
        stats.update(head=head, chunk_count=self.collection.count(), embedded=self.embedded)
        return stats

    # ----------------------------------------------------------------- runs
    def full_index(self, sync: bool = True, max_commits: int = 300) -> dict[str, Any]:
        with _index_lock:
            started = time.perf_counter()
            self.embedded = 0
            head = self.sync_clone() if sync else self.repo.head()
            files = [p for p in self.repo.tracked_files() if should_index(p)]
            for path in files:
                self._index_file(path, head)
            commits = self._index_commits(None, max_commits)
            github = self._index_github(None)
            return self._finish(
                head,
                {"mode": "full", "files": len(files), "commit_chunks": commits, "github_chunks": github,
                 "seconds": round(time.perf_counter() - started, 2)},
            )

    def incremental_index(self, sync: bool = True) -> dict[str, Any]:
        state = self.db.get_repo_state(self.repository)
        last = (state or {}).get("last_indexed_sha")
        last_time = (state or {}).get("last_indexed_at")
        head = self.sync_clone() if sync else self.repo.head()
        if not last or not self.repo.is_ancestor(last, head):
            logger.info("No usable last_indexed_sha (or history rewritten); running full index")
            return self.full_index(sync=False)
        with _index_lock:
            started = time.perf_counter()
            self.embedded = 0
            changes = self.repo.changes(last, head) if last != head else []
            touched = {"added": 0, "modified": 0, "deleted": 0, "renamed": 0}
            for status, path, old_path in changes:
                if status == "D":
                    self._delete_file(path)
                    touched["deleted"] += 1
                elif status == "R":
                    if old_path:
                        self._delete_file(old_path)
                    self._index_file(path, head)
                    touched["renamed"] += 1
                else:
                    self._index_file(path, head)
                    touched["added" if status == "A" else "modified"] += 1
            commits = self._index_commits(f"{last}..{head}", 500) if last != head else 0
            github = self._index_github(last_time)
            return self._finish(
                head,
                {"mode": "incremental", "from": last, **touched, "commit_chunks": commits,
                 "github_chunks": github, "seconds": round(time.perf_counter() - started, 2)},
            )

    def refresh_github_item(self, number: int) -> dict[str, Any]:
        """Re-index one PR or issue (webhook for pull_request / issues / issue_comment)."""
        if self.github is None:
            return {"mode": "github_item", "skipped": "GitHub API disabled"}
        with _index_lock:
            self.embedded = 0
            chunk = self.github.item_chunk(number)
            self.collection.delete(ids=[chunk.id])
            self._upsert([chunk])
            return {"mode": "github_item", "number": number, "embedded": self.embedded, "at": utcnow()}


def default_indexer(repository: str | None = None) -> KnowledgeIndexer:
    """Indexer for a registered repository (the primary one from .env by default)."""
    from backend.config import get_settings
    from backend.repositories import get_target, repo_path
    from database.db import get_db
    from ingestion.github_v2 import GitHubAPI
    from rag.embeddings import embed_texts
    from rag.store import get_collection

    settings = get_settings()
    target = get_target(repository)
    github = (
        GitHubAPI(target.owner, target.repo, settings.github_token)
        if settings.github_api_enabled and not target.is_local else None
    )
    collection = get_collection(None if target.primary else target.collection)
    repo = GitRepo(repo_path(target, settings), "" if target.is_local else settings.github_token)
    return KnowledgeIndexer(
        settings, collection, embed_texts, get_db(), github, repo=repo, repository=target.full_name,
        branch=target.branch, local=target.is_local,
    )
