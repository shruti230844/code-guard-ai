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


class WhatIfRequest(BaseModel):
    repository: str | None = Field(None, max_length=200)
    function: str = Field(min_length=1, max_length=400, description="id (file::qualname), qualname or name")
    change: str | None = Field(None, pattern="^(behavior|signature|delete|rename)$")
    new_code: str | None = Field(None, max_length=50_000, description="optional: the proposed new version of the function")
    revision: str | None = Field(None, max_length=200, description="version to analyse; default HEAD (WORKING for local)")
    depth: int = Field(3, ge=1, le=6)
    save: bool = True


@router.post("/what-if")
def what_if_analysis(
    body: WhatIfRequest,
    settings: Settings = Depends(get_settings),
    user: str | None = Depends(current_user),
):
    """Predict the impact of a hypothetical change to one function. The repository is not modified."""
    from analyzer.engine import graph_at
    from analyzer.tests_select import recommend
    from analyzer.whatif import what_if

    target = repositories.get_target(body.repository, settings)
    access = _access(target, settings)
    rev = (body.revision or "HEAD").strip()
    if rev.upper() == WORKING:
        if not target.is_local:
            raise HTTPException(400, "WORKING is only available for local repositories.")
        rev = WORKING
    else:
        rev = _run(access.resolve, rev).hexsha
    started = time.perf_counter()
    graph = _run(graph_at, access, rev)
    sources = _run(access.code_sources, rev)
    result = _run(what_if, graph, sources, body.function, body.change, body.new_code, min(body.depth, settings.analysis_max_depth))
    synthetic_changes = {"functions": [{**result["target"], "status": "deleted" if result["change"] in ("delete", "rename") else "modified"}],
                         "files": [{"path": result["target"]["file"], "code": True}]}
    result["tests"] = recommend(graph, synthetic_changes, result["impact"])
    for key in ("affected", "dependencies", "targets"):
        for row in result["impact"].get(key, []):
            row["url"] = _url(target, rev, row)
    result["target"]["url"] = _url(target, rev, result["target"])
    t = result["target"]
    record = {
        "id": uuid.uuid4().hex[:12], "repository": target.full_name, "kind": "what-if",
        "title": f"What if: {result['change']} {t['qualname']}", "base": None, "head": rev,
        "risk_level": result["risk"]["level"], "risk_score": result["risk"]["score"],
        "summary": {"files": 1, "functions": 1, **{f"impact_{k}": v for k, v in result["impact"]["summary"].items()},
                    "risk_confidence": result["risk"]["confidence"]},
        "result": {"repository": target.full_name, "depth": body.depth, "revision": rev,
                   "new_code": body.new_code, **result},
        "duration_ms": round((time.perf_counter() - started) * 1000, 1), "created_by": user, "created_at": utcnow(),
    }
    if body.save:
        get_db().save_analysis(record)
    return record


class RunTestsRequest(BaseModel):
    tests: list[str] = Field(min_length=1, max_length=200, description="pytest ids, e.g. tests/test_x.py::test_y")


@router.post("/analysis/{analysis_id}/tests/run")
def run_analysis_tests(
    analysis_id: str,
    body: RunTestsRequest,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Run selected tests in a throwaway Podman container (local mode only), on the analysed version."""
    from analyzer.sandbox import run_tests

    db = get_db()
    record = db.get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    target = repositories.get_target(record["repository"], settings)
    result = _run(run_tests, _access(target, settings), record["head"] or "HEAD", body.tests, settings)
    result["ran_at"] = utcnow()
    record["result"].setdefault("test_runs", []).insert(0, result)
    record["result"]["test_runs"] = record["result"]["test_runs"][:10]
    db.update_analysis_result(analysis_id, record["result"])
    return result


@router.post("/analysis/{analysis_id}/explain")
def explain_analysis(
    analysis_id: str,
    refresh: bool = Query(False, description="generate again even if an explanation exists"),
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    """Plain-language impact report from the LLM, grounded in the analysis facts and retrieved repository context."""
    from llm.explain import explain

    db = get_db()
    record = db.get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    if record["result"].get("explanation") and not refresh:
        return record["result"]["explanation"]
    target = repositories.find_target(record["repository"], settings)
    access = None
    if target is not None:
        try:
            access = RepoAccess(repositories.repo_path(target, settings))
        except RepoError:
            access = None
    collection = None if target is None or target.primary else target.collection
    try:
        result = explain(record, access, collection)
    except Exception as error:  # provider down, quota, timeout: report it, keep the analysis
        from backend.redact import redact

        logger.warning("Explanation failed: %s", redact(str(error)))
        raise HTTPException(503, f"The language model could not be reached ({type(error).__name__}). "
                                 "Check the LLM settings, or try again.") from None
    record["result"]["explanation"] = result
    db.update_analysis_result(analysis_id, record["result"])
    return result


@router.get("/analysis/{analysis_id}/report.json")
def report_json(analysis_id: str, _user: str | None = Depends(current_user)):
    from fastapi.responses import JSONResponse

    from reports.export import to_json

    record = get_db().get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    return JSONResponse(to_json(record), headers={"Content-Disposition": f'attachment; filename="codeguard-{analysis_id}.json"'})


@router.get("/analysis/{analysis_id}/report.pdf")
def report_pdf(analysis_id: str, _user: str | None = Depends(current_user)):
    from fastapi.responses import Response

    from reports.export import to_pdf

    record = get_db().get_analysis(analysis_id)
    if record is None:
        raise HTTPException(404, f"No analysis {analysis_id}")
    return Response(to_pdf(record), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="codeguard-{analysis_id}.pdf"'})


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
