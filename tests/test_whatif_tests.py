"""Phases 5-6: What-If analysis, test recommendations and the test sandbox."""

from pathlib import Path

import pytest

from analyzer import sandbox
from analyzer.repo import RepoError
from backend.config import get_settings
from tests.test_codeguard_api import _register, client, project  # noqa: F401  (fixture)


def _whatif(name, **body):
    response = client.post("/what-if", json={"repository": name, **body})
    assert response.status_code == 200, response.text
    return response.json()


def test_what_if_behavior_delete_and_rename(project):  # noqa: F811
    repo, *_ = project
    name = _register(repo)
    behavior = _whatif(name, function="compute", change="behavior")
    rows = {r["qualname"]: r for r in behavior["result"]["impact"]["affected"]}
    assert {"handler", "Engine.run", "test_compute"} <= set(rows) and behavior["kind"] == "what-if"
    assert behavior["title"] == "What if: behavior compute"

    deleted = _whatif(name, function="helper", change="delete")
    broken = [r for r in deleted["result"]["impact"]["affected"] if r["relation"] == "calls-deleted"]
    assert {r["qualname"] for r in broken} == {"compute", "other"} and deleted["risk_level"] == "high"  # other: c.helper()
    renamed = _whatif(name, function="helper", new_code="def helper2():\n    return 41\n")
    assert renamed["result"]["change"] == "rename" and renamed["risk_level"] == "high"


def test_what_if_signature_checks_each_call_site(project):  # noqa: F811
    repo, *_ = project
    name = _register(repo)
    breaking = _whatif(name, function="compute", new_code="def compute(x, y):\n    return helper() + x + y\n")
    assert breaking["result"]["change"] == "signature"
    rows = {r["qualname"]: r for r in breaking["result"]["impact"]["affected"] if r["depth"] == 1}
    assert rows["handler"]["relation"] == "breaks-signature"
    assert "missing a required argument: 'y'" in rows["handler"]["call_check"]["problems"][0]
    assert breaking["risk_level"] == "high" and breaking["result"]["risk"]["factors"][0]["title"] == "Calls will break"

    compatible = _whatif(name, function="compute", new_code="def compute(x, y=0):\n    return helper() + x + y\n")
    direct = [r for r in compatible["result"]["impact"]["affected"] if r["depth"] == 1]
    assert direct and all(r["relation"] == "call" and not r["call_check"]["breaks"] for r in direct if "call_check" in r)
    assert compatible["result"]["impact"]["summary"]["broken"] == 0

    unchecked = _whatif(name, function="compute", change="signature")
    assert all(r["relation"] == "must-update" for r in unchecked["result"]["impact"]["affected"] if r["depth"] == 1 and r["relation"] != "reference")
    assert unchecked["result"]["notes"]

    assert client.post("/what-if", json={"repository": name, "function": "run"}).status_code == 409  # ambiguous
    assert client.post("/what-if", json={"repository": name, "function": "compute", "new_code": "def ("}).status_code == 400


def test_recommended_tests_and_reasons(project):  # noqa: F811
    repo, _c1, c2, _c3 = project
    name = _register(repo)
    record = client.post("/analyze", json={"repository": name, "head": c2}).json()
    tests = record["result"]["tests"]
    first = tests["tests"][0]
    assert first["nodeid"] == "tests/test_core.py::test_compute" and first["basis"] == "verified"
    assert first["reason"] == "test_compute → compute → helper"
    assert tests["commands"][0]["command"] == "python -m pytest -q tests/test_core.py::test_compute"


def test_sandbox_guards(project, monkeypatch):  # noqa: F811
    repo, _c1, c2, _c3 = project
    name = _register(repo)
    record = client.post("/analyze", json={"repository": name, "head": c2}).json()
    url = f"/analysis/{record['id']}/tests/run"
    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: None)
    response = client.post(url, json={"tests": ["tests/test_core.py::test_compute"]})
    assert response.status_code == 501 and "Podman is not installed" in response.json()["detail"]
    monkeypatch.setenv("TEST_SANDBOX_ENABLED", "false")
    get_settings.cache_clear()
    assert client.post(url, json={"tests": ["tests/test_core.py::test_compute"]}).status_code == 403


def test_sandbox_commands_parsing_and_validation(tmp_path, project):  # noqa: F811
    repo, *_ = project
    install, test = sandbox.build_commands("podman", "img", Path("/c"), Path("/o"), "vol", "n", ["tests/t.py::test_a"])
    assert "--network=none" in test and "--network=none" not in install
    assert {"--cap-drop=ALL", "--pids-limit", "/venv/bin/python"} <= set(test) and test[-1] == "tests/t.py::test_a"
    assert "-v" in test and any(a.endswith(":/work:ro,Z") for a in test)
    with pytest.raises(RepoError):
        sandbox.validate_nodeids(["../etc/passwd.py"], repo)
    with pytest.raises(RepoError):
        sandbox.validate_nodeids(["tests/test_core.py; rm -rf /"], repo)
    assert sandbox.validate_nodeids(["tests/test_core.py::test_compute"], repo) == ["tests/test_core.py::test_compute"]
    report = tmp_path / "r.xml"
    report.write_text('<testsuites><testsuite><testcase classname="tests.test_core" name="test_ok" time="0.01"/>'
                      '<testcase classname="tests.test_core" name="test_bad" time="0.02"><failure message="assert 1 == 2"/></testcase>'
                      "</testsuite></testsuites>", encoding="utf-8")
    parsed = sandbox.parse_junit(report)
    assert [(r["test"], r["outcome"]) for r in parsed] == [("tests.test_core::test_ok", "passed"), ("tests.test_core::test_bad", "failed")]


def test_sandbox_run_with_fake_podman(project, monkeypatch, tmp_path):  # noqa: F811
    """The whole run path, with podman replaced by a fake that writes a JUnit report."""
    from analyzer.repo import RepoAccess

    repo, _c1, c2, _c3 = project
    calls = []

    def fake_run(cmd, **_kw):
        calls.append(cmd)
        if "--network=none" in cmd:
            out = next(a.split(":/out")[0] for a in cmd if ":/out" in a)
            Path(out, "report.xml").write_text('<testsuite><testcase classname="tests.test_core" name="test_compute" time="0.1"/></testsuite>', encoding="utf-8")

        class Done:
            returncode, stdout, stderr = 0, "1 passed", ""
        return Done()

    monkeypatch.setattr(sandbox.shutil, "which", lambda _name: "podman")
    result = sandbox.run_tests(RepoAccess(repo), c2, ["tests/test_core.py::test_compute"], get_settings(), runner=fake_run)
    assert result["status"] == "passed" and result["counts"]["passed"] == 1 and result["network"] == "none"
    assert calls[0][:3] == ["podman", "volume", "create"] and calls[-1][:3] == ["podman", "volume", "rm"]
