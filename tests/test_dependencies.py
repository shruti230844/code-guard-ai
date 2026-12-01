"""Phase 3: dependency analysis (Tree-sitter JS/TS, import graph, API endpoints)."""

from pathlib import Path

from analyzer import js_ts
from analyzer.callgraph import build_call_graph, impact

JS = {
    "src/db.js": "class Store {\n  constructor(url) { this.url = url; }\n  findById(id) { return this.query(id); }\n  query(id) { return id; }\n}\nmodule.exports = { Store };\n",
    "src/users.js": (
        "const { Store } = require('./db');\n"
        "const store = new Store('x');\n"
        "function getUser(id) {\n  return store.findById(id);\n}\n"
        "module.exports = { getUser };\n"
    ),
    "src/app.js": (
        "const express = require('express');\n"
        "const users = require('./users');\n"
        "const app = express();\n"
        "app.get('/users/:id', (req, res) => {\n  res.json(users.getUser(req.params.id));\n});\n"
        "function health(req, res) { res.send('ok'); }\n"
        "app.get('/health', health);\n"
    ),
}

PY_API = {
    "api/__init__.py": "",
    "api/models.py": "LIMIT = 10\n\n\ndef load(n):\n    return list(range(n))\n",
    "api/routes.py": (
        "from fastapi import APIRouter\nfrom api.models import load\n\nrouter = APIRouter()\n\n\n"
        "@router.get('/items')\ndef items():\n    return load(3)\n\n\n"
        "@router.api_route('/sync', methods=['POST', 'PUT'])\ndef sync():\n    return items()\n"
    ),
    "api/config.py": "from api.models import LIMIT\n\nPAGE = LIMIT * 2\n",
}


def test_tree_sitter_is_used_for_javascript():
    assert js_ts.AVAILABLE
    graph = build_call_graph(Path("."), JS)
    assert graph.parser["javascript/typescript"] == "tree-sitter"
    route = graph.functions["src/app.js::<GET /users/:id>"]
    assert route.api == "GET /users/:id"
    assert graph.functions["src/app.js::health"].api == "GET /health"  # named handler passed to app.get
    rows = {r["qualname"]: r for r in impact(graph, ["src/db.js::Store.query"], max_depth=5)["affected"]}
    assert rows["Store.findById"]["depth"] == 1  # this.query()
    assert rows["getUser"]["depth"] == 2 and rows["getUser"]["confidence"] == "possible"  # store.findById(): type unknown
    assert rows["<GET /users/:id>"]["depth"] == 3  # users.getUser() via `const users = require('./users')`
    ctor = {r["qualname"] for r in impact(graph, ["src/db.js::Store.constructor"])["affected"]}
    assert "<module>" in ctor  # `new Store('x')` at module level of users.js
    assert graph.imports["src/app.js"] == {"src/users.js"} and graph.imports["src/users.js"] == {"src/db.js"}


def test_call_interface_ignores_type_annotations():
    from analyzer.callgraph import file_functions

    def params(rel, text, name):
        return next(f for f in file_functions(rel, text) if f.name == name)

    a = params("m.py", "from typing import Union\ndef f(x: Union[str, bytes], *, y: int = 1) -> str:\n    pass\n", "f")
    b = params("m.py", "def f(x: str | bytes, *, y: int = 1) -> str:\n    pass\n", "f")
    c = params("m.py", "def f(x, y=1):\n    pass\n", "f")  # y is no longer keyword-only
    assert a.signature != b.signature and a.params == b.params == "x, *, y=1"
    assert c.params != a.params
    ts1 = params("m.ts", "function g(a: number, b?: string, c = 2) { return a; }\n", "g")
    ts2 = params("m.ts", "function g(a: bigint, b?: string, c: number = 2) { return a; }\n", "g")
    ts3 = params("m.ts", "function g(a: number, b: string) { return a; }\n", "g")
    assert ts1.params == ts2.params == "a, b?, c=" and ts3.params == "a, b"


TYPED = {
    "svc/__init__.py": "",
    "svc/repo.py": (
        "class Repo:\n    def __init__(self, path):\n        self.path = path\n\n"
        "    @property\n    def ready(self):\n        return self.check()\n\n"
        "    def check(self):\n        return True\n\n"
        "    def info(self):\n        return self.path\n"
    ),
    "svc/service.py": (
        "from fastapi import APIRouter\nfrom svc.repo import Repo\n\nrouter = APIRouter(prefix='/api/repos')\n\n\n"
        "class Service:\n    def __init__(self):\n        self.repo = Repo('x')\n\n"
        "    def status(self):\n        return self.repo.info()\n\n\n"
        "def describe(repo: Repo):\n    return repo.info() if repo.ready else None\n\n\n"
        "def build():\n    r = Repo('y')\n    return r.info()\n\n\n"
        "@router.get('/{name}/info')\ndef info_route(name: str):\n    return build()\n"
    ),
    "tests/test_api.py": "def test_info(client):\n    assert client.get(f'/api/repos/{1}/info?x=1').status_code == 200\n",
}


def test_types_properties_and_http_routes():
    from analyzer.callgraph import CERTAIN, POSSIBLE

    graph = build_call_graph(Path("."), TYPED)
    calls = graph.calls
    info = "svc/repo.py::Repo.info"
    assert calls["svc/service.py::Service.status"][info].confidence == CERTAIN  # self.repo = Repo(...)
    assert calls["svc/service.py::describe"][info].confidence == CERTAIN  # repo: Repo
    assert calls["svc/service.py::build"][info].confidence == CERTAIN  # r = Repo(...)
    assert calls["svc/service.py::describe"]["svc/repo.py::Repo.ready"].kind == "call"  # property read runs it
    assert graph.functions["svc/service.py::info_route"].api == "GET /api/repos/{name}/info"  # router prefix
    edge = calls["tests/test_api.py::test_info"]["svc/service.py::info_route"]
    assert edge.confidence == POSSIBLE and edge.kind == "http"  # matched by URL
    tests = {r["qualname"] for r in impact(graph, [info], max_depth=4)["affected"] if r["is_test"]}
    assert tests == {"test_info"}  # test -> route -> build -> Repo.info


def test_python_routes_and_file_imports():
    graph = build_call_graph(Path("."), PY_API)
    assert graph.functions["api/routes.py::items"].api == "GET /items"
    assert graph.functions["api/routes.py::sync"].api == "POST|PUT /sync"
    assert graph.imports["api/routes.py"] == {"api/models.py"}
    assert graph.importers_of({"api/models.py"}) == {"api/routes.py": {"api/models.py"}, "api/config.py": {"api/models.py"}}
    rows = {r["qualname"]: r for r in impact(graph, ["api/models.py::load"])["affected"]}
    assert rows["items"]["api"] == "GET /items" and rows["sync"]["depth"] == 2
