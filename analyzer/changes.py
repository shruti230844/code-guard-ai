"""Change detection: files and functions that differ between two revisions (or a revision and the working tree)."""

from __future__ import annotations

from typing import Any

from analyzer.callgraph import (
    FunctionInfo,
    changed_in_version,
    file_functions,
    insertion_owner,
    notebook_changes,
    parse_unified_diff,
)
from analyzer.repo import WORKING, RepoAccess, RepoError, is_code_path, language_of

_STATUS = {"A": "added", "M": "modified", "D": "deleted", "R": "renamed", "C": "copied", "T": "modified"}


def resolve_range(access: RepoAccess, base: str | None, head: str | None) -> tuple[str | None, str, dict[str, Any]]:
    """Turn user input into (old revision sha or None, new revision sha or WORKING, labels).

    head: a commit/branch/tag, or WORKING (uncommitted changes). Default: the current HEAD commit.
    base: default = the parent of head (WORKING: HEAD). When given, the merge base of base and head is used,
    so comparing a feature branch with main shows only the branch's own changes, like a pull request.
    """
    head = (head or "").strip() or "HEAD"
    if head.upper() == WORKING:
        head_sha = WORKING
        head_label = "uncommitted changes"
        head_commit = access.head()
    else:
        head_commit = access.resolve(head)
        head_sha = head_commit.hexsha
        head_label = head
    if base and base.strip():
        base_commit = access.resolve(base.strip())
        if head_commit is not None and head_sha != WORKING:
            base_commit = access.merge_base(base_commit, head_commit)
        base_sha: str | None = base_commit.hexsha
        base_label = base.strip()
    elif head_sha == WORKING:
        base_sha = head_commit.hexsha if head_commit else None
        base_label = "HEAD"
    else:
        base_sha = head_commit.parents[0].hexsha if head_commit.parents else None
        base_label = f"{head}^" if base_sha else "(first commit)"
    if base_sha is not None and base_sha == head_sha:
        if base and base.strip() and access.resolve(base.strip()).hexsha != head_sha:
            raise RepoError(f"{head_label} has no changes that are not already in {base_label} (it is fully merged). "
                            f"Swap them to see what {base_label} has that {head_label} does not.")
        raise RepoError(f"{base_label} and {head_label} are the same commit: nothing to compare")
    return base_sha, head_sha, {"base": base_label, "head": head_label}


def _numstat(access: RepoAccess, base: str | None, head: str) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for line in access.diff(base, head, "--numstat", "-M", "--no-color").splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            added, removed, path = parts
            if " => " in path:  # rename: "dir/{a => b}.py" or "a.py => b.py"
                path = _rename_target(path)
            out[path] = (int(added) if added.isdigit() else 0, int(removed) if removed.isdigit() else 0)
    return out


def _rename_target(path: str) -> str:
    if "{" in path and "}" in path:
        pre, rest = path.split("{", 1)
        inner, post = rest.split("}", 1)
        return (pre + inner.split(" => ")[1] + post).replace("//", "/")
    return path.split(" => ")[1]


def _function_changes(path: str, old_path: str, old_text: str, new_text: str, info: dict[str, Any]) -> list[tuple[FunctionInfo, str]]:
    if path.endswith(".ipynb"):
        return notebook_changes(path, old_text, new_text)
    old_defs = [f for f in file_functions(old_path, old_text) if f.kind != "module"] if old_text else []
    new_defs = [f for f in file_functions(path, new_text) if f.kind != "module"] if new_text else []
    old_quals = {f.qualname for f in old_defs}
    new_quals = {f.qualname for f in new_defs}
    found: dict[str, tuple[FunctionInfo, str]] = {}
    for f in changed_in_version(new_defs, info["new"]):
        found[f.qualname] = (f, "modified" if f.qualname in old_quals else "added")
    for f in changed_in_version(old_defs, info["old"]):
        if f.qualname not in found:
            found[f.qualname] = (f, "modified" if f.qualname in new_quals else "deleted")
    for line, text in zip(info["inserted_after"], info["inserted_text"], strict=True):
        owner = insertion_owner(old_defs, line, text)
        if owner is not None and owner.qualname not in found:
            found[owner.qualname] = (owner, "modified" if owner.qualname in new_quals else "deleted")
    return sorted(found.values(), key=lambda x: (x[1] == "deleted", x[0].start_line))


def detect_changes(access: RepoAccess, base: str | None, head: str | None) -> dict[str, Any]:
    base_sha, head_sha, labels = resolve_range(access, base, head)
    names = access.diff(base_sha, head_sha, "--name-status", "-M", "--no-color").splitlines()
    numstat = _numstat(access, base_sha, head_sha)
    patch = parse_unified_diff(access.diff(base_sha, head_sha, "-U0", "-M", "--no-color"))
    files: list[dict[str, Any]] = []
    entries: list[tuple[str, str, str]] = []
    for line in names:
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0][:1]
        path = parts[-1]
        old_path = parts[1] if code in ("R", "C") and len(parts) == 3 else path
        entries.append((_STATUS.get(code, "modified"), path, old_path))
    if head_sha == WORKING:  # untracked files are new files too
        known = {p for _s, p, _o in entries}
        entries += [("added", p, p) for p in access.untracked() if p not in known]
    functions: list[dict[str, Any]] = []
    for status, path, old_path in entries:
        added, removed = numstat.get(path, (0, 0))
        new_text = access.read_file(head_sha, path) if status != "deleted" else ""
        old_text = access.read_file(base_sha, old_path) if status != "added" else ""
        if status == "added" and head_sha == WORKING and path not in numstat:
            added = len(new_text.splitlines())
        entry = {"path": path, "old_path": old_path, "status": status, "language": language_of(path),
                 "code": is_code_path(path), "added_lines": added, "removed_lines": removed, "functions": 0}
        if entry["code"]:
            info = patch.get(path) or {"old": [], "new": [], "inserted_after": [], "inserted_text": []}
            if status == "added":
                info = {**info, "new": [(1, max(1, len(new_text.splitlines())))], "old": []}
            elif status == "deleted":
                info = {**info, "old": [(1, max(1, len(old_text.splitlines())))], "new": []}
            old_defs = {f.qualname: f for f in file_functions(old_path, old_text)} if old_text and not path.endswith(".ipynb") else {}
            for f, fstatus in _function_changes(path, old_path, old_text, new_text, info):
                row = {**f.public(), "id": f"{path}::{f.qualname}", "file": path, "status": fstatus}
                before = old_defs.get(f.qualname)
                if fstatus == "modified" and before is not None and before.signature != f.signature:
                    row["signature_before"] = before.signature
                    # only a change in how it can be called counts; annotation-only edits do not
                    row["signature_changed"] = before.params != f.params
                    row["annotations_only"] = before.params == f.params
                functions.append(row)
                entry["functions"] += 1
        files.append(entry)
    files.sort(key=lambda f: (not f["code"], f["path"]))
    stats = {
        "files": len(files), "code_files": sum(1 for f in files if f["code"]),
        "added_lines": sum(f["added_lines"] for f in files), "removed_lines": sum(f["removed_lines"] for f in files),
        "functions": len(functions),
        "functions_by_status": {s: sum(1 for f in functions if f["status"] == s) for s in ("added", "modified", "deleted")},
    }
    return {"base": base_sha, "head": head_sha, "labels": labels, "files": files, "functions": functions, "stats": stats}
