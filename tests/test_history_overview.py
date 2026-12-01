"""Commit-log overview evidence for questions about the whole history."""

from __future__ import annotations

import asyncio

from rag import history_overview as ho
from rag.pipeline import answer_question
from tests.fakes import FakeCollection


def _collection_with_commits() -> FakeCollection:
    collection = FakeCollection()
    rows = [
        ("c1:a.py", "diff a", {"source_type": "commit", "commit_sha": "1111111aaa", "date": "2026-01-01T10:00:00",
                               "author": "Asha", "message": "Initial commit\n\nlong body", "file_path": "a.py"}),
        ("c1:b.py", "diff b", {"source_type": "commit", "commit_sha": "1111111aaa", "date": "2026-01-01T10:00:00",
                               "author": "Asha", "message": "Initial commit\n\nlong body", "file_path": "b.py"}),
        ("c2:README.md", "diff r", {"source_type": "commit", "commit_sha": "2222222bbb", "date": "2026-01-03T09:00:00",
                                    "author": "Ravi", "message": "Add README", "file_path": "README.md"}),
        ("c3:a.py", "diff a2", {"source_type": "commit", "commit_sha": "3333333ccc", "date": "2026-02-10T12:00:00",
                                "author": "Asha", "message": "Fix login timeout (Fixes #2)", "file_path": "a.py"}),
        ("code:a.py", "def f(): pass", {"source_type": "code", "file_path": "a.py"}),
    ]
    collection.upsert(ids=[r[0] for r in rows], documents=[r[1] for r in rows], metadatas=[r[2] for r in rows])
    return collection


def test_aggregate_question_detection():
    for q in ("How many commits does the repository have?", "What was the most recent change?",
              "Who authored the commits?", "List the commits that touched README.md",
              "Which file was changed in the latest commit?"):
        assert ho.is_aggregate_history_question(q), q
    for q in ("Why was password hashing changed?", "What does the login function do?"):
        assert not ho.is_aggregate_history_question(q), q


def test_commit_log_groups_files_per_commit_newest_first():
    log = ho.commit_log(_collection_with_commits())
    assert [c["sha"][:7] for c in log] == ["3333333", "2222222", "1111111"]
    assert log[-1]["files"] == ["a.py", "b.py"]


def test_overview_item_text_count_and_link():
    item = ho.overview_item(_collection_with_commits(), "acme/app")
    lines = item["text"].splitlines()
    assert "3 commit(s)" in lines[0] and "newest first" in lines[0]
    assert lines[1].startswith("1. 3333333 | 2026-02-10") and "Fix login timeout (Fixes #2)" in lines[1]
    assert "long body" not in item["text"]  # subject line only
    assert lines[3].endswith("files: a.py, b.py")
    assert item["metadata"] == {"source_type": "commit_log", "repository": "acme/app",
                                "github_url": "https://github.com/acme/app/commits"}


def test_overview_item_limit_and_empty():
    assert "showing the latest 2" in ho.overview_item(_collection_with_commits(), "acme/app", limit=2)["text"]
    assert ho.overview_item(FakeCollection(), "acme/app") is None


def test_graph_adds_commit_log_only_for_whole_history_questions(fake_store, fake_llm):
    fake_llm("There is 1 commit in the knowledge base [E1].")
    aggregate = asyncio.run(answer_question("How many commits does the repository have?", use_cache=False))
    types = [e["source_type"] for e in aggregate["evidence"]]
    assert "commit_log" in types
    log = next(e for e in aggregate["evidence"] if e["source_type"] == "commit_log")
    assert "1 commit(s)" in log["text"] and "abc1234" in log["text"]

    specific = asyncio.run(answer_question("Why was password hashing changed?", use_cache=False))
    assert "commit_log" not in [e["source_type"] for e in specific["evidence"]]
