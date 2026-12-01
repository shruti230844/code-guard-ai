"""JavaScript / TypeScript analysis with Tree-sitter: definitions, calls, imports and Express-style routes.

Resolution of a call `name(...)`: a definition in the same file, then a named/default import from a relative
module, then a unique definition with that name elsewhere (marked "possible"). `this.m()` resolves to a method
of the enclosing class, `new C()` to C's constructor (or the class).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

try:  # optional: without it the pattern-based fallback in callgraph.py is used
    from tree_sitter_language_pack import get_parser
except ImportError:  # pragma: no cover
    get_parser = None  # type: ignore[assignment]

AVAILABLE = get_parser is not None
_ROUTE_VERBS = {"get", "post", "put", "patch", "delete", "all", "head", "options"}
_KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "typeof", "super", "require", "import"}


@dataclass
class JsCall:
    owner: str  # id of the calling definition
    name: str
    obj: str | None  # "this", an identifier, or None for a plain call
    kind: str  # call | new | reference


@dataclass
class JsFile:
    rel: str
    defs: list[Any] = field(default_factory=list)  # FunctionInfo
    calls: list[JsCall] = field(default_factory=list)
    imports: dict[str, tuple[str, str]] = field(default_factory=dict)  # local name -> (source, imported name)
    sources: set[str] = field(default_factory=set)  # every module specifier imported/required


_parsers: dict[str, Any] = {}


def _parser(rel: str):
    suffix = PurePosixPath(rel).suffix.lower()
    lang = "tsx" if suffix == ".tsx" else "typescript" if suffix == ".ts" else "javascript"
    if lang not in _parsers:
        _parsers[lang] = get_parser(lang)
    return _parsers[lang]


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _string_value(node, src: bytes) -> str | None:
    if node is not None and node.type in ("string", "template_string"):
        return _text(node, src).strip("'\"`")
    return None


def parse_js(rel: str, text: str, make_info) -> JsFile:
    """`make_info(name, qualname, start, end, kind, class_name, api)` builds a FunctionInfo for this file."""
    src = text.encode("utf-8")
    tree = _parser(rel).parse(src)
    out = JsFile(rel)
    module = make_info("<module>", "<module>", 1, max(1, text.count("\n") + 1), "module", None, None)
    out.defs.append(module)

    def add_def(node, name: str, kind: str, cls: str | None, api: str | None = None):
        qual = f"{cls}.{name}" if cls else name
        info = make_info(name, qual, node.start_point[0] + 1, node.end_point[0] + 1, kind, cls, api)
        fn = node.child_by_field_name("value") if node.type == "variable_declarator" else node
        params = fn.child_by_field_name("parameters") or fn.child_by_field_name("parameter") if fn is not None else None
        if params is not None:
            info.signature = " ".join(_text(params, src).split())
            info.params = ", ".join(_param_key(p, src) for p in (params.named_children if params.type == "formal_parameters" else [params]))
        out.defs.append(info)
        return info

    def visit(node, owner, cls: str | None) -> None:
        t = node.type
        if t in ("function_declaration", "generator_function_declaration"):
            name = node.child_by_field_name("name")
            if name is not None:
                info = add_def(node, _text(name, src), "function", None)
                for child in node.children:
                    visit(child, info, None)
                return
        if t in ("class_declaration", "abstract_class_declaration", "class"):
            name = node.child_by_field_name("name")
            if name is not None:
                cname = _text(name, src)
                add_def(node, cname, "class", None)
                for child in node.children:
                    visit(child, owner, cname)
                return
        if t == "method_definition" and cls:
            name = node.child_by_field_name("name")
            if name is not None:
                info = add_def(node, _text(name, src), "method", cls)
                for child in node.children:
                    visit(child, info, cls)
                return
        if t == "variable_declarator":
            name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
            if name is not None and value is not None and name.type == "identifier":
                if value.type in ("arrow_function", "function_expression", "function"):
                    info = add_def(node, _text(name, src), "function", None)
                    visit(value, info, None)
                    return
                if value.type == "call_expression" and _text(value.child_by_field_name("function") or value, src) == "require":
                    spec = _string_value(_first_arg(value), src)
                    if spec:
                        out.sources.add(spec)
                        out.imports[_text(name, src)] = (spec, "default")
            elif name is not None and name.type == "object_pattern" and value is not None and value.type == "call_expression":
                if _text(value.child_by_field_name("function") or value, src) == "require":
                    spec = _string_value(_first_arg(value), src)
                    if spec:
                        out.sources.add(spec)
                        for prop in name.named_children:
                            local = _text(prop, src).split(":")[-1].strip()
                            imported = _text(prop, src).split(":")[0].strip()
                            out.imports[local] = (spec, imported)
        if t == "import_statement":
            spec = _string_value(node.child_by_field_name("source"), src)
            if spec:
                out.sources.add(spec)
                for clause in (c for c in node.named_children if c.type == "import_clause"):
                    for part in clause.named_children:
                        if part.type == "identifier":
                            out.imports[_text(part, src)] = (spec, "default")
                        elif part.type == "named_imports":
                            for item in part.named_children:
                                if item.type == "import_specifier":
                                    n, a = item.child_by_field_name("name"), item.child_by_field_name("alias")
                                    if n is not None:
                                        out.imports[_text(a or n, src)] = (spec, _text(n, src))
                        elif part.type == "namespace_import":
                            ident = next((c for c in part.named_children if c.type == "identifier"), None)
                            if ident is not None:
                                out.imports[_text(ident, src)] = (spec, "*")
            return
        if t in ("call_expression", "new_expression"):
            fn = node.child_by_field_name("function") or node.child_by_field_name("constructor")
            if fn is not None:
                _record_call(fn, owner, "new" if t == "new_expression" else "call")
                route = _express_route(node, fn)
                if route:
                    _route_handlers(node, owner, route)
        for child in node.children:
            visit(child, owner, cls)

    def _record_call(fn, owner, kind: str) -> None:
        if fn.type == "identifier":
            name = _text(fn, src)
            if name not in _KEYWORDS:
                out.calls.append(JsCall(owner.id, name, None, kind))
        elif fn.type == "member_expression":
            obj, prop = fn.child_by_field_name("object"), fn.child_by_field_name("property")
            if prop is not None:
                o = _text(obj, src) if obj is not None and obj.type in ("this", "identifier") else None
                out.calls.append(JsCall(owner.id, _text(prop, src), o, kind))

    def _express_route(node, fn) -> str | None:
        if fn.type != "member_expression":
            return None
        prop = fn.child_by_field_name("property")
        verb = _text(prop, src).lower() if prop is not None else ""
        args = node.child_by_field_name("arguments")
        if verb not in _ROUTE_VERBS or args is None or len(args.named_children) < 2:
            return None
        path = _string_value(args.named_children[0], src)
        return f"{verb.upper()} {path}" if path and path.startswith("/") else None

    def _route_handlers(node, owner, route: str) -> None:
        args = node.child_by_field_name("arguments")
        for arg in args.named_children[1:]:
            if arg.type in ("arrow_function", "function_expression", "function"):
                info = add_def(arg, f"<{route}>", "function", None, api=route)
                visit(arg, info, None)
            elif arg.type == "identifier":
                out.calls.append(JsCall(owner.id, _text(arg, src), None, f"route:{route}"))

    for child in tree.root_node.children:
        visit(child, module, None)
    return out


def _param_key(p, src: bytes) -> str:
    """A parameter without its TypeScript type: name, `?` if optional, `=` if it has a default, `...` for rest."""
    if p.type in ("comment",):
        return ""
    pattern = p.child_by_field_name("pattern") or p
    if pattern.type == "assignment_pattern":
        left = pattern.child_by_field_name("left")
        return f"{_text(left, src) if left is not None else '?'}="
    if p.child_by_field_name("value") is not None:  # TS: `x: number = 1`
        return f"{_text(pattern, src)}="
    name = _text(pattern, src).split(":")[0].strip()
    return name + ("?" if p.type == "optional_parameter" else "")


def _first_arg(call):
    args = call.child_by_field_name("arguments")
    return args.named_children[0] if args is not None and args.named_children else None


def resolve_module(rel: str, spec: str, files: set[str], exts: tuple[str, ...]) -> str | None:
    if not spec.startswith("."):
        return None
    parts: list[str] = []
    for p in (PurePosixPath(rel).parent / spec).as_posix().split("/"):
        if p == "..":
            parts = parts[:-1]
        elif p not in ("", "."):
            parts.append(p)
    path = "/".join(parts)
    for cand in (path, *(path + e for e in exts), *(f"{path}/index{e}" for e in exts)):
        if cand in files:
            return cand
    return None


def link_js(graph, files: dict[str, JsFile], exts: tuple[str, ...], generic: set[str], certain: str, possible: str) -> None:
    by_name: dict[str, list[str]] = defaultdict(list)
    for jf in files.values():
        for d in jf.defs:
            if d.kind != "module":
                by_name[d.name].append(d.id)
    names = set(files)
    for rel, jf in files.items():
        local = {d.qualname: d for d in jf.defs if d.kind != "module"}
        for spec in jf.sources:
            target = resolve_module(rel, spec, names, exts)
            if target:
                graph.imports[rel].add(target)
        owners = {d.id: d for d in jf.defs}
        for call in jf.calls:
            owner = owners.get(call.owner)
            if owner is None:
                continue
            target = _resolve(call, owner, local, jf, files, names, exts)
            if target is not None:
                kind = "reference" if call.kind.startswith("route:") else "call"
                graph.add_edge(owner.id, target, certain, kind)
                if call.kind.startswith("route:") and graph.functions.get(target) is not None and not graph.functions[target].api:
                    graph.functions[target].api = call.kind.split(":", 1)[1]
                continue
            if call.name in generic or call.obj == "this":
                continue
            candidates = by_name.get(call.name, [])
            if 1 <= len(candidates) <= 2:
                for c in candidates:
                    graph.add_edge(owner.id, c, possible, "call")


def _resolve(call: JsCall, owner, local: dict, jf: JsFile, files: dict[str, JsFile], names: set[str], exts) -> str | None:
    def ctor(d) -> str:
        init = local.get(f"{d.name}.constructor")
        return init.id if init is not None else d.id

    if call.obj == "this":
        cls = owner.class_name
        hit = local.get(f"{cls}.{call.name}") if cls else None
        return hit.id if hit is not None else None
    if call.obj is None:
        hit = local.get(call.name)
        if hit is not None:
            return ctor(hit) if hit.kind == "class" and call.kind == "new" else hit.id
        if call.name in jf.imports:
            spec, imported = jf.imports[call.name]
            return _exported(jf.rel, spec, imported, files, names, exts, new=call.kind == "new")
        return None
    if call.obj in jf.imports:  # ns.fn() with `import * as ns` / `const ns = require(...)`
        spec, imported = jf.imports[call.obj]
        if imported in ("*", "default"):
            return _exported(jf.rel, spec, call.name, files, names, exts, new=call.kind == "new")
    if call.obj in local and local[call.obj].kind == "class":  # Class.staticMethod()
        hit = local.get(f"{call.obj}.{call.name}")
        return hit.id if hit is not None else None
    return None


def _exported(rel: str, spec: str, name: str, files: dict[str, JsFile], names: set[str], exts, new: bool = False) -> str | None:
    target = resolve_module(rel, spec, names, exts)
    if target is None:
        return None
    defs = [d for d in files[target].defs if d.kind in ("function", "class")]
    if name == "default":
        hit = defs[0] if len(defs) == 1 else None
    else:
        hit = next((d for d in defs if d.name == name and not d.class_name), None)
    if hit is None:
        return None
    if hit.kind == "class" and new:  # `new C()` runs C's constructor
        ctor = next((d for d in files[target].defs if d.qualname == f"{hit.name}.constructor"), None)
        return ctor.id if ctor is not None else hit.id
    return hit.id
