"""CodeGuard AI endpoints, end to end against a real Git repository registered as a local repository."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import get_settings
from backend.main import app
from tests.test_impact import API, CORE, TESTS

client = TestClient(app)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, rel: str, text: str) -> None:
    (repo / rel).parent.mkdir(parents=True, exist_ok=True)
    (repo / rel).write_text(text, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    repo = tmp_path / "shop"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")
    for rel, text in {"pkg/__init__.py": "", "pkg/core.py": CORE, "pkg/api.py": API, "tests/test_core.py": TESTS}.items():
        _write(repo, rel, text)
    _write(repo, "README.md", "# shop\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    c1 = _git(repo, "rev-parse", "HEAD")
    _write(repo, "pkg/core.py", CORE.replace("return 41", "return 40 + 1"))
    _git(repo, "commit", "-q", "-am", "change helper")
    c2 = _git(repo, "rev-parse", "HEAD")
    # delete register(); setup() still calls it -> broken
    _write(repo, "pkg/api.py", API.replace("def register(callback):\n    return callback\n\n\n", ""))
    _git(repo, "commit", "-q", "-am", "remove register")
    c3 = _git(repo, "rev-parse", "HEAD")
    # uncommitted: modify compute(), add an untracked module
    _write(repo, "pkg/core.py", CORE.replace("return 40 + 1", "return 41").replace("helper() + x", "helper() + x * 1"))
    _write(repo, "pkg/extra.py", "from .core import compute\n\n\ndef double(x):\n    return compute(x) * 2\n")
    return repo, c1, c2, c3


def _register(repo: Path) -> str:
    response = client.post("/repository/clone", json={"url": str(repo), "index": False})
    assert response.status_code == 201, response.text
    return response.json()["repository"]


def test_status_and_health():
    status = client.get("/", headers={"accept": "application/json"}).json()
    assert status["name"] == "CodeGuard AI" and status["status"] == "running"
    redirect = client.get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert redirect.status_code == 307 and redirect.headers["location"] == "/app"
    assert client.get("/health").json() == {"status": "healthy", "name": "CodeGuard AI"}
    assert client.get("/v1").status_code == 200


def test_local_repository_info(project):
    repo, *_ = project
    name = _register(repo)
    assert name == "local/shop"
    info = client.get("/repository/info", params={"repository": name}).json()
    assert info["local"] and info["commits"] == 3 and info["branch"] == "main" and "main" in info["branches"]
    assert info["code"]["functions"] >= 8 and info["code"]["tests"] == 1 and info["dirty"]
    assert info["languages"]["python"] == 4 and len(info["recent_commits"]) == 3
    assert client.post("/repository/clone", json={"url": str(repo), "index": False}).status_code == 409


def test_analyze_commit_deletion_range_and_working_tree(project):
    repo, c1, c2, c3 = project
    name = _register(repo)

    one = client.post("/analyze", json={"repository": name, "head": c2}).json()
    assert [(f["qualname"], f["status"]) for f in one["result"]["changes"]["functions"]] == [("helper", "modified")]
    assert one["result"]["impact"]["summary"]["direct"] == 2 and one["summary"]["impact_tests"] == 1
    assert one["base"] == c1 and one["head"] == c2

    deleted = client.post("/analyze", json={"repository": name, "head": c3}).json()
    funcs = {f["qualname"]: f["status"] for f in deleted["result"]["changes"]["functions"]}
    assert funcs == {"register": "deleted"}
    broken = [r for r in deleted["result"]["impact"]["affected"] if r["relation"] == "calls-deleted"]
    assert [r["qualname"] for r in broken] == ["setup"] and deleted["result"]["impact"]["summary"]["broken"] == 1
    assert deleted["risk_level"] == "high" and deleted["result"]["risk"]["factors"][0]["key"] == "breaking"
    assert broken[0]["risk"] == "high"
    assert one["risk_level"] in ("low", "medium") and 0.3 <= one["result"]["risk"]["confidence"] <= 0.95

    span = client.post("/analyze", json={"repository": name, "base": c1, "head": c3, "depth": 2}).json()
    assert {f["qualname"] for f in span["result"]["changes"]["functions"]} == {"helper", "register"}

    working = client.post("/analyze", json={"repository": name, "head": "WORKING"}).json()
    wf = {f["qualname"]: f["status"] for f in working["result"]["changes"]["functions"]}
    assert wf == {"helper": "modified", "compute": "modified", "double": "added"}
    assert working["title"] == "Uncommitted changes"
    assert any(f["path"] == "pkg/extra.py" and f["status"] == "added" for f in working["result"]["changes"]["files"])

    stored = client.get(f"/analysis/{one['id']}").json()
    assert stored["result"]["changes"]["functions"][0]["qualname"] == "helper"
    graph = client.get(f"/analysis/{one['id']}/graph").json()
    roles = {n["label"]: n["role"] for n in graph["nodes"]}
    assert roles["helper"] == "changed" and roles["compute"] == "affected" and roles["test_compute"] == "test"
    assert any(e["source"] == "pkg/core.py::compute" and e["target"] == "pkg/core.py::helper" for e in graph["edges"])
    history = client.get("/analyses", params={"repository": name}).json()["analyses"]
    assert len(history) == 4 and history[0]["id"] == working["id"]
    assert client.delete(f"/analysis/{one['id']}").status_code == 200
    assert client.get(f"/analysis/{one['id']}").status_code == 404


def test_analyze_errors(project, monkeypatch):
    repo, *_ = project
    name = _register(repo)
    assert client.post("/analyze", json={"repository": name, "head": "no-such-branch"}).status_code == 404
    assert client.post("/analyze", json={"repository": name, "base": "HEAD", "head": "HEAD"}).status_code == 400
    assert client.post("/analyze", json={"repository": name, "head": "--output=x"}).status_code == 400
    # the primary GitHub repository has no clone in tests, and WORKING is only for local repositories
    assert client.post("/analyze", json={"head": "WORKING"}).status_code == 400
    monkeypatch.setenv("LOCAL_REPOS_ENABLED", "false")
    get_settings.cache_clear()
    assert client.post("/repository/clone", json={"url": str(repo.parent), "index": False}).status_code == 403
