"""What-If analysis: the impact of a hypothetical change to one function, without touching the repository.

Change types:
  behavior   the body changes, the interface stays: every caller (transitively) may behave differently
  signature  the parameters change: direct callers must be updated; for Python, each call site is checked
             against the new parameters (too few/many positional arguments, unknown or missing keywords)
  delete     the function is removed: direct callers break
  rename     callers of the old name break, like delete
Optionally the proposed new code of the function can be given; the change type is then inferred from it
(signature/rename/behavior) and calls it adds to other functions in the repository are listed.
"""

from __future__ import annotations

import ast
import inspect
from typing import Any

from analyzer.callgraph import CallGraph, FunctionInfo, find_functions, impact
from analyzer.repo import RepoError
from analyzer.risk import assess, component_risk

CHANGE_TYPES = ("behavior", "signature", "delete", "rename")


def _signature_from_args(args: ast.arguments) -> inspect.Signature:
    P = inspect.Parameter
    params: list[inspect.Parameter] = []
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    for i, a in enumerate(positional):
        kind = P.POSITIONAL_ONLY if i < len(args.posonlyargs) else P.POSITIONAL_OR_KEYWORD
        params.append(P(a.arg, kind, default=P.empty if defaults[i] is None else None))
    if args.vararg:
        params.append(P(args.vararg.arg, P.VAR_POSITIONAL))
    for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        params.append(P(a.arg, P.KEYWORD_ONLY, default=P.empty if d is None else None))
    if args.kwarg:
        params.append(P(args.kwarg.arg, P.VAR_KEYWORD))
    return inspect.Signature(params)


def _parse_new_def(code: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    try:
        tree = ast.parse(_dedent(code))
    except SyntaxError as error:
        raise RepoError(f"The proposed code does not parse: line {error.lineno}: {error.msg}") from None
    node = next((n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))), None)
    if node is None:
        raise RepoError("The proposed code must contain the new version of the function (def ...).")
    return node


def _dedent(code: str) -> str:
    import textwrap

    return textwrap.dedent(code).strip("\n") + "\n"


def check_call_sites(sources: dict[str, str], graph: CallGraph, target: FunctionInfo, callers: list[str],
                     new_args: ast.arguments) -> dict[str, dict[str, Any]]:
    """For each direct Python caller: does every call to `target` still bind to the new parameters?"""
    sig = _signature_from_args(new_args)
    is_method = target.kind == "method"
    out: dict[str, dict[str, Any]] = {}
    trees: dict[str, ast.Module] = {}
    for cid in callers:
        caller = graph.functions[cid]
        if caller.language != "python" or caller.file not in sources:
            continue
        if caller.file not in trees:
            try:
                trees[caller.file] = ast.parse(sources[caller.file])
            except SyntaxError:
                continue
        problems, sites = [], 0
        for node in ast.walk(trees[caller.file]):
            if not (isinstance(node, ast.Call) and caller.start_line <= node.lineno <= caller.end_line):
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
            if name != target.name:
                continue
            sites += 1
            if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
                problems.append(f"line {node.lineno}: uses *args/**kwargs, cannot be checked")
                continue
            positional = [None] * len(node.args)
            if is_method and isinstance(fn, ast.Attribute):
                positional = [None, *positional]  # self/cls is bound by the attribute access
            try:
                sig.bind(*positional, **{k.arg: None for k in node.keywords})
            except TypeError as error:
                problems.append(f"line {node.lineno}: {error}")
        if sites:
            breaks = any("cannot be checked" not in p for p in problems)
            out[cid] = {"call_sites": sites, "problems": problems, "breaks": breaks}
    return out


