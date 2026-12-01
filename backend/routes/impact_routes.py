"""/api/impact — which functions are affected when a function (or a commit, or a diff) changes."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analyzer.callgraph import (
    JS_EXT,
    NB_EXT,
    PY_EXT,
    CallGraph,
    cached_graph,
    changed_in_version,
    file_functions,
    find_functions,
    impact,
    insertion_owner,
    notebook_changes,
    parse_unified_diff,
    search,
)
from backend.auth import current_user
from backend.config import Settings, get_settings
from backend.repositories import RepoTarget, get_target
from ingestion.indexer import GitRepo

router = APIRouter(prefix="/api/impact", tags=["impact"])

REPOSITORY = Query(None, max_length=200, description="owner/name; default: the primary repository")
DEPTH = Query(3, ge=1, le=6, description="how many levels of callers to follow")
_SHA = re.compile(r"^[0-9a-fA-F]{4,40}$")
NOTES = [
    "Python is analysed from its syntax tree; JavaScript/TypeScript by pattern matching.",
    "\"possible\" means the link was matched by name only (the receiver's type is unknown).",
    "Calls made dynamically (getattr, string dispatch, reflection) cannot be seen.",
]


class DiffRequest(BaseModel):
    diff: str = Field(min_length=1, max_length=500_000, description="unified diff, e.g. the output of `git diff`")
    repository: str | None = Field(None, max_length=200)
    depth: int = Field(3, ge=1, le=6)


def _checkout(target: RepoTarget, settings: Settings) -> tuple[Path, GitRepo, str | None]:
    path = Path(settings.repo_clone_dir) / f"{target.owner}__{target.repo}"
    if not path.exists():
        raise HTTPException(409, f"{target.full_name} has no local copy yet. Index it first (Knowledge base tab).")
    repo = GitRepo(path)
    head = repo.git("rev-parse", "HEAD", check=False).strip() or None
    return path, repo, head


def _url(target: RepoTarget, head: str | None, row: dict[str, Any]) -> str:
    ref = head or target.branch
    url = f"https://github.com/{target.full_name}/blob/{ref}/{row['file']}"
    if row.get("cell"):  # notebook line numbers are positions in the joined code cells, not in the file
        return url
    return f"{url}#L{row['start_line']}-L{row['end_line']}"


def _decorate(report: dict[str, Any], target: RepoTarget, head: str | None) -> dict[str, Any]:
    for key in ("targets", "affected", "dependencies"):
        for row in report.get(key, []):
            row["url"] = _url(target, head, row)
    return report


def _context(repository: str | None, settings: Settings) -> tuple[RepoTarget, GitRepo, str | None, CallGraph]:
    target = get_target(repository, settings)
    path, repo, head = _checkout(target, settings)
    return target, repo, head, cached_graph(path, head)


@router.get("/functions")
def functions(
    q: str = Query("", max_length=200),
    limit: int = Query(50, ge=1, le=500),
    repository: str | None = REPOSITORY,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Functions, methods and classes in the indexed version, best matches first (for the search box)."""
    target, _repo, head, graph = _context(repository, settings)
    rows = search(graph, q, limit)
    for row in rows:
        row["url"] = _url(target, head, row)
    total = sum(1 for f in graph.functions.values() if f.kind != "module")
    return {"repository": target.full_name, "head": head, "total": total, "functions": rows}


