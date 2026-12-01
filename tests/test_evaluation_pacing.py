"""Pacing, rate-limit retries and question-set selection used by the v2 evaluation scripts."""

from __future__ import annotations

import pytest

from evaluation import common_v2


def test_pace_sleeps_only_for_a_positive_delay(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(common_v2.time, "sleep", slept.append)
    common_v2.pace(0)
    common_v2.pace(-1)
    common_v2.pace(4.5)
    assert slept == [4.5]


def _flaky(failures: list[Exception], value: str = "answer"):
    """A callable that raises the given errors in order, then returns value."""
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if failures:
            raise failures.pop(0)
        return value

    return fn, calls


def test_retry_recovers_from_a_per_minute_rate_limit():
    slept: list[float] = []
    fn, calls = _flaky([RuntimeError("Error code: 429")])
    result, used = common_v2.call_with_rate_limit_retry(fn, retries=2, wait_seconds=60, sleep=slept.append)
    assert (result, used, calls["n"]) == ("answer", 1, 2)
    assert slept == [60]


def test_retry_gives_up_with_rate_limit_exhausted_and_waits_longer_each_time():
    slept: list[float] = []
    fn, calls = _flaky([RuntimeError("Error code: 429")] * 5)
    with pytest.raises(common_v2.RateLimitExhausted):
        common_v2.call_with_rate_limit_retry(fn, retries=2, wait_seconds=60, sleep=slept.append)
    assert calls["n"] == 3 and slept == [60, 120]


def test_other_errors_are_not_retried():
    slept: list[float] = []
    fn, calls = _flaky([RuntimeError("connection refused")])
    with pytest.raises(RuntimeError, match="connection refused"):
        common_v2.call_with_rate_limit_retry(fn, retries=3, wait_seconds=60, sleep=slept.append)
    assert calls["n"] == 1 and slept == []


def test_no_retries_by_default_still_reports_the_rate_limit():
    fn, calls = _flaky([RuntimeError("RESOURCE_EXHAUSTED: quota")])
    with pytest.raises(common_v2.RateLimitExhausted):
        common_v2.call_with_rate_limit_retry(fn, retries=0, wait_seconds=60, sleep=lambda s: None)
    assert calls["n"] == 1


def test_question_sets():
    v1, v2, both = (common_v2.load_questions(s) for s in ("v1", "v2", "all"))
    assert {q["id"] for q in v1}.isdisjoint({q["id"] for q in v2})
    assert len(both) == len(v1) + len(v2)
    assert all(q["id"].startswith("Q") for q in v1)
    with pytest.raises(ValueError):
        common_v2.load_questions("v3")
