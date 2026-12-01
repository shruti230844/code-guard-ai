"""Run a CodeGuard AI analysis: change detection -> call graph at the new revision -> impact."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from analyzer.callgraph import CERTAIN, CallGraph, build_call_graph, impact
from analyzer.changes import detect_changes
from analyzer.repo import WORKING, RepoAccess
from analyzer.risk import assess, component_risk
from analyzer.tests_select import recommend

_graphs: dict[tuple[str, str], CallGraph] = {}
_lock = threading.Lock()
_MAX_CACHED = 12


def graph_at(access: RepoAccess, rev: str | None) -> CallGraph:
    """The call graph of the repository at a commit (cached per commit), or of the working tree."""
    if rev is None:
        return CallGraph()
    if rev == WORKING:
        return build_call_graph(Path("."), access.code_sources(WORKING))
    key = (str(access.path), rev)
    with _lock:
        if key in _graphs:
            return _graphs[key]
    graph = build_call_graph(Path("."), access.code_sources(rev))
    with _lock:
        if len(_graphs) >= _MAX_CACHED:
            _graphs.pop(next(iter(_graphs)))
        _graphs[key] = graph
    return graph


def _broken_by_deletion(base_graph: CallGraph, head_graph: CallGraph, deleted: list[str]) -> list[dict[str, Any]]:
    """Callers (at the old revision) of functions that were deleted, which still exist at the new revision.

    These call something that no longer exists: unless they were updated in the same change, they will fail.
    """
    callers = base_graph.callers_of()
    out: dict[str, dict[str, Any]] = {}
    for fid in deleted:
        for caller, edge in callers.get(fid, {}).items():
            if caller in head_graph.functions and caller not in deleted:
                f = head_graph.functions[caller].public()
                out[caller] = {**f, "depth": 1, "via": fid, "via_name": base_graph.functions[fid].qualname,
                               "confidence": edge.confidence, "relation": "calls-deleted"}
    return sorted(out.values(), key=lambda r: (r["file"], r["start_line"]))


def analyze_change(access: RepoAccess, base: str | None, head: str | None, depth: int = 3) -> dict[str, Any]:
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    changes = detect_changes(access, base, head)
    timings["detect_ms"] = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    head_graph = graph_at(access, changes["head"])
    base_graph = graph_at(access, changes["base"])
    timings["graph_ms"] = (time.perf_counter() - t1) * 1000

    t2 = time.perf_counter()
    changed_ids = [f["id"] for f in changes["functions"] if f["status"] != "deleted" and f["id"] in head_graph.functions]
    deleted_ids = [f["id"] for f in changes["functions"] if f["status"] == "deleted" and f["id"] in base_graph.functions]
    report = impact(head_graph, changed_ids, max_depth=depth)
    broken = _broken_by_deletion(base_graph, head_graph, deleted_ids)
    known = {r["id"] for r in report["affected"]}
    for row in broken:  # a caller of a deleted function is affected directly (and most seriously)
        if row["id"] in known:
            for r in report["affected"]:
                if r["id"] == row["id"]:
                    r.update(relation="calls-deleted", depth=1, via=row["via"], via_name=row["via_name"])
        else:
            report["affected"].insert(0, row)
    _recount(report)
    report["importers"] = _importers(head_graph, changes, report)
    report["apis"] = _apis(head_graph, changes, report)
    for row in report["affected"]:
        info = head_graph.functions.get(row["id"])
        row["api"] = info.api if info is not None else None
        row["risk"] = component_risk(row)
    timings["impact_ms"] = (time.perf_counter() - t2) * 1000
    callers = head_graph.callers_of()
    risk = assess(changes, report, {f["id"]: len(callers.get(f["id"], {})) for f in changes["functions"]})
    tests = recommend(head_graph, changes, report)
    timings["total_ms"] = (time.perf_counter() - t0) * 1000
    return {
        "changes": changes,
        "impact": report,
        "risk": risk,
        "tests": tests,
        "graph_stats": _graph_stats(head_graph),
        "timings": {k: round(v, 1) for k, v in timings.items()},
    }


def _importers(graph: CallGraph, changes: dict[str, Any], report: dict[str, Any]) -> list[dict[str, Any]]:
    """Files that import a changed code file but have no affected function (module-level dependency only).

    A change to constants, types or module state can affect them without any function call between them.
    """
    changed_files = {f["path"] for f in changes["files"] if f["code"] and f["status"] != "deleted"}
    reached = {r["file"] for r in report["affected"]}
    rows = []
    for src, targets in sorted(graph.importers_of(changed_files).items()):
        if src not in reached:
            rows.append({"file": src, "imports": sorted(targets), "is_test": _is_test_file(graph, src)})
    return rows


def _is_test_file(graph: CallGraph, file: str) -> bool:
    return any(f.is_test for f in graph.functions.values() if f.file == file) or "test" in file.lower().split("/")[-1]


def _apis(graph: CallGraph, changes: dict[str, Any], report: dict[str, Any]) -> list[dict[str, Any]]:
    """HTTP endpoints whose handler changed or is affected."""
    out = []
    for f in changes["functions"]:
        info = graph.functions.get(f["id"])
        if info is not None and info.api:
            out.append({"api": info.api, "function": info.qualname, "file": info.file, "how": "changed"})
    for r in report["affected"]:
        info = graph.functions.get(r["id"])
        if info is not None and info.api:
            out.append({"api": info.api, "function": info.qualname, "file": info.file, "how": f"affected (depth {r['depth']})"})
    return out


def _recount(report: dict[str, Any]) -> None:
    affected = report["affected"]
    files: dict[str, int] = {}
    for r in affected:
        files[r["file"]] = files.get(r["file"], 0) + 1
    report["files"] = [{"file": f, "functions": n} for f, n in sorted(files.items(), key=lambda kv: (-kv[1], kv[0]))]
    s = report["summary"]
    s.update(
        direct=sum(1 for r in affected if r["depth"] == 1), total=len(affected),
        code=sum(1 for r in affected if not r["is_test"]), tests=sum(1 for r in affected if r["is_test"]),
        files=len(files), possible=sum(1 for r in affected if r["confidence"] != CERTAIN),
        broken=sum(1 for r in affected if r.get("relation") == "calls-deleted"),
    )


def _graph_stats(graph: CallGraph) -> dict[str, Any]:
    defs = [f for f in graph.functions.values() if f.kind != "module"]
    return {
        "functions": sum(1 for f in defs if f.kind in ("function", "method")),
        "classes": sum(1 for f in defs if f.kind == "class"),
        "tests": sum(1 for f in defs if f.is_test),
        "links": sum(len(v) for v in graph.calls.values()),
        "files": len({f.file for f in graph.functions.values()}),
        "imports": sum(len(v) for v in graph.imports.values()),
        "apis": sum(1 for f in defs if f.api),
        "parsers": dict(graph.parser),
        "skipped_files": graph.skipped_files[:20],
    }


def repo_overview(access: RepoAccess) -> dict[str, Any]:
    info = access.info()
    graph = graph_at(access, info["head"]) if info["head"] else CallGraph()
    return {**info, "code": _graph_stats(graph)}