def what_if(graph: CallGraph, sources: dict[str, str], function_ref: str, change: str | None,
            new_code: str | None, depth: int) -> dict[str, Any]:
    matches = [f for f in find_functions(graph, function_ref) if f.kind != "module"]
    if not matches:
        raise RepoError(f"No function, method or class matches {function_ref!r}", status=404)
    if len(matches) > 1:
        raise RepoError("Several definitions match: " + ", ".join(f"{m.id}" for m in matches[:10])
                        + ". Pick one by its full id (file::name).", status=409)
    target = matches[0]
    notes: list[str] = []
    new_node = None
    if new_code and new_code.strip():
        if target.language not in ("python", "notebook"):
            raise RepoError("Proposed code is only analysed for Python functions; choose a change type instead.")
        new_node = _parse_new_def(new_code)
        old_params = target.params or ""
        from analyzer.callgraph import _py_params  # same normalisation as the indexed code

        new_params = _py_params(new_node)
        inferred = "rename" if new_node.name != target.name else "signature" if new_params != old_params else "behavior"
        if change and change != inferred:
            notes.append(f"The proposed code looks like a '{inferred}' change; analysed as '{inferred}'.")
        change = inferred
    change = change or "behavior"
    if change not in CHANGE_TYPES:
        raise RepoError(f"change must be one of {', '.join(CHANGE_TYPES)}")

    report = impact(graph, [target.id], max_depth=depth)
    direct = [r for r in report["affected"] if r["depth"] == 1]
    checks: dict[str, dict[str, Any]] = {}
    if change in ("delete", "rename"):
        for r in direct:
            if r["relation"] in ("call", "reference"):
                r["relation"] = "calls-deleted"
    elif change == "signature":
        if new_node is not None:
            checks = check_call_sites(sources, graph, target, [r["id"] for r in direct], new_node.args)
        for r in direct:
            c = checks.get(r["id"])
            if c is not None:
                r["call_check"] = c
                if c["breaks"]:
                    r["relation"] = "breaks-signature"
            elif r["relation"] == "call":
                r["relation"] = "must-update"  # no proposed code: every direct caller has to be reviewed
    for r in report["affected"]:
        r["api"] = graph.functions[r["id"]].api
        r["risk"] = "high" if r["relation"] in ("breaks-signature", "calls-deleted") else component_risk(r)

    new_calls: list[dict[str, Any]] = []
    if new_node is not None:
        known = {f.name: f for f in graph.functions.values() if f.kind in ("function", "class")}
        old_callees = set(graph.calls.get(target.id, {}))
        seen = set()
        for n in ast.walk(new_node):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in known:
                f = known[n.func.id]
                if f.id not in old_callees and f.id != target.id and f.id not in seen:
                    seen.add(f.id)
                    new_calls.append({"id": f.id, "qualname": f.qualname, "file": f.file})

    breaking = [r for r in report["affected"] if r["relation"] in ("breaks-signature", "calls-deleted")]
    report["summary"]["broken"] = len(breaking)
    status = "deleted" if change in ("delete", "rename") else "modified"
    changed = {**target.public(), "status": status, "signature_changed": change == "signature",
               "signature_before": target.signature}
    if new_node is not None:
        from analyzer.callgraph import _py_signature

        changed["signature"] = _py_signature(new_node)
    lines = len(_dedent(new_code).splitlines()) if new_code else max(1, target.end_line - target.start_line + 1)
    synthetic = {"functions": [changed],
                 "files": [{"path": target.file, "code": True, "added_lines": lines, "removed_lines": target.end_line - target.start_line + 1, "status": "modified"}],
                 "stats": {"added_lines": lines, "removed_lines": target.end_line - target.start_line + 1, "code_files": 1}}
    callers = graph.callers_of()
    risk = assess(synthetic, report, {target.id: len(callers.get(target.id, {}))})
    if change == "signature" and new_node is None:
        notes.append("No proposed code given: every direct caller is listed as 'must update'. Paste the new "
                     "function to check each call site against the new parameters.")
    return {"target": target.public(), "change": change, "impact": report, "risk": risk,
            "call_checks": checks, "new_calls": new_calls, "notes": notes}
