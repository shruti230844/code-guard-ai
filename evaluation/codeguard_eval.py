"""Evaluate CodeGuard AI's static analysis against runtime ground truth from a repository's own tests.

Ground truth = what really happens when the repository's test suite runs (evaluation/codeguard_tracer.py):
  * runtime call links: function A called function B (both defined in the repository)
  * test coverage: test T executed function F
Measured:
  1. Call links       recall = static links that also happened / links that happened
                      observable precision = static links that happened / static links whose two ends both ran
                      (a link between functions that never ran cannot be confirmed or refuted)
  2. Test selection   for every repository function executed by tests: the tests CodeGuard AI recommends
                      (callers that are tests, any depth) vs the tests that really executed it
  3. Impact           static callers up to depth 3 vs runtime callers up to depth 3 (non-test code)
Limits, stated in the report: tests only exercise some paths (unexecuted code is excluded, not counted
as wrong); dynamic dispatch the tests do exercise counts against recall.

    python -m evaluation.codeguard_eval --repo data/repos/pallets__itsdangerous --name pallets/itsdangerous
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import defaultdict, deque
from pathlib import Path
from statistics import mean
from typing import Any

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from analyzer.callgraph import CERTAIN, CallGraph, build_call_graph, impact  # noqa: E402

FN_KINDS = ("function", "method")


def run_traced_tests(repo: Path, pytest_args: list[str], timeout: int) -> tuple[dict[str, Any], float, str]:
    out = Path(tempfile.mkdtemp(prefix="cga-eval-")) / "trace.json"
    env = {**os.environ, "CODEGUARD_TRACE_ROOT": str(repo), "CODEGUARD_TRACE_OUT": str(out),
           "PYTHONPATH": os.pathsep.join([str(PROJECT), str(repo / "src"), str(repo)]), "PYTHONDONTWRITEBYTECODE": "1"}
    started = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "evaluation.codeguard_tracer", *pytest_args],
                          cwd=repo, env=env, capture_output=True, text=True, timeout=timeout)
    seconds = time.perf_counter() - started
    if not out.exists():
        raise SystemExit(f"pytest did not produce a trace (exit {proc.returncode}):\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    tail = (proc.stdout.strip().splitlines() or [""])[-1]
    return json.loads(out.read_text(encoding="utf-8")), seconds, tail


class Mapper:
    """Runtime (file, first line, name) -> static function id."""

    def __init__(self, graph: CallGraph):
        self.by_file: dict[str, list] = defaultdict(list)
        for f in graph.functions.values():
            if f.kind in FN_KINDS:
                self.by_file[f.file].append(f)
        self.cache: dict[tuple[str, int, str], str | None] = {}

    def __call__(self, file: str, line: int, name: str) -> str | None:
        key = (file, line, name)
        if key not in self.cache:
            hits = [f for f in self.by_file.get(file, []) if f.name == name and f.start_line <= line <= f.end_line]
            self.cache[key] = min(hits, key=lambda f: f.end_line - f.start_line).id if hits else None
        return self.cache[key]


def test_id(nodeid: str, graph: CallGraph) -> str | None:
    base = nodeid.split("[")[0]
    file, _, rest = base.partition("::")
    fid = f"{file}::{rest.replace('::', '.')}"
    return fid if fid in graph.functions else None


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def _runtime_callers(edges: set[tuple[str, str]], target: str, depth: int, keep) -> set[str]:
    rev: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        rev[b].add(a)
    seen, queue = set(), deque([(target, 0)])
    while queue:
        node, d = queue.popleft()
        if d >= depth:
            continue
        for c in rev.get(node, ()):
            if c not in seen and c != target:
                seen.add(c)
                queue.append((c, d + 1))
    return {c for c in seen if keep(c)}


def evaluate(repo: Path, name: str, pytest_args: list[str], timeout: int) -> dict[str, Any]:
    t0 = time.perf_counter()
    graph = build_call_graph(repo)
    build_seconds = time.perf_counter() - t0
    trace, test_seconds, pytest_tail = run_traced_tests(repo, pytest_args, timeout)
    m = Mapper(graph)
    fns = {fid for fid, f in graph.functions.items() if f.kind in FN_KINDS}
    is_test = lambda fid: graph.functions[fid].is_test  # noqa: E731

    runtime: set[tuple[str, str]] = set()
    unmapped = 0
    for cf, cl, cn, tf, tl, tn in trace["edges"]:
        a, b = m(cf, cl, cn), m(tf, tl, tn)
        if a is None or b is None:
            unmapped += 1
            continue
        if a != b:
            runtime.add((a, b))
    executed_by_test: dict[str, set[str]] = defaultdict(set)  # function -> static test ids that ran it
    executed: set[str] = set()
    for nodeid, called in trace["tests"].items():
        tid = test_id(nodeid, graph)
        for f, line, n in called:
            fid = m(f, line, n)
            if fid is None:
                continue
            executed.add(fid)
            if tid is not None and fid != tid:
                executed_by_test[fid].add(tid)
    for a, b in runtime:
        executed.update((a, b))

    static_certain = {(a, b) for a, es in graph.calls.items() for b, e in es.items() if e.kind == "call" and e.confidence == CERTAIN and a in fns and b in fns}
    static_possible = {(a, b) for a, es in graph.calls.items() for b, e in es.items() if e.kind == "call" and e.confidence != CERTAIN and a in fns and b in fns}
    observable = lambda s: {(a, b) for a, b in s if a in executed and b in executed}  # noqa: E731
    hit_c, hit_p = static_certain & runtime, static_possible & runtime
    http = sum(1 for es in graph.calls.values() for e in es.values() if e.kind == "http")
    links = {
        "http_links": http,  # test client -> route handler: indirect by nature, excluded from link metrics
        "runtime_links": len(runtime), "static_certain": len(static_certain), "static_possible": len(static_possible),
        "recall_certain": _ratio(len(hit_c), len(runtime)),
        "recall_all": _ratio(len(hit_c | hit_p), len(runtime)),
        "precision_certain_observable": _ratio(len(hit_c), len(observable(static_certain))),
        "precision_possible_observable": _ratio(len(hit_p), len(observable(static_possible))),
        "observable_certain": len(observable(static_certain)), "observable_possible": len(observable(static_possible)),
        "unmapped_runtime_calls": unmapped,
    }
    missed = sorted(runtime - static_certain - static_possible)
    examples_missed = [f"{graph.functions[a].qualname} -> {graph.functions[b].qualname}" for a, b in missed[:15]]

    # 2. test selection, per executed non-test function
    rec_scores, prec_scores, any_hit = [], [], 0
    tp = fn_ = fp = 0
    targets = [f for f in sorted(executed_by_test) if f in fns and not is_test(f)]
    for f in targets:
        rep = impact(graph, [f], max_depth=6, limit=2000)
        predicted = {r["id"] for r in rep["affected"] if r["is_test"] and r["kind"] in FN_KINDS}
        actual = executed_by_test[f]
        inter = predicted & actual
        tp += len(inter)
        fn_ += len(actual - predicted)
        fp += len(predicted - actual)
        rec_scores.append(len(inter) / len(actual))
        if predicted:
            prec_scores.append(len(inter) / len(predicted))
        any_hit += bool(inter)
    tests = {
        "functions_evaluated": len(targets),
        "recall_macro": round(mean(rec_scores), 4) if rec_scores else None,
        "precision_macro": round(mean(prec_scores), 4) if prec_scores else None,
        "recall_micro": _ratio(tp, tp + fn_), "precision_micro": _ratio(tp, tp + fp),
        "functions_with_a_correct_test": _ratio(any_hit, len(targets)),
    }

    # 3. impact: callers up to depth 3 (non-test code)
    i_rec, i_prec = [], []
    keep = lambda fid: fid in graph.functions and not is_test(fid)  # noqa: E731
    for f in targets:
        actual = _runtime_callers(runtime, f, 3, keep)
        if not actual:
            continue
        rep = impact(graph, [f], max_depth=3, limit=2000)
        predicted = {r["id"] for r in rep["affected"] if not r["is_test"] and r["kind"] in FN_KINDS}
        observable_pred = {p for p in predicted if p in executed}
        i_rec.append(len(predicted & actual) / len(actual))
        if observable_pred:
            i_prec.append(len(observable_pred & actual) / len(observable_pred))
    impact_scores = {"functions_with_runtime_callers": len(i_rec),
                     "recall_macro": round(mean(i_rec), 4) if i_rec else None,
                     "observable_precision_macro": round(mean(i_prec), 4) if i_prec else None}

    defs = [f for f in graph.functions.values() if f.kind in FN_KINDS]
    return {
        "repository": name, "path": str(repo),
        "head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip(),
        "static": {"functions": len(defs), "tests": sum(1 for f in defs if f.is_test), "build_seconds": round(build_seconds, 2),
                   "parsers": graph.parser, "skipped_files": graph.skipped_files},
        "runtime": {"tests_run": len(trace["tests"]), "pytest": pytest_tail, "seconds": round(test_seconds, 1),
                    "functions_executed": len(executed & fns)},
        "call_links": links, "test_selection": tests, "impact_depth3": impact_scores,
        "examples_missed_links": examples_missed,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("pytest_args", nargs="*")
    args = parser.parse_args()
    result = evaluate(args.repo.resolve(), args.name, args.pytest_args, args.timeout)
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
