"""pytest plugin: record which functions really call which, and which tests execute which functions.

Used as ground truth for evaluating CodeGuard AI's static analysis:
    python -m pytest -p evaluation.codeguard_tracer  (with CODEGUARD_TRACE_OUT=<file.json> and
    CODEGUARD_TRACE_ROOT=<repository root>)
Only code under the repository root is recorded (not the standard library or installed packages).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

_ROOT = Path(os.environ.get("CODEGUARD_TRACE_ROOT", ".")).resolve()
_OUT = os.environ.get("CODEGUARD_TRACE_OUT", "codeguard_trace.json")
_SKIP_NAMES = {"<lambda>", "<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>", "<module>"}

_edges: set[tuple[str, int, str, str, int, str]] = set()
_per_test: dict[str, set[tuple[str, int, str]]] = {}
_current: list[str | None] = [None]
_rel_cache: dict[str, str | None] = {}


def _rel(filename: str) -> str | None:
    hit = _rel_cache.get(filename)
    if hit is not None or filename in _rel_cache:
        return hit
    try:
        path = Path(filename).resolve()
        rel = path.relative_to(_ROOT).as_posix()
        if any(part in (".venv", "venv", "site-packages", ".tox") for part in path.parts):
            rel = None
    except (ValueError, OSError):
        rel = None
    _rel_cache[filename] = rel
    return rel


def _owner(frame):
    """The nearest enclosing real function frame (comprehensions/lambdas belong to their function)."""
    while frame is not None and frame.f_code.co_name in _SKIP_NAMES:
        frame = frame.f_back
    return frame


def _profile(frame, event, _arg):
    if event != "call":
        return
    code = frame.f_code
    if code.co_name in _SKIP_NAMES:
        return
    rel = _rel(code.co_filename)
    if rel is None:
        return
    callee = (rel, code.co_firstlineno, code.co_name)
    test = _current[0]
    if test is not None:
        _per_test.setdefault(test, set()).add(callee)
    caller = _owner(frame.f_back)
    if caller is not None:
        crel = _rel(caller.f_code.co_filename)
        if crel is not None:
            _edges.add((crel, caller.f_code.co_firstlineno, caller.f_code.co_name, *callee))


def pytest_sessionstart(session):
    sys.setprofile(_profile)
    threading.setprofile(_profile)


def pytest_runtest_setup(item):
    _current[0] = item.nodeid


def pytest_runtest_teardown(item, nextitem):
    _current[0] = item.nodeid


def pytest_sessionfinish(session, exitstatus):
    sys.setprofile(None)
    threading.setprofile(None)
    data = {
        "root": str(_ROOT),
        "exitstatus": int(exitstatus),
        "edges": sorted(_edges),
        "tests": {t: sorted(fns) for t, fns in sorted(_per_test.items())},
    }
    Path(_OUT).write_text(json.dumps(data), encoding="utf-8")
