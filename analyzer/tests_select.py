"""Test recommendations for a change: which tests to run, why, and in what order.

  verified  a test function that reaches the changed code through resolved call links (the chain is shown)
  inferred  a test reached only through links matched by name; a test file that imports a changed module;
            a test file named after a changed file (test_<name>.py, <name>_test.py, <name>.test.js, ...)
  changed   a test that the change itself modifies or adds
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from analyzer.callgraph import CERTAIN, CallGraph


def nodeid(file: str, qualname: str) -> str:
    return f"{file}::{qualname.replace('.', '::')}"


def _chain(row: dict[str, Any], by_id: dict[str, dict[str, Any]], targets: dict[str, str]) -> list[str]:
    names, cur, guard = [row["qualname"]], row, 0
    while cur is not None and guard < 12:
        via = cur["via"]
        if via in targets:
            names.append(targets[via])
            break
        cur = by_id.get(via)
        if cur is not None:
            names.append(cur["qualname"])
        guard += 1
    return names


def _stem_names(path: str) -> set[str]:
    p = PurePosixPath(path)
    stem = p.stem.split(".")[0]
    ext = p.suffix
    return {f"test_{stem}.py", f"{stem}_test.py", f"{stem}.test{ext}", f"{stem}.spec{ext}", f"test_{stem}{ext}"}


def recommend(graph: CallGraph, changes: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    by_id = {r["id"]: r for r in report["affected"]}
    targets = {t["id"]: t["qualname"] for t in report.get("targets", [])}
    for f in changes.get("functions", []):
        targets.setdefault(f["id"], f["qualname"])
    out: dict[str, dict[str, Any]] = {}

    for f in changes.get("functions", []):
        if f.get("is_test") and f["status"] != "deleted" and f.get("kind") in ("function", "method"):
            out[f["id"]] = {"id": f["id"], "nodeid": nodeid(f["file"], f["qualname"]), "file": f["file"],
                            "qualname": f["qualname"], "language": f.get("language"), "basis": "changed",
                            "reason": f"this test was {f['status']} by the change", "depth": 0}

    for r in report["affected"]:
        if not r["is_test"] or r["id"] in out or r.get("kind") not in ("function", "method"):
            continue
        chain = _chain(r, by_id, targets)
        out[r["id"]] = {"id": r["id"], "nodeid": nodeid(r["file"], r["qualname"]), "file": r["file"],
                        "qualname": r["qualname"], "language": r.get("language"),
                        "basis": "verified" if r["confidence"] == CERTAIN else "inferred",
                        "reason": " → ".join(chain), "depth": r["depth"]}

    covered_files = {t["file"] for t in out.values()}
    for imp in report.get("importers", []):
        if imp.get("is_test") and imp["file"] not in covered_files:
            out[imp["file"]] = {"id": imp["file"], "nodeid": imp["file"], "file": imp["file"], "qualname": None,
                                "language": None, "basis": "inferred", "depth": 1,
                                "reason": "imports the changed module(s) " + ", ".join(imp["imports"])}
            covered_files.add(imp["file"])

    test_files = {f.file for f in graph.functions.values() if f.is_test}
    for ch in changes.get("files", []):
        if not ch.get("code"):
            continue
        wanted = _stem_names(ch["path"])
        for tf in sorted(test_files):
            if PurePosixPath(tf).name in wanted and tf not in covered_files:
                out[tf] = {"id": tf, "nodeid": tf, "file": tf, "qualname": None, "language": None, "basis": "inferred",
                           "depth": 2, "reason": f"test file named after the changed file {ch['path']}"}
                covered_files.add(tf)

    order = {"changed": 0, "verified": 1, "inferred": 2}
    tests = sorted(out.values(), key=lambda t: (order[t["basis"]], t["depth"], t["file"], t["qualname"] or ""))
    python = [t["nodeid"] for t in tests if t["file"].endswith(".py")]
    js_files = sorted({t["file"] for t in tests if not t["file"].endswith((".py", ".ipynb"))})
    commands = []
    if python:
        commands.append({"runner": "pytest", "command": "python -m pytest -q " + " ".join(python)})
    if js_files:
        commands.append({"runner": "javascript", "command": "npx jest " + " ".join(js_files) + "   # or: npx vitest run …"})
    return {
        "tests": tests,
        "counts": {k: sum(1 for t in tests if t["basis"] == k) for k in order},
        "commands": commands,
        "note": None if tests else "No test reaches the changed code. Consider adding one before merging.",
    }
