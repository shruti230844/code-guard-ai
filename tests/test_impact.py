import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from analyzer.callgraph import (
    build_call_graph,
    changed_in_version,
    file_functions,
    find_functions,
    impact,
    insertion_owner,
    notebook_changes,
    parse_unified_diff,
)
from backend.config import get_settings
from backend.main import app

client = TestClient(app)

CORE = '''\
def helper():
    return 41


def compute(x):
    return helper() + x


class Engine:
    def __init__(self):
        self.result = self.run()

    def run(self):
        return compute(1)


class FastEngine(Engine):
    def run(self):
        return super().run() * 2
'''
API = '''\
from .core import compute, Engine
from . import core as c


def handler():
    return compute(2)


def make():
    return Engine()


def register(callback):
    return callback


def setup():
    register(handler)


def other():
    return c.helper()
'''
TESTS = '''\
from pkg.core import compute


def test_compute():
    assert compute(1) == 42
'''
SOURCES = {"pkg/__init__.py": "", "pkg/core.py": CORE, "pkg/api.py": API, "tests/test_core.py": TESTS}


def by_name(report):
    return {r["qualname"]: r for r in report["affected"]}


def test_python_call_graph_and_transitive_impact():
    graph = build_call_graph(Path("."), SOURCES)
    rep = impact(graph, ["pkg/core.py::helper"], max_depth=6)
    rows = by_name(rep)
    assert rows["compute"]["depth"] == 1 and rows["compute"]["confidence"] == "certain"
    assert rows["other"]["depth"] == 1  # through `from . import core as c` -> c.helper()
    assert rows["handler"]["depth"] == 2 and rows["Engine.run"]["depth"] == 2
    assert rows["test_compute"]["is_test"] and rows["test_compute"]["depth"] == 2
    assert rows["setup"]["relation"] == "reference" and rows["setup"]["via_name"] == "handler"  # passed as a callback
    assert rows["Engine.__init__"]["via_name"] == "Engine.run"  # self.run()
    assert rows["FastEngine.run"]["via_name"] == "Engine.run"  # super().run()
    assert rows["make"]["via_name"] == "Engine.__init__"  # Engine() -> __init__
    assert rep["summary"]["tests"] == 1 and rep["summary"]["direct"] == 2 and not rep["summary"]["truncated"]
    deps = impact(graph, ["pkg/core.py::compute"])["dependencies"]
    assert [d["qualname"] for d in deps] == ["helper"]


def test_class_body_change_reaches_methods_and_their_callers():
    graph = build_call_graph(Path("."), SOURCES)
    rows = by_name(impact(graph, ["pkg/core.py::Engine"], max_depth=3))
    assert rows["Engine.run"]["relation"] == "member" and rows["Engine.__init__"]["depth"] == 1
    assert rows["make"]["depth"] == 2  # Engine() -> __init__ -> make
    assert rows["FastEngine.run"]["depth"] == 2  # super().run()


def test_depth_limit_marks_truncation():
    graph = build_call_graph(Path("."), SOURCES)
    rep = impact(graph, ["pkg/core.py::helper"], max_depth=1)
    assert {r["depth"] for r in rep["affected"]} == {1} and rep["summary"]["truncated"]


def test_find_functions_accepts_names_and_ids():
    graph = build_call_graph(Path("."), SOURCES)
    assert [f.id for f in find_functions(graph, "Engine.run")] == ["pkg/core.py::Engine.run"]
    assert [f.id for f in find_functions(graph, "pkg/core.py:compute")] == ["pkg/core.py::compute"]
    assert {f.qualname for f in find_functions(graph, "run")} == {"Engine.run", "FastEngine.run"}


def test_javascript_heuristic_graph():
    sources = {
        "src/utils.js": "export function add(a, b) {\n  return a + b;\n}\n",
        "src/app.ts": (
            "import { add } from './utils';\n"
            "export const total = (xs: number[]) => {\n  return add(xs[0], xs[1]);\n};\n"
            "class Cart {\n  sum() {\n    return this.totalOf();\n  }\n  totalOf() {\n    // add( in a comment is ignored\n    return total([1, 2]);\n  }\n}\n"
        ),
    }
    graph = build_call_graph(Path("."), sources)
    rows = by_name(impact(graph, ["src/utils.js::add"], max_depth=5))
    assert rows["total"]["depth"] == 1 and rows["total"]["confidence"] == "certain"
    assert rows["Cart.totalOf"]["depth"] == 2 and rows["Cart.sum"]["depth"] == 3


DIFF = """\
diff --git a/pkg/core.py b/pkg/core.py
index 1111111..2222222 100644
--- a/pkg/core.py
+++ b/pkg/core.py
@@ -6 +6 @@ def helper():
-    return helper() + x
+    return helper() + x + 0
@@ -14,0 +15,1 @@ class Engine:
+        # still inside run
"""


def test_parse_diff_and_map_lines_to_functions():
    files = parse_unified_diff(DIFF)
    assert files["pkg/core.py"]["old"] == [(6, 6)] and files["pkg/core.py"]["inserted_after"] == [14]
    assert files["pkg/core.py"]["inserted_text"] == ["        # still inside run"]
    defs = file_functions("pkg/core.py", CORE)
    changed = changed_in_version(defs, [(6, 6), (13, 13)])
    assert [f.qualname for f in changed] == ["compute", "Engine.run"]  # the method, not the whole class
    assert insertion_owner(defs, 14, "        x = 1").qualname == "Engine.run"  # appended to the end of a body
    assert insertion_owner(defs, 14, "    def stop(self):") is None  # a new method is not a change to run()
    assert insertion_owner(defs, 2, "") is None or insertion_owner(defs, 2, "").qualname == "helper"


