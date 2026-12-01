"""Format checks for the v2 question set (draft and, once verified, questions_v2.json)."""

from __future__ import annotations

import json

import pytest

from backend.config import PROJECT_ROOT

EVAL = PROJECT_ROOT / "evaluation"
REQUIRED = ("id", "category", "question", "expected_sources", "expected_keywords")


def _load(name: str) -> list[dict]:
    return json.loads((EVAL / name).read_text(encoding="utf-8"))


def _check(questions: list[dict]) -> None:
    v1_ids = {q["id"] for q in _load("questions.json")}
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids)), "duplicate ids"
    assert not set(ids) & v1_ids, "ids clash with evaluation/questions.json"
    for q in questions:
        missing = [k for k in REQUIRED if not q.get(k)]
        assert not missing, f"{q.get('id')}: missing {missing}"
        assert isinstance(q["expected_sources"], list) and isinstance(q["expected_keywords"], list)
        assert q["question"].strip().endswith("?"), f"{q['id']}: not phrased as a question"


def test_draft_question_set_is_well_formed():
    path = EVAL / "questions_v2.draft.json"
    if not path.exists():
        pytest.skip("no draft question set")
    questions = _load(path.name)
    _check(questions)
    categories = {q["category"] for q in questions}
    assert {"Code", "History", "Bug"} <= categories


def test_final_question_set_contains_only_verified_questions():
    path = EVAL / "questions_v2.json"
    if not path.exists():
        pytest.skip("questions_v2.json not created yet (questions still being verified)")
    questions = _load(path.name)
    _check(questions)
    unverified = [q["id"] for q in questions if q.get("verified") is not True]
    assert unverified == [], f"unverified questions in questions_v2.json: {unverified}"
