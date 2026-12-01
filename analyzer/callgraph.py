"""Change-impact analysis: which functions are affected if a function changes.

A call graph is built from the repository's local clone:
  * Python: parsed with `ast`. Calls are resolved through local scopes, module functions, classes
    (constructor -> __init__), `self`/`cls`/`super()` methods (including base classes), `import x`,
    `from x import y as z` and relative imports. Functions passed as values (callbacks) count as references.
  * JavaScript / TypeScript: heuristic. Definitions are found with patterns and brace matching; calls are
    matched by name (same file first, then named imports, then a unique name elsewhere in the repository).
Edges that could only be matched by name are marked "possible"; everything else is "certain".

Impact of a function = everything that (transitively) calls or references it, i.e. code whose behaviour
can change when it changes, plus the tests among them. The functions it calls are listed as dependencies.
"""

from __future__ import annotations

import ast
import re
import threading
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from analyzer import js_ts
from ingestion.chunkers import MAX_FILE_BYTES, SKIP_DIRS

PY_EXT = {".py"}
NB_EXT = {".ipynb"}  # Jupyter notebooks: the code cells, in order, analysed as one Python module
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
MAX_NOTEBOOK_BYTES = 5_000_000  # notebooks carry outputs; only their code cells are read
CERTAIN, POSSIBLE = "certain", "possible"

# method names too generic to match by name alone (dict/list/str/file/... methods)
_GENERIC = {
    "get", "set", "put", "pop", "add", "append", "extend", "insert", "remove", "update", "items", "keys", "values",
    "copy", "clear", "sort", "index", "count", "find", "join", "split", "strip", "lstrip", "rstrip", "replace",
    "format", "lower", "upper", "startswith", "endswith", "encode", "decode", "read", "write", "close", "open",
    "send", "run", "start", "stop", "call", "apply", "bind", "map", "filter", "reduce", "forEach", "push", "then",
    "catch", "toString", "log", "info", "warning", "warn", "error", "debug", "exception", "__init__", "__call__",
}
_JS_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "function", "return", "typeof", "new", "await", "async", "constructor",
    "super", "import", "export", "require", "else", "do", "try", "with", "delete", "void", "in", "of", "class",
}


@dataclass
class FunctionInfo:
    id: str  # "<file>::<qualname>"
    name: str
    qualname: str
    file: str
    start_line: int
    end_line: int
    kind: str  # function | method | class | module
    language: str
    class_name: str | None = None
    is_test: bool = False
    cell: int | None = None  # notebooks: 1-based index of the cell (counting all cells) the definition starts in
    api: str | None = None  # HTTP endpoint this function serves, e.g. "GET /users/{id}" (FastAPI/Flask/Express)
    signature: str | None = None  # parameter list (and return annotation), for display
    params: str | None = None  # parameter names, kinds and defaults WITHOUT type annotations: the call interface
    is_property: bool = False  # @property / cached_property: reading the attribute runs the function

    def public(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Edge:
    target: str
    confidence: str  # certain | possible
    kind: str  # call | reference


@dataclass
class CallGraph:
    functions: dict[str, FunctionInfo] = field(default_factory=dict)
    calls: dict[str, dict[str, Edge]] = field(default_factory=lambda: defaultdict(dict))  # caller -> callee -> edge
    imports: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))  # file -> files it imports
    skipped_files: list[str] = field(default_factory=list)
    parser: dict[str, str] = field(default_factory=dict)  # language -> "ast" | "tree-sitter" | "patterns"

    def importers_of(self, files: set[str]) -> dict[str, set[str]]:
        """{importing file: the given files it imports} (direct imports only)."""
        out: dict[str, set[str]] = defaultdict(set)
        for src, targets in self.imports.items():
            hit = targets & files
            if hit and src not in files:
                out[src] |= hit
        return out

    def add_edge(self, caller: str, callee: str, confidence: str, kind: str) -> None:
        if caller == callee or callee not in self.functions:
            return
        old = self.calls[caller].get(callee)
        if old is None or (old.confidence == POSSIBLE and confidence == CERTAIN) or (old.kind == "reference" and kind == "call"):
            self.calls[caller][callee] = Edge(callee, confidence if old is None or confidence == CERTAIN else old.confidence, kind)

    def callers_of(self) -> dict[str, dict[str, Edge]]:
        reverse: dict[str, dict[str, Edge]] = defaultdict(dict)
        for caller, edges in self.calls.items():
            for callee, edge in edges.items():
                reverse[callee][caller] = Edge(caller, edge.confidence, edge.kind)
        return reverse

    def functions_in(self, file: str) -> list[FunctionInfo]:
        return [f for f in self.functions.values() if f.file == file]


def _is_test_path(rel: str) -> bool:
    p = PurePosixPath(rel)
    return (
        any(part in ("tests", "test", "__tests__", "spec") for part in p.parts[:-1])
        or p.name.startswith("test_")
        or p.stem.endswith(("_test", ".test", ".spec"))
    )


# ===================================================================== Jupyter notebooks
_MAGIC = re.compile(r"^\s*(?:[%!]|\?|\w[\w.]*\?\??\s*$)")


def notebook_source(text: str) -> tuple[str, list[int]]:
    """The notebook's code cells joined into one script, and the cell number of every line.

    IPython magics and shell escapes (`%matplotlib`, `!pip install`) become comments so the script parses;
    line count is kept, so line numbers map back to cells.
    """
    import json

    try:
        cells = json.loads(text).get("cells", [])
    except (ValueError, AttributeError):
        return "", []
    lines: list[str] = []
    cell_of: list[int] = []
    for number, cell in enumerate(cells, 1):
        if not isinstance(cell, dict) or cell.get("cell_type") != "code":
            continue
        source = cell.get("source", "")
        source = "".join(source) if isinstance(source, list) else str(source)
        for line in source.splitlines():
            lines.append("# " + line if _MAGIC.match(line) else line)
            cell_of.append(number)
        lines.append("")  # cells are separate statements
        cell_of.append(number)
    return "\n".join(lines), cell_of