def test_context_lines_are_not_changes():
    # a normal `git diff` (3 lines of context): the change is the first body line of compute();
    # the context reaches back into helper(), which must not be reported
    diff = (
        "diff --git a/pkg/core.py b/pkg/core.py\n--- a/pkg/core.py\n+++ b/pkg/core.py\n"
        "@@ -2,6 +2,6 @@ def helper():\n"
        "     return 41\n \n \n def compute(x):\n-    return helper() + x\n+    return helper() - x\n \n \n"
    )
    info = parse_unified_diff(diff)["pkg/core.py"]
    assert info["old"] == [(6, 6)] and info["new"] == [(6, 6)] and info["inserted_after"] == []
    assert [f.qualname for f in changed_in_version(file_functions("pkg/core.py", CORE), info["old"])] == ["compute"]


def _notebook(*cells: str) -> str:
    import json

    return json.dumps({"cells": [{"cell_type": "markdown", "source": ["# Title"]}]
                       + [{"cell_type": "code", "source": c.splitlines(keepends=True), "outputs": []} for c in cells]})


NB_V1 = _notebook(
    "%matplotlib inline\nimport numpy as np\n",
    "def sigmoid(z):\n    return 1 / (1 + np.exp(-z))\n",
    "def predict(x, w):\n    return sigmoid(x @ w)\n",
    "def test_predict():\n    assert predict(np.zeros(2), np.zeros(2)) == 0.5\n",
)


def test_notebook_functions_cells_and_impact():
    graph = build_call_graph(Path("."), {"model.ipynb": NB_V1})
    sig = graph.functions["model.ipynb::sigmoid"]
    assert sig.cell == 3 and sig.language == "notebook"  # cell 1 is markdown, cell 2 has the magic
    rows = by_name(impact(graph, [sig.id]))
    assert rows["predict"]["depth"] == 1 and rows["test_predict"]["is_test"]


def test_notebook_changes_compare_definitions():
    v2 = _notebook(
        "import numpy as np\n",
        "def sigmoid(z):\n    return 1.0 / (1.0 + np.exp(-z))\n",  # modified
        "def predict(x, w):\n    return sigmoid(x @ w)\n",  # unchanged (moved up one line)
        "def relu(z):\n    return np.maximum(z, 0)\n",  # added; test_predict deleted
    )
    changes = {f.qualname: status for f, status in notebook_changes("model.ipynb", NB_V1, v2)}
    assert changes == {"sigmoid": "modified", "relu": "added", "test_predict": "deleted"}


# ------------------------------------------------------------------ API, against a real git checkout
def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    clones = tmp_path / "repos"
    repo = clones / "acme__app"  # the primary repository in tests is acme/app
    repo.mkdir(parents=True)
    monkeypatch.setenv("REPO_CLONE_DIR", str(clones))
    get_settings.cache_clear()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")
    for rel, text in SOURCES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    (repo / "pkg/core.py").write_text(CORE.replace("return 41", "return 40 + 1"), encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "change helper")
    return repo


def test_impact_api_function_commit_and_diff(checkout):
    listing = client.get("/api/impact/functions", params={"q": "comp"}).json()
    assert listing["functions"][0]["qualname"] == "compute" and listing["functions"][0]["callers"] >= 2
    assert listing["functions"][0]["url"].startswith("https://github.com/acme/app/blob/")

    rep = client.get("/api/impact", params={"function": "helper", "depth": 2}).json()
    assert not rep["ambiguous"] and rep["targets"][0]["qualname"] == "helper"
    assert {"compute", "other", "handler", "Engine.run", "test_compute"} <= {r["qualname"] for r in rep["affected"]}

    amb = client.get("/api/impact", params={"function": "run"}).json()
    assert amb["ambiguous"] and len(amb["candidates"]) == 2
    assert client.get("/api/impact", params={"function": "nope"}).status_code == 404

    sha = _git(checkout, "rev-parse", "HEAD")
    commit = client.get("/api/impact/commit", params={"sha": sha[:7]}).json()
    assert [c["qualname"] for c in commit["changed"]] == ["helper"] and commit["changed"][0]["status"] == "modified"
    assert commit["summary"]["direct"] == 2
    first = client.get("/api/impact/commit", params={"sha": _git(checkout, "rev-parse", "HEAD~1")}).json()
    assert all(c["status"] == "added" for c in first["changed"]) and len(first["changed"]) >= 8
    assert client.get("/api/impact/commit", params={"sha": "zzzz"}).status_code == 400

    diff = client.post("/api/impact/diff", json={"diff": DIFF}).json()
    assert [c["qualname"] for c in diff["changed"]] == ["compute", "Engine.run"]
    assert client.post("/api/impact/diff", json={"diff": "not a diff"}).status_code == 400


def test_impact_api_without_checkout(monkeypatch, tmp_path):
    monkeypatch.setenv("REPO_CLONE_DIR", str(tmp_path / "empty"))
    get_settings.cache_clear()
    response = client.get("/api/impact/functions")
    assert response.status_code == 409 and "Index it first" in response.json()["detail"]
