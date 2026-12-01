"""Risk assessment for a change: Low / Medium / High, a 0-100 score, a confidence, and the evidence.

The model is deliberately rule-based so every point can be explained and checked. Each factor says whether it
rests on *verified* facts (the diff, call links resolved from the code) or on *inferred* ones (links matched
by name only, test reachability through such links, size heuristics).

Factors and their maximum points:
  breaking      40  a deleted function is still called (verified call links)
  interface     25  a function's parameters changed and it has callers (15, +5 per further function)
  blast radius  25  how many functions are affected (log-scaled)
  api           15  an HTTP endpoint's handler changed or is affected
  untested      15  changed functions that no test reaches
  hotspot       10  a changed function has many direct callers (>= 8)
  size          10  lines changed (>100: 5, >500: 10)
Levels: score < 30 Low, < 60 Medium, else High. A breaking change is always High; a change touching only tests,
docs or notebooks is capped at Low.
"""

from __future__ import annotations

import math
from typing import Any

from analyzer.callgraph import CERTAIN

LOW, MEDIUM, HIGH = "low", "medium", "high"
BREAKING = ("calls-deleted", "breaks-signature")  # relations that mean "this caller will fail"


def level_for(score: float) -> str:
    score = max(0.0, min(100.0, score))  # scores outside 0-100 are clamped
    return LOW if score < 30 else MEDIUM if score < 60 else HIGH


