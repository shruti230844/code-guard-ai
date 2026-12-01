"""Test doubles: an in-memory Chroma-like collection and a deterministic embedder."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

DIM = 64


def fake_embed(text: str) -> list[float]:
    """Bag-of-words hashed into DIM buckets, L2-normalised (deterministic)."""
    vector = [0.0] * DIM
    for token in re.findall(r"\w+", text.lower()):
        bucket = int(hashlib.md5(token.encode()).hexdigest(), 16) % DIM
        vector[bucket] += 1.0
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def fake_embed_query(text: str) -> tuple[list[float], bool]:
    return fake_embed(text), False


def _match(meta: dict[str, Any], where: dict[str, Any] | None) -> bool:
    if not where:
        return True
    if "$and" in where:
        return all(_match(meta, clause) for clause in where["$and"])
    if "$or" in where:
        return any(_match(meta, clause) for clause in where["$or"])
    for key, condition in where.items():
        value = meta.get(key)
        if isinstance(condition, dict):
            if "$in" in condition and value not in condition["$in"]:
                return False
            if "$eq" in condition and value != condition["$eq"]:
                return False
        elif value != condition:
            return False
    return True


class FakeCollection:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def count(self) -> int:
        return len(self.rows)

    def upsert(self, ids, documents, metadatas, embeddings=None) -> None:
        for i, cid in enumerate(ids):
            self.rows[cid] = {
                "document": documents[i],
                "metadata": metadatas[i],
                "embedding": embeddings[i] if embeddings else fake_embed(documents[i]),
            }

    def get(self, ids=None, where=None, include=None, limit=None):
        selected = [
            (cid, row)
            for cid, row in self.rows.items()
            if (ids is None or cid in ids) and _match(row["metadata"], where)
        ]
        return {
            "ids": [cid for cid, _ in selected],
            "documents": [row["document"] for _, row in selected],
            "metadatas": [row["metadata"] for _, row in selected],
        }

    def delete(self, ids=None, where=None) -> None:
        for cid in list(self.rows):
            if (ids is not None and cid in ids) or (ids is None and _match(self.rows[cid]["metadata"], where)):
                del self.rows[cid]

    def query(self, query_embeddings, n_results=10, where=None, include=None):
        q = query_embeddings[0]
        scored = []
        for cid, row in self.rows.items():
            if not _match(row["metadata"], where):
                continue
            sim = sum(a * b for a, b in zip(q, row["embedding"]))
            scored.append((1 - sim, cid))
        scored.sort()
        top = scored[:n_results]
        return {"ids": [[c for _, c in top]], "distances": [[d for d, _ in top]]}


SAMPLE_ROWS = [
    (
        "code:auth.py:login",
        "def login(user, password):\n    # validate credentials with bcrypt\n    return check_password(user, password)",
        {"source_type": "code", "repository": "acme/app", "file_path": "auth.py", "start_line": 10, "end_line": 12, "symbol": "login"},
    ),
    (
        "commit:abc1234",
        "Commit abc1234def\nMessage: Switch password hashing to bcrypt because md5 was insecure\n"
        "diff --git a/auth.py b/auth.py\n- md5(password)\n+ bcrypt.hash(password)",
        {"source_type": "commit", "repository": "acme/app", "commit_sha": "abc1234def", "author": "Asha", "date": "2026-01-02",
         "message": "Switch password hashing to bcrypt because md5 was insecure", "file_path": "auth.py"},
    ),
    (
        "issue:7",
        "Issue #7: Login fails with timeout error after the bcrypt change",
        {"source_type": "github_issue", "repository": "acme/app", "number": 7, "github_url": "https://github.com/acme/app/issues/7"},
    ),
    (
        "pr:8",
        "PR #8: Use bcrypt for password hashing. Fixes #7 security concern.",
        {"source_type": "github_pull_request", "repository": "acme/app", "number": 8, "github_url": "https://github.com/acme/app/pull/8"},
    ),
    (
        "doc:README.md:1",
        "# Acme App\nInstall with pip install -r requirements.txt and run uvicorn.",
        {"source_type": "doc", "repository": "acme/app", "file_path": "README.md", "start_line": 1, "end_line": 2},
    ),
]


def sample_collection() -> FakeCollection:
    collection = FakeCollection()
    collection.upsert(
        ids=[r[0] for r in SAMPLE_ROWS],
        documents=[r[1] for r in SAMPLE_ROWS],
        metadatas=[r[2] for r in SAMPLE_ROWS],
    )
    return collection
