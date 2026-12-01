"""Commit-log overview evidence for questions about the history as a whole.

Top-k retrieval returns a handful of chunks, so questions such as "how many commits are
there?", "what was the most recent change?" or "who changed what, when?" cannot be answered
from them: the evaluation showed these answered "insufficient evidence" in every run.
For such history questions the graph adds ONE extra evidence item: the commit list of the
indexed repository (short SHA, date, author, subject, files), newest first. It is built from
the commit chunks already in the knowledge base, so no git command runs at question time and
it works the same in the venv, in containers and on the server.
"""

from __future__ import annotations

import re
from typing import Any

from rag.evidence import HISTORY_TYPES

COMMIT_LOG_TYPE = "commit_log"

_AGGREGATE = re.compile(
    r"\b(how many|number of|count|list|all (the )?commits|first|latest|most recent|newest|oldest|"
    r"last|recent|timeline|order|chronolog\w*|history of|who (made|wrote|authored|changed|committed)|"
    r"authors?|which files?|between)\b",
    re.I,
)


def is_aggregate_history_question(question: str) -> bool:
    """True for questions about the history as a whole rather than one specific change."""
    return bool(_AGGREGATE.search(question))


def commit_log(collection: Any) -> list[dict[str, Any]]:
    """All indexed commits (one entry per SHA, files merged), newest first."""
    records = collection.get(where={"source_type": {"$in": sorted(HISTORY_TYPES)}}, include=["metadatas"])
    by_sha: dict[str, dict[str, Any]] = {}
    for meta in records.get("metadatas") or []:
        sha = meta.get("commit_sha")
        if not sha:
            continue
        entry = by_sha.setdefault(
            sha,
            {"sha": sha, "author": meta.get("author"), "date": meta.get("date"),
             "message": meta.get("message") or "", "files": set()},
        )
        if meta.get("file_path"):
            entry["files"].add(meta["file_path"])
    commits = sorted(by_sha.values(), key=lambda c: c.get("date") or "", reverse=True)
    for entry in commits:
        entry["files"] = sorted(entry["files"])
    return commits


def overview_item(collection: Any, repository: str, limit: int = 40) -> dict[str, Any] | None:
    """A retrieval item (same shape as RepositoryRetriever output) holding the commit log."""
    commits = commit_log(collection)
    if not commits:
        return None
    shown = commits[:limit]
    lines = [
        f"Commit log of {repository}: {len(commits)} commit(s) in the knowledge base, newest first"
        + (f" (showing the latest {limit})." if len(commits) > limit else ".")
    ]
    for position, c in enumerate(shown, 1):
        subject = c["message"].strip().splitlines()[0][:140] if c["message"].strip() else "(no message)"
        files = ", ".join(c["files"][:8]) + (f" (+{len(c['files']) - 8} more)" if len(c["files"]) > 8 else "")
        lines.append(f"{position}. {c['sha'][:7]} | {c.get('date') or '?'} | {c.get('author') or '?'} | {subject} | files: {files or '-'}")
    url = f"https://github.com/{repository}/commits" if "/" in repository and not repository.startswith("/") else None
    return {
        "chunk_id": "history:commit_log",
        "text": "\n".join(lines),
        "metadata": {"source_type": COMMIT_LOG_TYPE, "repository": repository, "github_url": url},
        "hybrid_score": 1.0,  # always kept when added: it is the evidence these questions need
    }