def notebook_changes(rel: str, old_text: str, new_text: str) -> list[tuple[FunctionInfo, str]]:
    """Definitions added, deleted or whose code differs between two versions of a notebook.

    Notebook diffs are JSON, so their line numbers say nothing about code; definitions are compared instead.
    """
    def by_qual(text: str) -> dict[str, tuple[FunctionInfo, str]]:
        if not text:
            return {}
        source, _cells = notebook_source(text)
        lines = source.splitlines()
        return {
            f.qualname: (f, "\n".join(lines[f.start_line - 1 : f.end_line]))
            for f in file_functions(rel, text) if f.kind != "module"
        }

    old, new = by_qual(old_text), by_qual(new_text)
    out = [(f, "added") for q, (f, _code) in new.items() if q not in old]
    out += [(f, "modified") for q, (f, code) in new.items() if q in old and old[q][1] != code]
    out += [(f, "deleted") for q, (f, _code) in old.items() if q not in new]
    return sorted(out, key=lambda x: x[0].start_line)


# ===================================================================== Python
def _module_name(rel: str) -> str:
    parts = list(PurePosixPath(rel).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class _PyModule:
    def __init__(self, rel: str, tree: ast.Module):
        self.rel = rel
        self.name = _module_name(rel)
        self.is_package = rel.endswith("__init__.py")
        self.tree = tree
        self.defs: dict[str, tuple[ast.AST, FunctionInfo]] = {}  # qualname -> (node, info)
        self.classes: dict[str, ast.ClassDef] = {}
        self.imports: dict[str, tuple[str, str | None]] = {}  # alias -> (module, symbol or None)
        self.imported_modules: set[str] = set()  # every dotted module name this file imports

    def package(self, level: int) -> str:
        parts = self.name.split(".") if self.name else []
        if not self.is_package:
            parts = parts[:-1]
        return ".".join(parts[: len(parts) - (level - 1)] if level > 1 else parts)


_ROUTER_FACTORIES = {"APIRouter": "prefix", "Blueprint": "url_prefix", "Router": "prefix"}


def _router_prefixes(tree: ast.Module) -> dict[str, str]:
    """`router = APIRouter(prefix="/api/x")` / `bp = Blueprint(..., url_prefix="/x")` -> {"router": "/api/x"}."""
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            fn = node.value.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            key = _ROUTER_FACTORIES.get(name)
            if key:
                prefix = next((k.value.value for k in node.value.keywords if k.arg == key and isinstance(k.value, ast.Constant)), "")
                out[node.targets[0].id] = str(prefix or "")
    return out


def _is_property(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for d in node.decorator_list:
        name = d.id if isinstance(d, ast.Name) else d.attr if isinstance(d, ast.Attribute) else ""
        if name in ("property", "cached_property"):
            return True
    return False


def _py_defs(rel: str, tree: ast.Module) -> _PyModule:
    mod = _PyModule(rel, tree)
    test_file = _is_test_path(rel)
    prefixes = _router_prefixes(tree)
    lines = max((getattr(n, "end_lineno", 1) or 1 for n in ast.walk(tree) if hasattr(n, "end_lineno")), default=1)
    mod.defs["<module>"] = (tree, FunctionInfo(f"{rel}::<module>", "<module>", "<module>", rel, 1, lines, "module", "python", None, test_file))

    def collect(node: ast.AST, prefix: str, class_name: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = f"{prefix}{child.name}"
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                kind = "method" if class_name else "function"
                is_test = (test_file or rel.endswith(".ipynb")) and (child.name.startswith("test") or bool(class_name and class_name.split(".")[-1].startswith("Test")))
                info = FunctionInfo(f"{rel}::{qual}", child.name, qual, rel, start, child.end_lineno or child.lineno, kind, "python", class_name, is_test,
                                    api=_py_route(child.decorator_list, prefixes), signature=_py_signature(child), params=_py_params(child),
                                    is_property=_is_property(child))
                mod.defs[qual] = (child, info)
                collect(child, qual + ".", None)
            elif isinstance(child, ast.ClassDef):
                qual = f"{prefix}{child.name}"
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                info = FunctionInfo(f"{rel}::{qual}", child.name, qual, rel, start, child.end_lineno or child.lineno, "class", "python", None, test_file and child.name.startswith("Test"))
                mod.defs[qual] = (child, info)
                mod.classes[qual] = child
                collect(child, qual + ".", qual)
            else:
                collect(child, prefix, class_name)

    collect(tree, "", None)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                mod.imported_modules.add(a.name)
                if a.asname:
                    mod.imports[a.asname] = (a.name, None)
                else:  # `import a.b` binds `a`
                    top = a.name.split(".")[0]
                    mod.imports[top] = (top, None)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                pkg = mod.package(node.level)
                base = f"{pkg}.{base}".strip(".") if base else pkg
            mod.imported_modules.add(base)
            for a in node.names:
                if a.name != "*":
                    mod.imports[a.asname or a.name] = (base, a.name)
                    mod.imported_modules.add(f"{base}.{a.name}".strip("."))  # may be a submodule
    return mod


def _py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        text = f"({ast.unparse(node.args)})"
        return f"{text} -> {ast.unparse(node.returns)}" if node.returns is not None else text
    except Exception:  # very unusual syntax: no signature rather than no analysis
        return ""


def _py_params(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """How the function can be called: names, positional/keyword kinds and defaults; annotations ignored."""
    import copy

    try:
        args = copy.deepcopy(node.args)
        for a in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if a is not None:
                a.annotation = None
        return ast.unparse(args)
    except Exception:
        return ""


_HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "websocket"}


def _py_route(decorators: list[ast.expr], prefixes: dict[str, str] | None = None) -> str | None:
    """`@app.get("/x")`, `@router.post("/x")`, `@app.route("/x", methods=["POST"])` -> "GET /x" (FastAPI, Flask, ...).

    A module-level `router = APIRouter(prefix="/api")` is prepended (`@router.get("/x")` -> "GET /api/x")."""
    for d in decorators:
        if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.args):
            continue
        first = d.args[0]
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            continue
        owner = d.func.value.id if isinstance(d.func.value, ast.Name) else ""
        path = (prefixes or {}).get(owner, "") + first.value
        attr = d.func.attr.lower()
        if attr in _HTTP_VERBS:
            return f"{attr.upper()} {path or '/'}"
        if attr in ("route", "api_route"):
            methods = next((k.value for k in d.keywords if k.arg == "methods"), None)
            names = [e.value.upper() for e in getattr(methods, "elts", []) if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            return f"{'|'.join(names) or 'GET'} {path or '/'}"
    return None


_ROUTE_PARAM = re.compile(r"\{[^}/]+\}|:[A-Za-z_]\w*")


def route_regex(template: str) -> re.Pattern[str]:
    """"/users/{id}" or "/users/:id" -> a regex that matches concrete request paths (and f-string placeholders)."""
    parts, last = [], 0
    for m in _ROUTE_PARAM.finditer(template):
        parts.append(re.escape(template[last:m.start()]))
        parts.append(".+" if m.group(0).endswith(":path}") else "[^/]+")
        last = m.end()
    parts.append(re.escape(template[last:]))
    return re.compile("^" + "".join(parts) + "/?$")


def _request_path(node: ast.expr) -> str | None:
    """The path of `client.get("/x")` / `client.get(f"/x/{id}")` (placeholders become `0`), without the query."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr):
        text = "".join(v.value if isinstance(v, ast.Constant) else "0" for v in node.values)
    else:
        return None
    if not text.startswith("/"):
        return None
    return text.split("?")[0].split("#")[0]


def _own_nodes(node: ast.AST):
    """Nodes that belong to this definition, not to nested functions/classes (they are their own entries)."""
    if isinstance(node, ast.Module):
        stack = list(node.body)
    elif isinstance(node, ast.ClassDef):
        stack = [*node.body, *node.bases, *node.keywords]
    else:
        args = node.args  # type: ignore[attr-defined]
        stack = [*node.body, *args.defaults, *[d for d in args.kw_defaults if d is not None]]  # type: ignore[attr-defined]
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # decorators and defaults of nested defs run in this scope
            stack.extend(n.decorator_list)
            if not isinstance(n, ast.ClassDef):
                stack.extend([*n.args.defaults, *[d for d in n.args.kw_defaults if d is not None]])
            else:
                stack.extend(n.bases)
            continue
        yield n
        stack.extend(ast.iter_child_nodes(n))


class _PyResolver:
    def __init__(self, modules: dict[str, _PyModule], graph: CallGraph):
        self.modules = modules  # by module name
        self.graph = graph
        self._attr_types: dict[tuple[str, str], dict[str, tuple[_PyModule, str]]] = {}
        self.http_calls: list[tuple[str, str, str]] = []  # (caller id, METHOD, path) e.g. test client requests
        self.by_method: dict[str, list[str]] = defaultdict(list)
        self.by_property: dict[str, list[str]] = defaultdict(list)
        for mod in modules.values():
            for _n, info in mod.defs.values():
                if info.kind == "method":
                    self.by_method[info.name].append(info.id)
                    if info.is_property:
                        self.by_property[info.name].append(info.id)

    def module(self, name: str) -> _PyModule | None:
        if name in self.modules:
            return self.modules[name]
        matches = [m for n, m in self.modules.items() if n.endswith("." + name)]  # src/ layouts
        return matches[0] if len(matches) == 1 else None

    def lookup(self, mod: _PyModule, qual: str) -> str | None:
        if qual in mod.defs:
            info = mod.defs[qual][1]
            if info.kind == "class":
                init = mod.defs.get(f"{qual}.__init__")
                return init[1].id if init else info.id
            return info.id
        return None

    def import_target(self, mod: _PyModule, alias: str, attr: str | None = None, depth: int = 0) -> tuple[_PyModule | None, str | None]:
        """Resolve an imported alias (optionally `.attr` on it) to (module, qualname) inside the repository."""
        if alias not in mod.imports or depth > 4:
            return None, None
        base, symbol = mod.imports[alias]
        if symbol is None:  # `import pkg.mod as alias` -> alias.attr is a symbol of that module
            target = self.module(base)
            return (target, attr) if target else (None, None)
        target = self.module(base)
        if target is None:
            return None, None
        if symbol in target.defs:
            return target, f"{symbol}.{attr}" if attr else symbol
        submodule = self.module(f"{base}.{symbol}")  # `from pkg import module`
        if submodule is not None:
            return (submodule, attr) if attr else (None, None)
        if symbol in target.imports:  # re-export in a package __init__
            return self.import_target(target, symbol, attr, depth + 1)
        return None, None

    def method_in_class(self, mod: _PyModule, class_qual: str, method: str, seen: set[tuple[str, str]] | None = None) -> str | None:
        seen = seen if seen is not None else set()
        if (mod.rel, class_qual) in seen or class_qual not in mod.classes:
            return None
        seen.add((mod.rel, class_qual))
        found = mod.defs.get(f"{class_qual}.{method}")
        if found:
            return found[1].id
        for base in mod.classes[class_qual].bases:
            bmod, bqual = self.base_class(mod, base)
            if bmod and bqual:
                hit = self.method_in_class(bmod, bqual, method, seen)
                if hit:
                    return hit
        return None

    def base_class(self, mod: _PyModule, base: ast.expr) -> tuple[_PyModule | None, str | None]:
        if isinstance(base, ast.Name):
            if base.id in mod.classes:
                return mod, base.id
            return self.import_target(mod, base.id)
        if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
            return self.import_target(mod, base.value.id, base.attr)
        return None, None

    def resolve_name(self, mod: _PyModule, scope: str, name: str) -> list[tuple[str, str]]:
        # enclosing function scopes first (nested defs), then the module, then imports
        parts = scope.split(".") if scope and scope != "<module>" else []
        while parts:
            hit = self.lookup(mod, ".".join([*parts, name]))
            if hit and not mod.defs[".".join(parts)][1].kind == "class":
                return [(hit, CERTAIN)]
            parts.pop()
        hit = self.lookup(mod, name)
        if hit:
            return [(hit, CERTAIN)]
        tmod, tqual = self.import_target(mod, name)
        if tmod and tqual:
            hit = self.lookup(tmod, tqual)
            if hit:
                return [(hit, CERTAIN)]
        return []

    # ------------------------------------------------------------- types
    def class_ref(self, mod: _PyModule, expr: ast.expr | None, depth: int = 0) -> tuple[_PyModule, str] | None:
        """The repository class an expression or annotation names: X, mod.X, "X", Optional[X], X | None."""
        if expr is None or depth > 3:
            return None
        if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
            try:
                return self.class_ref(mod, ast.parse(expr.value, mode="eval").body, depth + 1)
            except SyntaxError:
                return None
        if isinstance(expr, ast.Subscript):  # Optional[X], Union[X, None]
            inner = expr.slice.elts if isinstance(expr.slice, ast.Tuple) else [expr.slice]
            for e in inner:
                hit = self.class_ref(mod, e, depth + 1)
                if hit:
                    return hit
            return None
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
            return self.class_ref(mod, expr.left, depth + 1) or self.class_ref(mod, expr.right, depth + 1)
        if isinstance(expr, ast.Name):
            if expr.id in mod.classes:
                return mod, expr.id
            tmod, tqual = self.import_target(mod, expr.id)
            return (tmod, tqual) if tmod and tqual in tmod.classes else None
        if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
            tmod, tqual = self.import_target(mod, expr.value.id, expr.attr)
            return (tmod, tqual) if tmod and tqual in tmod.classes else None
        return None

    def constructed(self, mod: _PyModule, value: ast.expr | None) -> tuple[_PyModule, str] | None:
        """`ClassName(...)` -> that class."""
        return self.class_ref(mod, value.func) if isinstance(value, ast.Call) else None

    def attr_types(self, mod: _PyModule, cls: str) -> dict[str, tuple[_PyModule, str]]:
        """Instance attribute types of a class: `self.x = C(...)`, `self.x: C`, class-level `x: C` (dataclasses)."""
        key = (mod.rel, cls)
        if key in self._attr_types:
            return self._attr_types[key]
        self._attr_types[key] = out = {}
        node = mod.classes.get(cls)
        if node is None:
            return out
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                hit = self.class_ref(mod, stmt.annotation)
                if hit:
                    out[stmt.target.id] = hit
        for n in ast.walk(node):
            target = value = annotation = None
            if isinstance(n, ast.Assign) and len(n.targets) == 1:
                target, value = n.targets[0], n.value
            elif isinstance(n, ast.AnnAssign):
                target, value, annotation = n.target, n.value, n.annotation
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
                hit = self.class_ref(mod, annotation) or self.constructed(mod, value)
                if hit:
                    out.setdefault(target.attr, hit)
        return out

    def local_types(self, mod: _PyModule, node: ast.AST, own: list[ast.AST]) -> dict[str, tuple[_PyModule, str]]:
        """Variables of known repository classes in one function: annotated parameters, `x = C(...)`, `x: C`."""
        out: dict[str, tuple[_PyModule, str]] = {}
        args = getattr(node, "args", None)
        if isinstance(args, ast.arguments):
            for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                hit = self.class_ref(mod, a.annotation)
                if hit:
                    out[a.arg] = hit
        for n in own:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                hit = self.constructed(mod, n.value)
                if hit:
                    out[n.targets[0].id] = hit
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                hit = self.class_ref(mod, n.annotation) or self.constructed(mod, n.value)
                if hit:
                    out[n.target.id] = hit
            elif isinstance(n, ast.withitem) and isinstance(n.optional_vars, ast.Name):
                hit = self.constructed(mod, n.context_expr)
                if hit:
                    out[n.optional_vars.id] = hit
        return out

    def receiver_class(self, mod: _PyModule, info: FunctionInfo, value: ast.expr, types: dict) -> tuple[_PyModule, str] | None:
        cls = info.class_name or (info.qualname.rsplit(".", 1)[0] if info.kind == "method" else None)
        if isinstance(value, ast.Name) and value.id in types:
            return types[value.id]
        if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) and value.value.id == "self" and cls:
            return self.attr_types(mod, cls).get(value.attr)
        return self.constructed(mod, value)  # C(...).method()

    def resolve_attr(self, mod: _PyModule, info: FunctionInfo, node: ast.Attribute, types: dict | None = None) -> list[tuple[str, str]]:
        value, attr = node.value, node.attr
        cls = info.class_name or (info.qualname.rsplit(".", 1)[0] if info.kind == "method" else None)
        known = self.receiver_class(mod, info, value, types or {})
        if known is not None:
            hit = self.method_in_class(known[0], known[1], attr)
            return [(hit, CERTAIN)] if hit else []  # a typed receiver without that method: external/base class
        if isinstance(value, ast.Name) and value.id in ("self", "cls") and cls:
            hit = self.method_in_class(mod, cls, attr)
            if hit:
                return [(hit, CERTAIN)]
        elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "super" and cls in mod.classes:
            for base in mod.classes[cls].bases:
                bmod, bqual = self.base_class(mod, base)
                if bmod and bqual:
                    hit = self.method_in_class(bmod, bqual, attr)
                    if hit:
                        return [(hit, CERTAIN)]
        elif isinstance(value, ast.Name):
            if value.id in mod.classes:
                hit = self.method_in_class(mod, value.id, attr)
                if hit:
                    return [(hit, CERTAIN)]
            tmod, tqual = self.import_target(mod, value.id, attr)
            if tmod and tqual:
                hit = self.lookup(tmod, tqual)
                if hit:
                    return [(hit, CERTAIN)]
                owner = tqual.rsplit(".", 1)[0] if "." in tqual else None
                if owner and owner in tmod.classes:
                    hit = self.method_in_class(tmod, owner, attr)
                    if hit:
                        return [(hit, CERTAIN)]
            if value.id in mod.imports and mod.imports[value.id][1] is None and not self.module(mod.imports[value.id][0]):
                return []  # attribute of an external module (os.path.join, json.dumps, ...)
        # unknown receiver: match methods by name when that is reasonably specific
        if attr in _GENERIC or attr.startswith("__"):
            return []
        candidates = self.by_method.get(attr, [])
        if 1 <= len(candidates) <= 3:
            return [(c, POSSIBLE) for c in candidates]
        return []

    def file_imports(self, mod: _PyModule) -> set[str]:
        out = set()
        for name in mod.imported_modules:
            target = self.module(name) if name else None
            if target is not None and target.rel != mod.rel:
                out.add(target.rel)
        return out

    def analyse(self, mod: _PyModule) -> None:
        self.graph.imports[mod.rel] |= self.file_imports(mod)
        for _qual, (node, info) in mod.defs.items():
            scope = info.qualname if info.kind != "module" else ""
            called: set[int] = set()
            nodes = list(_own_nodes(node))
            types = self.local_types(mod, node, nodes) if info.kind != "class" else {}
            for n in nodes:
                if isinstance(n, ast.Call):
                    called.add(id(n.func))
                    targets = (
                        self.resolve_name(mod, scope, n.func.id) if isinstance(n.func, ast.Name)
                        else self.resolve_attr(mod, info, n.func, types) if isinstance(n.func, ast.Attribute)
                        else []
                    )
                    for target, confidence in targets:
                        self.graph.add_edge(info.id, target, confidence, "call")
                    if isinstance(n.func, ast.Attribute) and n.func.attr.lower() in _HTTP_VERBS and n.args:
                        path = _request_path(n.args[0])  # client.get("/x"): a request to a route
                        if path:
                            self.http_calls.append((info.id, n.func.attr.upper(), path))
            for n in nodes:  # functions used as values (callbacks, dispatch tables, decorators) and property reads
                if id(n) in called:
                    continue
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    for target, confidence in self.resolve_name(mod, scope, n.id):
                        self.graph.add_edge(info.id, target, confidence, "reference")
                elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
                    self._attribute_load(mod, info, n, types)

    def _attribute_load(self, mod: _PyModule, info: FunctionInfo, n: ast.Attribute, types: dict) -> None:
        """`obj.prop` runs a @property; `self.method` (not called) is a reference, e.g. a callback."""
        known = self.receiver_class(mod, info, n.value, types)
        if known is not None or (isinstance(n.value, ast.Name) and n.value.id in ("self", "cls")):
            for target, confidence in self.resolve_attr(mod, info, n, types):
                if confidence == CERTAIN:
                    prop = self.graph.functions[target].is_property
                    self.graph.add_edge(info.id, target, confidence, "call" if prop else "reference")
            return
        candidates = self.by_property.get(n.attr, [])  # unknown receiver: properties matched by name
        if 1 <= len(candidates) <= 2 and n.attr not in _GENERIC:
            for c in candidates:
                self.graph.add_edge(info.id, c, POSSIBLE, "call")

    def link_http(self) -> None:
        """Requests made in code (typically tests through a test client) -> the route handlers they reach."""
        routes = []
        for f in self.graph.functions.values():
            if f.api:
                methods, _, template = f.api.partition(" ")
                routes.append((set(methods.split("|")), route_regex(template), f.id))
        for caller, method, path in self.http_calls:
            for methods, rx, target in routes:
                if (method in methods or "ALL" in methods) and rx.match(path):
                    self.graph.add_edge(caller, target, POSSIBLE, "http")  # reached through the web framework


# ===================================================================== JavaScript / TypeScript (heuristic)
_JS_DEF = re.compile(
    r"(?:^|[\s;(])(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(?P<f>[A-Za-z_$][\w$]*)\s*\("
    r"|(?:^|[\s;])(?:export\s+)?(?:const|let|var)\s+(?P<v>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)"
    r"|(?:^|[\s;])(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(?P<c>[A-Za-z_$][\w$]*)"
    r"|^[ \t]+(?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*(?P<m>[A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::\s*[^{;]+)?\{",
    re.M,
)
_JS_CALL = re.compile(r"(?<![\w$.])(?P<n>[A-Za-z_$][\w$]*)\s*\(|(?P<obj>this|[A-Za-z_$][\w$]*)\s*\.\s*(?P<a>[A-Za-z_$][\w$]*)\s*\(")
_JS_IMPORT = re.compile(r"import\s+(?:[\w$]+\s*,\s*)?\{(?P<names>[^}]*)\}\s*from\s*['\"](?P<src>[^'\"]+)['\"]|import\s+(?P<default>[\w$]+)\s+from\s*['\"](?P<src2>[^'\"]+)['\"]")


def _strip_js(text: str) -> str:
    """Blank out comments and string contents (keeping offsets) so braces and names inside them are ignored."""
    out = list(text)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] in "/*":
            end = text.find("\n", i) if text[i + 1] == "/" else text.find("*/", i + 2) + 2
            end = n if end <= 0 else end
            for k in range(i, end):
                if out[k] != "\n":
                    out[k] = " "
            i = end
        elif c in "'\"`":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            for k in range(i + 1, min(j, n)):
                if out[k] != "\n":
                    out[k] = " "
            i = j + 1
        else:
            i += 1
    return "".join(out)


def _js_body_end(clean: str, start: int) -> int:
    """Offset just past the body that starts at/after `start` (brace-matched), or the end of the statement."""
    brace = clean.find("{", start)
    semi = clean.find(";", start)
    newline = clean.find("\n", start)
    if brace == -1 or (semi != -1 and semi < brace and "=>" in clean[start:semi]):
        stop = [p for p in (semi, newline) if p != -1]
        return min(stop) if stop else len(clean)
    depth = 0
    for i in range(brace, len(clean)):
        if clean[i] == "{":
            depth += 1
        elif clean[i] == "}":
            depth -= 1
            if depth == 0:
                return i + 1
    return len(clean)


def _js_defs(rel: str, text: str) -> tuple[list[tuple[FunctionInfo, int, int]], str]:
    clean = _strip_js(text)
    line_at = lambda pos: clean.count("\n", 0, pos) + 1  # noqa: E731
    test_file = _is_test_path(rel)
    found: list[tuple[FunctionInfo, int, int]] = []
    classes: list[tuple[str, int, int]] = []
    for m in _JS_DEF.finditer(clean):
        name = m.group("f") or m.group("v") or m.group("c") or m.group("m")
        if not name or name in _JS_KEYWORDS:
            continue
        start = m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))
        end = _js_body_end(clean, m.end() - 1 if m.group("m") else m.end())
        if m.group("c"):
            classes.append((name, start, end))
            kind, cls = "class", None
        else:
            owner = [c for c in classes if c[1] < start < c[2]]
            if m.group("m") and not owner:
                continue  # `name(...) {` outside a class is a call followed by a block, not a method
            cls = owner[-1][0] if owner else None
            kind = "method" if cls else "function"
        qual = f"{cls}.{name}" if cls else name
        info = FunctionInfo(f"{rel}::{qual}", name, qual, rel, line_at(start), line_at(max(start, end - 1)), kind,
                            "typescript" if rel.endswith((".ts", ".tsx")) else "javascript", cls, test_file)
        found.append((info, start, end))
    return found, clean


def _resolve_js_import(rel: str, src: str, files: set[str]) -> str | None:
    if not src.startswith("."):
        return None
    base = PurePosixPath(rel).parent
    raw = (base / src).as_posix()
    parts: list[str] = []
    for p in raw.split("/"):
        if p == "..":
            parts = parts[:-1]
        elif p not in ("", "."):
            parts.append(p)
    path = "/".join(parts)
    for cand in (path, *(path + e for e in JS_EXT), *(f"{path}/index{e}" for e in JS_EXT)):
        if cand in files:
            return cand
    return None


def _analyse_js(graph: CallGraph, js: dict[str, tuple[list[tuple[FunctionInfo, int, int]], str, str]]) -> None:
    by_name: dict[str, list[str]] = defaultdict(list)
    for defs, _clean, _text in js.values():
        for info, _s, _e in defs:
            by_name[info.name].append(info.id)
    files = set(js)
    for rel, (defs, clean, text) in js.items():
        imports: dict[str, tuple[str, str]] = {}
        for m in _JS_IMPORT.finditer(text):
            src = m.group("src") or m.group("src2")
            target = _resolve_js_import(rel, src, files)
            if not target:
                continue
            if m.group("default"):
                imports[m.group("default")] = (target, "default")
            for item in (m.group("names") or "").split(","):
                bits = [b.strip() for b in item.split(" as ")]
                if bits and bits[0]:
                    imports[bits[-1]] = (target, bits[0])
        local = {info.qualname: info.id for info, _s, _e in defs}
        spans = sorted(((s, e, info) for info, s, e in defs if info.kind != "class"), key=lambda x: x[1] - x[0])
        for m in _JS_CALL.finditer(clean):
            pos = m.start()
            owner = next((info for s, e, info in spans if s <= pos < e and not (m.start() <= s)), None)
            if owner is None:
                continue
            name = m.group("n") or m.group("a")
            if not name or name in _JS_KEYWORDS:
                continue
            if m.group("a") and m.group("obj") == "this" and owner.class_name:
                target = local.get(f"{owner.class_name}.{name}")
                if target:
                    graph.add_edge(owner.id, target, CERTAIN, "call")
                continue
            if m.group("n"):
                if name in local:
                    graph.add_edge(owner.id, local[name], CERTAIN, "call")
                    continue
                if name in imports:
                    tfile, tname = imports[name]
                    target = next((i.id for i, _s, _e in js[tfile][0] if i.qualname == tname or (tname == "default" and i.kind != "method")), None)
                    if target:
                        graph.add_edge(owner.id, target, CERTAIN, "call")
                        continue
            if name in _GENERIC:
                continue
            candidates = by_name.get(name, [])
            if 1 <= len(candidates) <= 2:
                for c in candidates:
                    graph.add_edge(owner.id, c, POSSIBLE, "call")


# ===================================================================== build + query
def _source_files(root: Path) -> list[tuple[str, Path]]:
    out = []
    for path in root.rglob("*"):
        suffix = path.suffix.lower()
        if not path.is_file() or suffix not in PY_EXT | JS_EXT | NB_EXT:
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS or part.startswith(".") for part in PurePosixPath(rel).parts[:-1]):
            continue
        if rel.endswith((".min.js", ".d.ts")):
            continue
        try:
            if path.stat().st_size > (MAX_NOTEBOOK_BYTES if suffix in NB_EXT else MAX_FILE_BYTES):
                continue
        except OSError:
            continue
        out.append((rel, path))
    return sorted(out)


def build_call_graph(root: Path, sources: dict[str, str] | None = None) -> CallGraph:
    """Build the graph from a checkout (or from `sources` = {relative path: text}, used by tests and diffs)."""
    graph = CallGraph()
    texts: dict[str, str] = {}
    if sources is not None:
        texts = dict(sources)
    else:
        for rel, path in _source_files(Path(root)):
            try:
                texts[rel] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                graph.skipped_files.append(rel)
    py_modules: dict[str, _PyModule] = {}
    js: dict[str, tuple[list[tuple[FunctionInfo, int, int]], str, str]] = {}  # pattern fallback
    ts_files: dict[str, js_ts.JsFile] = {}
    for rel, text in texts.items():
        suffix = PurePosixPath(rel).suffix.lower()
        if suffix in PY_EXT | NB_EXT:
            cell_of: list[int] = []
            if suffix in NB_EXT:
                text, cell_of = notebook_source(text)
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError):
                graph.skipped_files.append(rel)
                continue
            mod = _py_defs(rel, tree)
            py_modules[mod.name] = mod
            for _qual, (_node, info) in mod.defs.items():
                if cell_of and info.kind != "module":
                    info.cell = cell_of[min(info.start_line, len(cell_of)) - 1]
                    info.language = "notebook"
                graph.functions[info.id] = info
        elif suffix in JS_EXT and js_ts.AVAILABLE:
            try:
                jf = js_ts.parse_js(rel, text, _js_info_factory(rel))
            except Exception:  # a grammar problem in one file must not break the whole analysis
                graph.skipped_files.append(rel)
                continue
            ts_files[rel] = jf
            for info in jf.defs:
                graph.functions[info.id] = info
        elif suffix in JS_EXT:
            defs, clean = _js_defs(rel, text)
            js[rel] = (defs, clean, text)
            for info, _s, _e in defs:
                graph.functions[info.id] = info
    resolver = _PyResolver(py_modules, graph)
    for mod in py_modules.values():
        resolver.analyse(mod)
    if ts_files:
        js_ts.link_js(graph, ts_files, tuple(sorted(JS_EXT)), _GENERIC, CERTAIN, POSSIBLE)
        graph.parser["javascript/typescript"] = "tree-sitter"
    if js:
        _analyse_js(graph, js)
        graph.parser["javascript/typescript"] = "patterns"
    resolver.link_http()  # after JS too: Express routes can be reached from Python test clients and vice versa
    if py_modules:
        graph.parser["python"] = "ast"
    return graph


def _js_info_factory(rel: str):
    language = "typescript" if rel.endswith((".ts", ".tsx")) else "javascript"
    test_file = _is_test_path(rel)

    def make(name: str, qual: str, start: int, end: int, kind: str, cls: str | None, api: str | None) -> FunctionInfo:
        is_test = test_file and kind != "module"
        return FunctionInfo(f"{rel}::{qual}", name, qual, rel, start, end, kind, language, cls, is_test, api=api)

    return make


def file_functions(rel: str, text: str) -> list[FunctionInfo]:
    """Definitions in one file version (for mapping diff lines to functions)."""
    return [f for f in build_call_graph(Path("."), {rel: text}).functions.values()]


def innermost(functions: list[FunctionInfo], line: int) -> FunctionInfo | None:
    hits = [f for f in functions if f.start_line <= line <= f.end_line and f.kind != "module"]
    return min(hits, key=lambda f: f.end_line - f.start_line) if hits else None


def search(graph: CallGraph, query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    q = query.strip().lower()
    callers = graph.callers_of()
    rows = []
    for f in graph.functions.values():
        if f.kind == "module":
            continue
        hay = f"{f.qualname} {f.file}".lower()
        if q and q not in hay:
            continue
        n = len(callers.get(f.id, {}))
        exact = bool(q) and (f.name.lower() == q or f.qualname.lower() == q)
        prefix = bool(q) and (f.name.lower().startswith(q) or f.qualname.lower().startswith(q))
        rows.append(((not exact, not prefix, f.is_test, -n, f.file, f.start_line), f, n))
    rows.sort(key=lambda r: r[0])  # exact name, then prefix, then most-used first
    return [{**f.public(), "callers": n} for _key, f, n in rows[:limit]]


def find_functions(graph: CallGraph, ref: str) -> list[FunctionInfo]:
    """Accept an exact id ("file::qualname"), "file:qualname", a qualname ("Class.method") or a bare name."""
    ref = ref.strip()
    if ref in graph.functions:
        return [graph.functions[ref]]
    if ":" in ref and not ref.startswith(":"):
        file, _, qual = ref.replace("::", ":").partition(":")
        hit = [f for f in graph.functions.values() if f.file == file and f.qualname == qual]
        if hit:
            return hit
    exact = [f for f in graph.functions.values() if f.qualname == ref and f.kind != "module"]
    return exact or [f for f in graph.functions.values() if f.name == ref and f.kind != "module"]


def impact(graph: CallGraph, targets: list[str], max_depth: int = 4, limit: int = 300) -> dict[str, Any]:
    """Breadth-first walk over callers: depth 1 = direct callers, depth 2 = their callers, ...

    A class counts as "used" by its own methods: a change to the class body (a class attribute, a base class,
    a decorator) can change how every method behaves, so the walk continues through them to their callers.
    """
    callers = graph.callers_of()
    for f in graph.functions.values():
        if f.class_name and f.kind == "method":
            owner = f"{f.file}::{f.class_name}"
            if owner in graph.functions:
                callers[owner].setdefault(f.id, Edge(f.id, CERTAIN, "member"))
    seen: dict[str, dict[str, Any]] = {}
    queue: deque[tuple[str, int, str | None, str]] = deque((t, 0, None, CERTAIN) for t in targets)
    origin = set(targets)
    truncated = False
    while queue:
        fid, depth, _via, conf = queue.popleft()
        if depth >= max_depth:
            if any(c not in seen and c not in origin for c in callers.get(fid, {})):
                truncated = True
            continue
        for caller, edge in sorted(callers.get(fid, {}).items()):
            if caller in origin or caller in seen:
                continue
            if len(seen) >= limit:
                truncated = True
                break
            confidence = CERTAIN if conf == CERTAIN and edge.confidence == CERTAIN else POSSIBLE
            seen[caller] = {
                **graph.functions[caller].public(), "depth": depth + 1, "via": fid,
                "via_name": graph.functions[fid].qualname, "confidence": confidence, "relation": edge.kind,
            }
            queue.append((caller, depth + 1, fid, confidence))
    affected = sorted(seen.values(), key=lambda r: (r["depth"], r["confidence"] != CERTAIN, r["file"], r["start_line"]))
    deps: dict[str, dict[str, Any]] = {}
    for t in targets:
        for callee, edge in graph.calls.get(t, {}).items():
            if callee not in origin:
                row = deps.setdefault(callee, {**graph.functions[callee].public(), "confidence": edge.confidence,
                                               "relation": edge.kind, "used_by": []})
                row["used_by"].append(t)
    files: dict[str, int] = defaultdict(int)
    for row in affected:
        files[row["file"]] += 1
    tests = [r for r in affected if r["is_test"]]
    code = [r for r in affected if not r["is_test"]]
    return {
        "targets": [graph.functions[t].public() for t in targets],
        "affected": affected,
        "dependencies": sorted(deps.values(), key=lambda r: (r["file"], r["start_line"])),
        "files": [{"file": f, "functions": n} for f, n in sorted(files.items(), key=lambda kv: (-kv[1], kv[0]))],
        "summary": {
            "direct": sum(1 for r in affected if r["depth"] == 1),
            "total": len(affected),
            "code": len(code),
            "tests": len(tests),
            "files": len(files),
            "possible": sum(1 for r in affected if r["confidence"] == POSSIBLE),
            "max_depth": max_depth,
            "truncated": truncated,
        },
    }


# ===================================================================== diffs
_DIFF_FILE = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_unified_diff(diff: str) -> dict[str, dict[str, Any]]:
    """{path: {"old_path", "old", "new", "inserted_after", "inserted_text"}} from a unified diff.

    Only real changes count, not the unchanged context lines around them:
    `old` = (line, line) for each removed line (old numbering), `new` = (line, line) for each added line
    (new numbering), `inserted_after` = old line after which a run of lines was only added (nothing removed
    there), with `inserted_text` the first non-blank added line of that run (same order).
    """
    files: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    old_path: str | None = None
    o_line = n_line = 0
    in_hunk = False
    prev = " "  # previous hunk line's marker
    waiting: bool = False  # an insertion run whose first non-blank text we still need

    def entry(path: str, old: str | None) -> dict[str, Any]:
        return files.setdefault(path, {"old_path": old or path, "old": [], "new": [], "inserted_after": [], "inserted_text": []})

    for line in diff.splitlines():
        m = _DIFF_FILE.match(line)
        if m:
            old_path, in_hunk = m.group(1), False
            current = entry(m.group(2), old_path)
            continue
        if not in_hunk and line.startswith("--- "):
            old = line[4:].strip().split("\t")[0]
            old_path = None if old == "/dev/null" else old.removeprefix("a/")
            continue
        if not in_hunk and line.startswith("+++ "):
            new = line[4:].strip().split("\t")[0]
            path = None if new == "/dev/null" else new.removeprefix("b/")
            if path or old_path:
                current = entry(path or old_path or "", old_path)
            continue
        h = _HUNK.match(line)
        if h and current is not None:
            o_line, n_line = int(h.group(1)), int(h.group(3))
            if h.group(2) == "0":  # pure insertion hunk: "-N,0" means "after line N"
                o_line += 1
            in_hunk, prev, waiting = True, " ", False
            continue
        if not in_hunk or current is None:
            continue
        marker = line[:1]
        if marker == "-":
            current["old"].append((o_line, o_line))
            o_line += 1
        elif marker == "+":
            current["new"].append((n_line, n_line))
            if prev not in "-+":  # a run of added lines after unchanged code: an insertion
                current["inserted_after"].append(o_line - 1)
                current["inserted_text"].append("")
                waiting = True
            if waiting and line[1:].strip():
                current["inserted_text"][-1] = line[1:]
                waiting = False
            n_line += 1
        elif marker == "\\":  # "\ No newline at end of file"
            continue
        else:
            o_line += 1
            n_line += 1
            waiting = False
        prev = marker if marker in "-+" else " "
    return files


_NEW_DEF = re.compile(r"^\s*(?:@|(?:async\s+)?def\s|class\s|(?:export\s+)?(?:async\s+)?function\b)")


def insertion_owner(functions: list[FunctionInfo], after_line: int, first_text: str) -> FunctionInfo | None:
    """The function that lines inserted after `after_line` (old numbering) belong to, if any.

    Inside a function when both neighbours are in it; also right after its last line when the new text is
    indented and is not itself a new definition (code appended to the end of a body).
    """
    defs = [f for f in functions if f.kind != "module"]
    before, after = innermost(defs, after_line), innermost(defs, after_line + 1)
    if before is not None and after is not None and before.id == after.id:
        return before
    if before is not None and first_text[:1] in (" ", "\t") and not _NEW_DEF.match(first_text) and before.kind != "class":
        return before
    return None


def changed_in_version(functions: list[FunctionInfo], ranges: list[tuple[int, int]]) -> list[FunctionInfo]:
    """Definitions whose own lines intersect the changed ranges.

    A changed line belongs to the innermost definition around it, so editing one method reports that method,
    not its whole class (a class is reported only for lines outside its methods, e.g. a class attribute).
    """
    defs = [f for f in functions if f.kind != "module"]
    hit: dict[str, FunctionInfo] = {}
    for start, end in ranges:
        for line in range(start, end + 1):
            owner = innermost(defs, line)
            if owner is not None:
                hit[owner.id] = owner
    return sorted(hit.values(), key=lambda f: (f.file, f.start_line))


# ===================================================================== cache
_cache: dict[tuple[str, str], CallGraph] = {}
_lock = threading.Lock()


def cached_graph(root: Path, head: str | None) -> CallGraph:
    if not head:
        return build_call_graph(root)
    key = (str(root), head)
    with _lock:
        if key in _cache:
            return _cache[key]
    graph = build_call_graph(root)
    with _lock:
        for k in [k for k in _cache if k[0] == str(root)]:
            del _cache[k]
        _cache[key] = graph
    return graph
