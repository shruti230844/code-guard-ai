"""CodeGuard AI API: repositories, change analysis, analysis history and dependency graphs.

    POST /repository/clone      clone a public GitHub repository (or register a local folder, when enabled)
    GET  /repository/info       branches, commits, languages, functions/classes/tests of a repository
    POST /analyze               what changed between two revisions and what it can affect
    GET  /analyses              analysis history
    GET  /analysis/{id}         one stored analysis
    GET  /analysis/{id}/graph   its dependency graph (nodes + edges) for visualisation
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from analyzer.engine import analyze_change, repo_overview
from analyzer.repo import WORKING, RepoAccess, RepoError, clone_github
from backend import repositories
from backend.auth import current_user
from backend.config import Settings, get_settings
from backend.jobs import run_job
from database.db import get_db, utcnow

logger = logging.getLogger(__name__)
router = APIRouter(tags=["CodeGuard AI"])
REPOSITORY = Query(None, max_length=200, description="owner/name or local/<folder>; default: the primary repository")


class CloneRequest(BaseModel):
    url: str = Field(min_length=3, max_length=500, description="github.com URL or owner/name; or a local folder path")
    branch: str | None = Field(None, max_length=200)
    index: bool = Field(True, description="also build the knowledge base (RAG) in the background")


class AnalyzeRequest(BaseModel):
    repository: str | None = Field(None, max_length=200)
    base: str | None = Field(None, max_length=200, description="older revision; default: parent of head")
    head: str | None = Field(None, max_length=200, description="newer revision, or WORKING for uncommitted changes")
    depth: int = Field(3, ge=1, le=6, description="levels of callers to follow")
    save: bool = True


def _access(target: repositories.RepoTarget, settings: Settings) -> RepoAccess:
    try:
        return RepoAccess(repositories.repo_path(target, settings))
    except RepoError as error:
        raise HTTPException(error.status, str(error)) from None


def _run(fn, *args):
    try:
        return fn(*args)
    except RepoError as error:
        raise HTTPException(error.status, str(error)) from None


def _url(target: repositories.RepoTarget, sha: str | None, row: dict[str, Any]) -> str | None:
    if target.is_local or not sha or sha == WORKING:
        return None
    url = f"https://github.com/{target.full_name}/blob/{sha}/{row['file']}"
    return url if row.get("cell") else f"{url}#L{row['start_line']}-L{row['end_line']}"


@router.post("/repository/clone", status_code=201)
def clone_repository(
    body: CloneRequest,
    background: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Clone a public GitHub repository for analysis (private ones need GITHUB_TOKEN), or register a local path."""
    text = body.url.strip()
    looks_local = text.startswith(("/", "\\", "~")) or (len(text) > 2 and text[1] == ":")
    if looks_local:
        target = repositories.add_local_repository(text, settings)
    else:
        try:
            target = repositories.get_target(repositories.parse_repository(text), settings)
        except repositories.RepositoryError as error:
            if error.status != 404:
                raise
            target = repositories.add_repository(text, body.branch, settings)
        started = time.perf_counter()
        _run(clone_github, target.full_name, repositories.repo_path(target, settings), target.branch, settings.github_token)
        logger.info("Cloned %s in %.1fs", target.full_name, time.perf_counter() - started)
    job_id = None
    if body.index:
        params = {} if target.primary else {"repository": target.full_name}
        job_id = get_db().create_job("full", "repository_added", params)
        background.add_task(run_job, job_id, "full", params)
    overview = _run(repo_overview, _access(target, settings))
    return {"repository": target.full_name, "local": target.is_local, "url": target.web_url,
            "index_job": job_id, **overview}


@router.get("/settings")
def server_settings(settings: Settings = Depends(get_settings), _user: str | None = Depends(current_user)):
    """Read-only server configuration for the Settings page (no secrets, no URLs)."""
    hosted = settings.llm_provider == "openai_compatible"
    return {
        "environment": settings.app_env,
        "auth_required": settings.auth_required,
        "local_repos": settings.allow_local_repos,
        "test_sandbox": settings.allow_test_sandbox,
        "max_depth": settings.analysis_max_depth,
        "llm": {"provider": settings.llm_provider, "model": settings.openai_model if hosted else settings.ollama_model,
                "fallback": settings.llm_fallback_provider or None,
                "fallback_model": settings.ollama_model if settings.llm_fallback_provider == "ollama" else None},
        "embedding_model": settings.embedding_model,
    }