@router.get("")
def function_impact(
    function: str = Query(..., min_length=1, max_length=400, description="id (file::qualname), file:qualname, qualname or name"),
    depth: int = DEPTH,
    repository: str | None = REPOSITORY,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Everything that calls or uses `function`, directly or through other functions."""
    target, _repo, head, graph = _context(repository, settings)
    matches = find_functions(graph, function)
    if not matches:
        raise HTTPException(404, f"No function named {function!r} in {target.full_name}")
    if len(matches) > 1:
        return {
            "repository": target.full_name, "head": head, "ambiguous": True,
            "candidates": [{**m.public(), "url": _url(target, head, m.public())} for m in matches[:30]],
        }
    report = impact(graph, [matches[0].id], max_depth=depth)
    return {"repository": target.full_name, "head": head, "ambiguous": False, **_decorate(report, target, head), "notes": NOTES}


def _code_file(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in PY_EXT | JS_EXT | NB_EXT


def _is_notebook(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in NB_EXT


def _changed_report(target: RepoTarget, head: str | None, graph: CallGraph, changed: list[dict[str, Any]], depth: int) -> dict[str, Any]:
    in_head = [c["id"] for c in changed if c["in_head"]]
    report = impact(graph, in_head, max_depth=depth) if in_head else impact(graph, [], max_depth=depth)
    for c in changed:
        c["url"] = _url(target, head, c) if c["in_head"] else None
    return {"repository": target.full_name, "head": head, "changed": changed, **_decorate(report, target, head), "notes": NOTES}


@router.get("/commit")
def commit_impact(
    sha: str = Query(..., min_length=4, max_length=40),
    depth: int = DEPTH,
    repository: str | None = REPOSITORY,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Functions a commit changed, and everything those changes can affect in the current version."""
    if not _SHA.match(sha):
        raise HTTPException(400, "sha must be 4-40 hex characters")
    target, repo, head, graph = _context(repository, settings)
    full = repo.git("rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}", check=False).strip()
    if not full:
        raise HTTPException(404, f"Commit {sha} is not in the local copy of {target.full_name}")
    has_parent = bool(repo.git("rev-parse", "--verify", "--quiet", f"{full}^", check=False).strip())
    diff = repo.git("show", "--format=", "--no-color", "-U0", "-M", full)
    changed: dict[str, dict[str, Any]] = {}
    for path, info in parse_unified_diff(diff).items():
        if not _code_file(path):
            continue
        new_text = repo.git("show", f"{full}:{path}", check=False)  # empty if the commit deleted the file
        old_text = repo.git("show", f"{full}^:{info['old_path']}", check=False) if has_parent else ""
        if _is_notebook(path):
            for f, status in notebook_changes(path, old_text, new_text):
                hid = f"{path}::{f.qualname}"
                changed[hid] = {**f.public(), "id": hid, "file": path, "status": status, "in_head": hid in graph.functions}
            continue
        new_defs = file_functions(path, new_text) if new_text else []
        old_defs = file_functions(info["old_path"], old_text) if old_text else []
        old_quals = {f.qualname for f in old_defs}
        for f in changed_in_version(new_defs, info["new"]):
            status = "modified" if f.qualname in old_quals else "added"
            changed[f.id] = {**f.public(), "status": status, "in_head": f.id in graph.functions}
        new_quals = {f.qualname for f in new_defs}
        for f in changed_in_version(old_defs, info["old"]):
            hid = f"{path}::{f.qualname}"
            if hid in changed:
                continue
            status = "modified" if f.qualname in new_quals else "deleted"
            changed[hid] = {**f.public(), "id": hid, "file": path, "status": status, "in_head": hid in graph.functions}
    rows = sorted(changed.values(), key=lambda c: (c["file"], c["start_line"]))
    return {"commit": full, **_changed_report(target, head, graph, rows, depth)}


@router.post("/diff")
def diff_impact(body: DiffRequest, settings: Settings = Depends(get_settings), _user: str | None = Depends(current_user)):
    """Impact of a change that is not committed yet: paste the output of `git diff` (made against the indexed version)."""
    target, _repo, head, graph = _context(body.repository, settings)
    files = parse_unified_diff(body.diff)
    if not files:
        raise HTTPException(400, "That does not look like a unified diff (expected lines starting with 'diff --git' or '@@').")
    changed: dict[str, dict[str, Any]] = {}
    unmatched: list[str] = []
    for path, info in files.items():
        if not _code_file(path):
            continue
        if _is_notebook(path):  # a notebook diff is JSON: its line numbers cannot be mapped to code
            unmatched.append(f"{path} (notebook: use Commit mode after committing)")
            continue
        defs = graph.functions_in(info["old_path"])
        hits = changed_in_version(defs, info["old"])
        for line, text in zip(info["inserted_after"], info["inserted_text"], strict=True):  # lines only added
            owner = insertion_owner(defs, line, text)
            if owner is not None:
                hits.append(owner)
        if not defs and (info["new"] or info["old"]):
            unmatched.append(path)
        for f in hits:
            changed[f.id] = {**f.public(), "status": "modified", "in_head": True}
    rows = sorted(changed.values(), key=lambda c: (c["file"], c["start_line"]))
    report = _changed_report(target, head, graph, rows, body.depth)
    report["unmatched_files"] = unmatched
    return report
