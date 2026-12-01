"""Git repository access for analysis (GitPython): revisions, branches, file contents, diffs, cloning."""

from __future__ import annotations

import base64
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Any

import git

from analyzer.callgraph import JS_EXT, MAX_NOTEBOOK_BYTES, NB_EXT, PY_EXT
from ingestion.chunkers import LANGUAGES, MAX_FILE_BYTES, SKIP_DIRS

WORKING = "WORKING"  # pseudo-revision: the working tree, including uncommitted and untracked files
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's well-known empty tree (parent of a root commit)
CODE_EXT = PY_EXT | JS_EXT | NB_EXT
_REV = re.compile(r"^[A-Za-z0-9._/~^@{}-]{1,200}$")


class RepoError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def is_code_path(path: str) -> bool:
    p = PurePosixPath(path)
    if any(part in SKIP_DIRS or part.startswith(".") for part in p.parts[:-1]):
        return False
    return p.suffix.lower() in CODE_EXT and not path.endswith((".min.js", ".d.ts"))


def language_of(path: str) -> str:
    suffix = PurePosixPath(path).suffix.lower()
    return "notebook" if suffix in NB_EXT else LANGUAGES.get(suffix, "other")


def _git_env(token: str) -> dict[str, str]:
    """Pass a GitHub token to one git command through the environment, so it is never written to .git/config."""
    if not token:
        return {}
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}", "GIT_TERMINAL_PROMPT": "0"}


def clone_github(full_name: str, path: Path, branch: str | None, token: str = "") -> None:
    """Clone a GitHub repository (blobless partial clone: full history, file contents fetched on demand)."""
    if (path / ".git").exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    options = ["--filter=blob:none"] + ([f"--branch={branch}"] if branch else [])
    try:
        git.Repo.clone_from(f"https://github.com/{full_name}.git", path, multi_options=options,
                            env={**os.environ, **_git_env(token)})
    except git.GitCommandError as error:
        from backend.redact import redact

        detail = redact(str(error.stderr or error)).strip().splitlines()
        raise RepoError(f"git clone failed: {detail[-1] if detail else 'unknown error'}", status=502) from None


class RepoAccess:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        try:
            self.repo = git.Repo(self.path)
        except (git.InvalidGitRepositoryError, git.NoSuchPathError):
            raise RepoError(f"No Git repository at {self.path}. Clone or index it first.", status=409) from None

    # ----------------------------------------------------------- revisions
    def current_branch(self) -> str | None:
        try:
            return self.repo.active_branch.name
        except (TypeError, ValueError):  # detached HEAD / empty repository
            return None

    def resolve(self, rev: str) -> git.Commit:
        if not rev or not _REV.match(rev) or rev.startswith("-"):
            raise RepoError(f"Invalid revision {rev!r}")
        for candidate in (rev, f"origin/{rev}"):  # a branch that only exists on the remote (fresh clones)
            try:
                return self.repo.commit(candidate)
            except (git.BadName, ValueError, git.GitCommandError):
                continue
        raise RepoError(f"Revision {rev!r} was not found in the repository", status=404)

    def merge_base(self, a: git.Commit, b: git.Commit) -> git.Commit:
        bases = self.repo.merge_base(a, b)
        return bases[0] if bases else a

    def head(self) -> git.Commit | None:
        try:
            return self.repo.head.commit
        except ValueError:
            return None

    # --------------------------------------------------------------- files
    def read_file(self, rev: str | None, path: str) -> str:
        """Text of `path` at a commit (or in the working tree for WORKING); "" if it does not exist there."""
        if rev is None:
            return ""
        if rev == WORKING:
            file = self.path / path
            try:
                return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
            except OSError:
                return ""
        try:
            blob = self.repo.commit(rev).tree / path
            return blob.data_stream.read().decode("utf-8", errors="replace")
        except (KeyError, ValueError, git.BadName):
            return ""

    def code_sources(self, rev: str) -> dict[str, str]:
        """All analysable source files at a revision: {path: text}."""
        out: dict[str, str] = {}
        if rev == WORKING:
            tracked = set(self.repo.git.ls_files("--cached", "--others", "--exclude-standard").splitlines())
            for rel in sorted(tracked):
                if is_code_path(rel):
                    file = self.path / rel
                    try:
                        limit = MAX_NOTEBOOK_BYTES if rel.endswith(".ipynb") else MAX_FILE_BYTES
                        if file.is_file() and file.stat().st_size <= limit:
                            out[rel] = file.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
            return out
        for item in self.repo.commit(rev).tree.traverse():
            if item.type != "blob" or not is_code_path(item.path):
                continue
            limit = MAX_NOTEBOOK_BYTES if item.path.endswith(".ipynb") else MAX_FILE_BYTES
            if item.size > limit:
                continue
            out[item.path] = item.data_stream.read().decode("utf-8", errors="replace")
        return out

    # ---------------------------------------------------------------- diffs
    def diff(self, base: str | None, head: str, *args: str) -> str:
        """`git diff <args> base head` (head=WORKING compares with the working tree; base=None = empty tree)."""
        old = base or EMPTY_TREE
        if head == WORKING:
            return self.repo.git.diff(*args, old)
        return self.repo.git.diff(*args, old, head)

    def untracked(self) -> list[str]:
        return self.repo.untracked_files

    # ----------------------------------------------------------------- info
    def info(self) -> dict[str, Any]:
        head = self.head()
        branches = {h.name for h in self.repo.heads}
        for remote in self.repo.remotes:
            if remote.name == "origin":
                branches |= {r.remote_head for r in remote.refs if r.remote_head != "HEAD"}
        files = self.repo.git.ls_files().splitlines() if head else []
        languages = Counter(language_of(f) for f in files if is_code_path(f) or PurePosixPath(f).suffix.lower() in LANGUAGES)
        try:
            dirty = self.repo.is_dirty(untracked_files=True)
        except git.GitCommandError:
            dirty = False
        return {
            "head": head.hexsha if head else None,
            "branch": self.current_branch(),
            "branches": sorted(branches),
            "commits": int(self.repo.git.rev_list("--count", "HEAD")) if head else 0,
            "last_commit": self.commit_summary(head) if head else None,
            "files": len(files),
            "languages": dict(languages.most_common(10)),
            "dirty": dirty,
        }

    @staticmethod
    def commit_summary(commit: git.Commit) -> dict[str, Any]:
        return {
            "sha": commit.hexsha,
            "short_sha": commit.hexsha[:7],
            "message": commit.message.strip().splitlines()[0] if commit.message.strip() else "",
            "author": commit.author.name,
            "date": commit.committed_datetime.isoformat(),
        }

    def recent_commits(self, ref: str = "HEAD", limit: int = 20) -> list[dict[str, Any]]:
        if self.head() is None:
            return []
        return [self.commit_summary(c) for c in self.repo.iter_commits(ref, max_count=limit)]