@router.get("/repository/info")
def repository_info(
    repository: str | None = REPOSITORY,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    target = repositories.get_target(repository, settings)
    overview = _run(repo_overview, _access(target, settings))
    recent = _run(_access(target, settings).recent_commits, "HEAD", 15)
    return {
        "repository": target.full_name, "local": target.is_local, "url": target.web_url,
        "primary": target.primary, "configured_branch": target.branch, "recent_commits": recent,
        "analyses": len(get_db().list_analyses(target.full_name, 500)), **overview,
    }


def _title(labels: dict[str, str], changes: dict[str, Any], base_given: bool) -> str:
    head = labels["head"]
    if changes["head"] == WORKING:
        return "Uncommitted changes"
    short = changes["head"][:7]
    named = head not in ("HEAD", short) and not changes["head"].startswith(head)
    head_text = f"{head} ({short})" if named else short
    if base_given:
        return f"{labels['base']} → {head_text}"
    return head_text if named else f"Commit {short}"


@router.post("/analyze")
def analyze(
    body: AnalyzeRequest,
    settings: Settings = Depends(get_settings),
    user: str | None = Depends(current_user),
):
    """Detect what changed between `base` and `head` and predict what it can affect."""
    target = repositories.get_target(body.repository, settings)
    if (body.head or "").strip().upper() == WORKING and not target.is_local:
        raise HTTPException(400, "Uncommitted changes can only be analysed for local repositories.")
    access = _access(target, settings)
    started = time.perf_counter()
    result = _run(analyze_change, access, body.base, body.head, min(body.depth, settings.analysis_max_depth))
    changes, report = result["changes"], result["impact"]
    for key in ("affected", "dependencies", "targets"):
        for row in report.get(key, []):
            row["url"] = _url(target, changes["head"], row)
    for row in changes["functions"]:
        row["url"] = _url(target, changes["base"] if row["status"] == "deleted" else changes["head"], row)
    record = {
        "id": uuid.uuid4().hex[:12],
        "repository": target.full_name,
        "kind": "change",
        "title": _title(changes["labels"], changes, bool((body.base or "").strip())),
        "base": changes["base"],
        "head": changes["head"],
        "risk_level": result["risk"]["level"],
        "risk_score": result["risk"]["score"],
        "summary": {**changes["stats"], **{f"impact_{k}": v for k, v in report["summary"].items()},
                    "risk_confidence": result["risk"]["confidence"]},
        "result": {"repository": target.full_name, "depth": body.depth, **result},
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "created_by": user,
        "created_at": utcnow(),
    }
    if body.save:
        get_db().save_analysis(record)
    return record


@router.get("/analyses")
def list_analyses(
    repository: str | None = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=500),
    _user: str | None = Depends(current_user),
):
    return {"analyses": get_db().list_analyses(repository, limit)}


@router.get("/analysis/{analysis_id}")
def get_analysis(analysis_id: str, _user: str | None = Depends(current_user)):
    record = get_db().get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    return record


@router.delete("/analysis/{analysis_id}")
def delete_analysis(analysis_id: str, _user: str | None = Depends(current_user)):
    if not get_db().delete_analysis(analysis_id):
        raise HTTPException(404, f"No analysis {analysis_id}")
    return {"status": "deleted", "id": analysis_id}


def build_graph(result: dict[str, Any]) -> dict[str, Any]:
    """Nodes: changed functions, affected functions (callers), tests, dependencies. Edges point caller -> callee."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []

    def node(row: dict[str, Any], role: str, level: int) -> None:
        if row["id"] in nodes:
            return
        nodes[row["id"]] = {"id": row["id"], "label": row["qualname"] if row.get("kind") != "module" else "top-level code",
                            "file": row["file"], "kind": row.get("kind"), "role": role, "level": level,
                            "is_test": bool(row.get("is_test")), "status": row.get("status"),
                            "confidence": row.get("confidence", "certain"), "risk": row.get("risk")}

    report = result.get("impact", {})
    for row in result.get("changes", {}).get("functions", []) or report.get("targets", []):
        node(row, "deleted" if row.get("status") == "deleted" else "changed", 0)
    for row in report.get("affected", []):
        node(row, "test" if row["is_test"] else "affected", row["depth"])
        edges.append({"source": row["id"], "target": row["via"], "relation": row["relation"], "confidence": row["confidence"]})
    for row in report.get("dependencies", []):
        node(row, "dependency", -1)
        for user in row.get("used_by", []):
            edges.append({"source": user, "target": row["id"], "relation": row.get("relation", "call"),
                          "confidence": row.get("confidence", "certain")})
    return {"nodes": list(nodes.values()), "edges": [e for e in edges if e["source"] in nodes and e["target"] in nodes]}


@router.get("/analysis/{analysis_id}/graph")
def analysis_graph(analysis_id: str, _user: str | None = Depends(current_user)):
    record = get_db().get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    return {"id": analysis_id, **build_graph(record["result"])}
