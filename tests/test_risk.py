"""Phase 4: risk assessment."""

from analyzer.risk import HIGH, LOW, MEDIUM, assess, component_risk, level_for


def _changes(functions, files=None, lines=(10, 2)):
    files = files or [{"path": "pkg/core.py", "code": True, "added_lines": lines[0], "removed_lines": lines[1], "status": "modified"}]
    return {"functions": functions, "files": files,
            "stats": {"added_lines": lines[0], "removed_lines": lines[1], "code_files": sum(1 for f in files if f["code"])}}


def _fn(qual, status="modified", **kw):
    return {"id": f"pkg/core.py::{qual}", "qualname": qual, "file": "pkg/core.py", "status": status, "kind": "function",
            "language": "python", "is_test": qual.startswith("test"), **kw}


def _row(qual, depth=1, via="pkg/core.py::helper", confidence="certain", relation="call", test=False, api=None):
    return {"id": f"pkg/x.py::{qual}", "qualname": qual, "file": "pkg/x.py", "start_line": 1, "depth": depth, "via": via,
            "via_name": via.split("::")[1], "confidence": confidence, "relation": relation, "is_test": test, "api": api}


def _report(rows, targets=("pkg/core.py::helper",), apis=(), truncated=False):
    files = {r["file"] for r in rows}
    return {"affected": rows, "targets": [{"id": t} for t in targets], "apis": list(apis),
            "summary": {"direct": sum(1 for r in rows if r["depth"] == 1), "total": len(rows),
                        "code": sum(1 for r in rows if not r["is_test"]), "tests": sum(1 for r in rows if r["is_test"]),
                        "files": len(files), "possible": sum(1 for r in rows if r["confidence"] != "certain"),
                        "truncated": truncated}}


def test_levels():
    assert level_for(0) == LOW and level_for(29.9) == LOW and level_for(30) == MEDIUM and level_for(60) == HIGH


def test_breaking_change_is_high_with_verified_evidence():
    rows = [_row("setup", relation="calls-deleted", via="pkg/core.py::register")]
    risk = assess(_changes([_fn("register", "deleted")]), _report(rows, targets=()), {})
    assert risk["level"] == HIGH and risk["factors"][0]["key"] == "breaking"
    assert risk["factors"][0]["basis"] == "verified" and "setup" in risk["factors"][0]["evidence"][0]


def test_signature_change_untested_and_blast_radius():
    fn = _fn("helper", signature="(x, y)", signature_before="(x)", signature_changed=True)
    rows = [_row(f"caller{i}") for i in range(10)]
    risk = assess(_changes([fn]), _report(rows), {"pkg/core.py::helper": 10})
    keys = {f["key"]: f for f in risk["factors"]}
    assert {"interface", "blast", "untested", "hotspot"} <= set(keys)
    assert keys["untested"]["basis"] == "inferred" and keys["interface"]["basis"] == "verified"
    assert risk["level"] == HIGH and "(x) → (x, y)" in keys["interface"]["evidence"][0]


def test_tested_small_change_is_low_and_test_reachability():
    rows = [_row("compute"), _row("test_compute", depth=2, via="pkg/x.py::compute", test=True)]
    risk = assess(_changes([_fn("helper")]), _report(rows), {"pkg/core.py::helper": 1})
    assert "untested" not in {f["key"] for f in risk["factors"]}  # test_compute reaches helper through compute
    assert risk["level"] == LOW and risk["confidence"] == 0.9


def test_only_tests_or_docs_is_capped_low():
    rows = [_row(f"c{i}") for i in range(40)]
    assert assess(_changes([_fn("test_a")]), _report(rows), {})["level"] == LOW
    docs = _changes([], files=[{"path": "README.md", "code": False, "added_lines": 900, "removed_lines": 0, "status": "modified"}], lines=(900, 0))
    risk = assess({**docs, "stats": {**docs["stats"], "code_files": 0}}, _report([]), {})
    assert risk["level"] == LOW and risk["notes"]


def test_api_and_confidence():
    rows = [_row("route", api="GET /items"), _row("maybe", confidence="possible")]
    risk = assess(_changes([_fn("helper")]), _report(rows, apis=[{"api": "GET /items", "function": "route", "how": "affected (depth 1)"}], truncated=True), {})
    assert any(f["key"] == "api" for f in risk["factors"])
    assert risk["confidence"] == round(0.9 - 0.4 * 0.5 - 0.15, 2)
    assert component_risk(rows[0]) == HIGH and component_risk(rows[1]) == LOW
    assert component_risk(_row("x", relation="calls-deleted")) == HIGH and component_risk(_row("y")) == MEDIUM