def assess(changes: dict[str, Any], report: dict[str, Any], graph_callers: dict[str, int]) -> dict[str, Any]:
    """`graph_callers`: number of direct callers for each changed function id (at the new revision)."""
    funcs = [f for f in changes["functions"]]
    code_funcs = [f for f in funcs if not f.get("is_test")]
    affected = report["affected"]
    s = report["summary"]
    factors: list[dict[str, Any]] = []

    def factor(key: str, points: float, title: str, detail: str, evidence: list[str], basis: str) -> None:
        if points > 0:
            factors.append({"key": key, "points": round(points, 1), "title": title, "detail": detail,
                            "evidence": evidence[:8], "basis": basis})

    broken = [r for r in affected if r.get("relation") in BREAKING]
    if broken:
        certain = [r for r in broken if r["confidence"] == CERTAIN]
        removed = all(r["relation"] == "calls-deleted" for r in broken)
        factor("breaking", 40, "Removed code is still called" if removed else "Calls will break",
               f"{len(broken)} function(s) call code in a way this change breaks; they will fail unless updated.",
               [f"{r['qualname']} ({r['file']}:{r['start_line']}) "
                + (f"calls deleted {r['via_name']}" if r["relation"] == "calls-deleted"
                   else f"calls {r['via_name']}: " + "; ".join((r.get("call_check") or {}).get("problems", [])[:2]))
                for r in broken],
               "verified" if certain else "inferred")

    sig = [f for f in code_funcs if f.get("signature_changed") and graph_callers.get(f["id"], 0) > 0]
    if sig:
        factor("interface", min(25, 15 + 5 * (len(sig) - 1)), "Function signatures changed",
               "Parameters changed on functions that other code calls; existing calls may pass the wrong arguments.",
               [f"{f['qualname']}: {f['signature_before']} → {f['signature']} ({graph_callers.get(f['id'], 0)} caller(s))" for f in sig],
               "verified")

    n = s.get("code", 0)
    if n:
        possible_share = s.get("possible", 0) / max(1, s.get("total", 1))
        factor("blast", min(25.0, 6 * math.log2(1 + n)), "Blast radius",
               f"{n} other function(s) can behave differently ({s.get('direct', 0)} directly) across {s.get('files', 0)} file(s).",
               [f"depth {r['depth']}: {'top-level code' if r.get('kind') == 'module' else r['qualname']} ({r['file']})"
                for r in affected if not r["is_test"]][:8],
               "verified" if possible_share < 0.5 else "inferred")

    apis = report.get("apis", [])
    if apis:
        changed_api = [a for a in apis if a["how"] == "changed"]
        factor("api", 15 if changed_api else 10, "HTTP endpoints affected",
               "Behaviour visible to API clients can change.", [f"{a['api']} → {a['function']} ({a['how']})" for a in apis],
               "verified")

    reached = _reached_by_tests(report)
    untested = [f for f in code_funcs if f["status"] != "added" and f["id"] not in reached and f.get("kind") != "module"]
    considered = [f for f in code_funcs if f["status"] != "added" and f.get("kind") != "module"]
    if untested and considered:
        share = len(untested) / len(considered)
        factor("untested", 15 * share, "Changed code without tests",
               f"{len(untested)} of {len(considered)} changed function(s) are not reached by any test found in the repository.",
               [f"{f['qualname']} ({f['file']})" for f in untested], "inferred")

    hot = sorted(((graph_callers.get(f["id"], 0), f) for f in code_funcs), key=lambda x: -x[0])
    if hot and hot[0][0] >= 8:
        factor("hotspot", 10, "Widely used code changed", "A changed function is called from many places.",
               [f"{f['qualname']}: {c} direct callers" for c, f in hot if c >= 8], "verified")

    lines = changes["stats"]["added_lines"] + changes["stats"]["removed_lines"]
    if lines > 100:
        factor("size", 10 if lines > 500 else 5, "Large change", f"{lines} lines added or removed.",
               [f"{f['path']}: +{f['added_lines']} −{f['removed_lines']}" for f in sorted(changes["files"], key=lambda f: -(f["added_lines"] + f["removed_lines"]))[:5]],
               "verified")

    score = min(100.0, sum(f["points"] for f in factors))
    level = level_for(score)
    notes = []
    if broken:
        level = HIGH
        notes.append("High because existing calls will fail.")
    only_low_risk = all(f.get("is_test") or f.get("language") == "notebook" for f in funcs) and not broken
    if not code_funcs and changes["stats"]["code_files"] == 0:
        level, score = LOW, min(score, 10.0)
        notes.append("Only non-code files changed (docs, configuration or data).")
    elif only_low_risk and funcs:
        level, score = LOW, min(score, 29.0)
        notes.append("Only tests or notebooks changed.")

    total = max(1, s.get("total", 0))
    confidence = 0.9 - 0.4 * (s.get("possible", 0) / total) - (0.15 if s.get("truncated") else 0.0)
    if report.get("skipped_files"):
        confidence -= 0.1
    confidence = round(max(0.3, min(0.95, confidence)), 2)
    return {
        "level": level, "score": round(score, 1), "confidence": confidence,
        "factors": sorted(factors, key=lambda f: -f["points"]), "notes": notes,
        "summary": _sentence(level, factors, s),
    }


def _reached_by_tests(report: dict[str, Any]) -> set[str]:
    """Changed functions that some test reaches (walking `via` links back from each affected test)."""
    by_id = {r["id"]: r for r in report["affected"]}
    targets = {t["id"] for t in report.get("targets", [])}
    reached: set[str] = set()
    for r in report["affected"]:
        if not r["is_test"]:
            continue
        cur, guard = r, 0
        while cur is not None and guard < 20:
            via = cur["via"]
            if via in targets:
                reached.add(via)
                break
            cur, guard = by_id.get(via), guard + 1
    return reached


def _sentence(level: str, factors: list[dict[str, Any]], s: dict[str, Any]) -> str:
    if not factors:
        return f"{level.capitalize()} risk: nothing else in the repository depends on the changed code."
    top = ", ".join(f["title"].lower() for f in sorted(factors, key=lambda f: -f["points"])[:3])
    return f"{level.capitalize()} risk, mainly: {top}."


def component_risk(row: dict[str, Any]) -> str:
    """Risk for one affected function, for colouring lists and graphs."""
    if row.get("relation") in BREAKING:
        return HIGH
    if row.get("api") and row["depth"] <= 2:
        return HIGH if row["confidence"] == CERTAIN else MEDIUM
    if row["depth"] == 1 and row["confidence"] == CERTAIN:
        return MEDIUM
    return LOW
