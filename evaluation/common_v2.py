"""Shared helpers for the v2 evaluation and latency scripts."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def load_questions(question_set: str = "all") -> list[dict[str, Any]]:
    """v1 questions + optional v2 additions (evaluation/questions_v2.json).

    question_set: "all" (default), "v1" (questions.json only) or "v2" (questions_v2.json only).
    """
    if question_set not in ("all", "v1", "v2"):
        raise ValueError(f"unknown question set: {question_set}")
    questions: list[dict[str, Any]] = []
    if question_set in ("all", "v1"):
        questions += json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
    extra = ROOT / "questions_v2.json"
    if question_set in ("all", "v2") and extra.exists():
        questions += json.loads(extra.read_text(encoding="utf-8"))
    return questions


class RateLimitExhausted(RuntimeError):
    """The provider kept rejecting requests (HTTP 429) after all retries, e.g. a daily quota."""


def is_rate_limited(error: BaseException) -> bool:
    text = str(error).lower()
    return "429" in text or "rate limit" in text or "resource_exhausted" in text or "quota" in text


def call_with_rate_limit_retry(
    fn: Callable[[], Any], retries: int, wait_seconds: float, sleep: Callable[[float], None] = time.sleep
) -> tuple[Any, int]:
    """Run fn(); on a rate-limit error wait wait_seconds × attempt and retry, up to `retries` times.

    Returns (result, retries_used). Other errors are re-raised at once. If the provider is still
    rate-limiting after the last retry, RateLimitExhausted is raised so the caller can stop cleanly.
    Waiting happens outside fn, so it is never part of a measured request time.
    """
    attempt = 0
    while True:
        try:
            return fn(), attempt
        except Exception as error:
            if not is_rate_limited(error):
                raise
            if attempt >= retries:
                raise RateLimitExhausted(str(error)) from error
            attempt += 1
            sleep(wait_seconds * attempt)


def login(client: httpx.Client, username: str | None, password: str | None) -> None:
    if username and password:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        r.raise_for_status()
        client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"


def stream_question(client: httpx.Client, question: str, use_cache: bool) -> dict[str, Any]:
    """POST /api/chat/stream; returns the 'done' payload plus client-side timings."""
    started = time.perf_counter()
    first_token: float | None = None
    done: dict[str, Any] = {}
    with client.stream("POST", "/api/chat/stream", json={"question": question, "use_cache": use_cache}) as response:
        response.raise_for_status()
        for event in _events(response.iter_lines()):
            if event.get("type") == "token" and first_token is None:
                first_token = time.perf_counter()
            elif event.get("type") == "done":
                done = event
            elif event.get("type") == "error":
                raise RuntimeError(event.get("message"))
    ended = time.perf_counter()
    done["client_total_ms"] = round((ended - started) * 1000, 2)
    done["client_ttft_ms"] = round(((first_token or ended) - started) * 1000, 2)
    return done


def pace(delay_seconds: float) -> None:
    """Wait between requests (outside every timed window) to stay under a provider's per-minute limit."""
    if delay_seconds > 0:
        time.sleep(delay_seconds)


def _events(lines: Iterator[str]) -> Iterator[dict[str, Any]]:
    for line in lines:
        if line.startswith("data: "):
            yield json.loads(line[6:])


def source_hit(expected: list[str], evidence: list[dict[str, Any]]) -> bool:
    """Same rule as v1, extended: filenames match file_path suffix; 'git history' matches any commit."""
    for exp in expected:
        e = exp.lower().strip()
        for ev in evidence:
            path = (ev.get("file_path") or "").lower()
            if e == "git history" and "commit" in (ev.get("source_type") or ""):
                return True
            if "." in e and path.endswith(e):
                return True
            if e in path or e in (ev.get("text") or "").lower()[:2000]:
                return True
    return False


def write_result(prefix: str, payload: dict[str, Any]) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    payload = {"created_at": stamp, **payload}
    path = RESULTS / f"{prefix}_{stamp}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
