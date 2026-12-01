"""CodeGuard AI — FastAPI application.

CodeGuard AI (impact analysis): GET / (status; browsers -> /app), GET /health, POST /analyze, POST /what-if,
POST /repository/clone, GET /repository/info, GET /analyses, GET /analysis/{id}, GET /analysis/{id}/graph,
/api/impact/* (function / commit / diff impact).

v1 endpoints are preserved with the same paths and response fields:
  GET  /v1              -> v1 dashboard (frontend/index.html)
  GET  /api/health      -> {"status": "healthy"}
  GET  /api/history     -> recent commits of this project's own repository
  GET  /api/evaluation  -> stored evaluation results
  POST /api/query       -> answer + evidence (now via the v2 LangGraph pipeline)
New in v2: /app (v2 dashboard), /api/auth/*, /api/chat, /api/chat/stream (SSE),
/api/webhooks/{github,ci}, /api/kb/*, /api/commits, /api/metrics/latency, /api/health/ready.
"""

from __future__ import annotations

import json
import logging
import subprocess
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from analyzer.repo import RepoError
from backend.auth import current_user, ensure_admin_user
from backend.config import PROJECT_ROOT, get_settings
from backend.logging_setup import RequestIdMiddleware, configure_logging
from backend.repositories import RepositoryError
from backend.routes import (
    auth_routes,
    chat_routes,
    codeguard_routes,
    impact_routes,
    kb_routes,
    repo_routes,
    webhook_routes,
)
from database.db import get_db
from rag.cache import get_cache
from rag.pipeline import answer_question

logger = logging.getLogger(__name__)


def _warm_up() -> None:
    """Load models into memory in the background so the first user query is not slow."""
    from rag.embeddings import warm_up as warm_embeddings
    from rag.llm import get_chat_model

    ok = warm_embeddings()
    try:
        get_chat_model().invoke("Reply with OK.")
        llm_ok = True
    except Exception as error:
        logger.warning("LLM warm-up failed: %s", error)
        llm_ok = False
    logger.info("Warm-up finished (embeddings=%s, llm=%s)", ok, llm_ok)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.is_production and settings.jwt_secret.startswith("dev-only"):
        raise RuntimeError("Set JWT_SECRET before running in production")
    get_db()
    ensure_admin_user(settings)
    if settings.warmup_on_start:
        threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(
    title="CodeGuard AI",
    description=(
        "Code impact analysis and risk prediction: what a change can break, why, and which tests to run. "
        "Also answers questions about a repository's code and history with cited evidence."
    ),
    version="3.0.0",
    lifespan=lifespan,
)
app.add_middleware(RequestIdMiddleware)
_origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

app.include_router(auth_routes.router)
app.include_router(chat_routes.router)
app.include_router(webhook_routes.router)
app.include_router(kb_routes.router)
app.include_router(repo_routes.router)
app.include_router(impact_routes.router)
app.include_router(codeguard_routes.router)


@app.exception_handler(RepositoryError)
async def repository_error(_request, error: RepositoryError):
    return JSONResponse(status_code=error.status, content={"detail": str(error)})


@app.exception_handler(RepoError)
async def repo_error(_request, error: RepoError):
    return JSONResponse(status_code=error.status, content={"detail": str(error)})


@app.exception_handler(Exception)
async def unhandled(_request, error: Exception):
    logger.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


class QueryRequest(BaseModel):
    question: str


# ------------------------------------------------------------------ pages
@app.get("/", tags=["CodeGuard AI"], summary="Application status (browsers are sent to the dashboard)")
def root(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/app", status_code=307)
    settings = get_settings()
    return {
        "name": "CodeGuard AI",
        "status": "running",
        "version": app.version,
        "environment": settings.app_env,
        "dashboard": "/app",
        "docs": "/docs",
        "auth_required": settings.auth_required,
    }


@app.get("/health", tags=["CodeGuard AI"], summary="Health check")
def health_root():
    return {"status": "healthy", "name": "CodeGuard AI"}


@app.get("/v1", include_in_schema=False)
def dashboard_v1():
    return FileResponse(PROJECT_ROOT / "frontend" / "index.html")


@app.get("/app", include_in_schema=False)
def app_v2():
    return FileResponse(PROJECT_ROOT / "frontend" / "app.html")


# ----------------------------------------------------------------- health
@app.get("/api/health")
def health():
    return {"status": "healthy"}


@app.get("/api/health/ready")
def ready():
    checks: dict[str, bool] = {}
    try:
        get_db().count_users()
        checks["database"] = True
    except Exception:
        checks["database"] = False
    checks["cache"] = get_cache().ping()
    try:
        from rag.store import get_collection

        get_collection().count()
        checks["vector_store"] = True
    except Exception:
        checks["vector_store"] = False
    status_code = 200 if all(checks.values()) else 503
    return JSONResponse(status_code=status_code, content={"ready": status_code == 200, "checks": checks})


# ------------------------------------------------------------- v1 endpoints
@app.get("/api/history")
def repository_history():
    """Return recent commits from this project's own repository (v1 behaviour)."""
    project_root = Path(__file__).resolve().parent.parent

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(project_root), *args], capture_output=True, text=True, check=True
        ).stdout

    commits = []
    try:
        output = git("log", "-8", "--date=iso-strict", "--pretty=format:%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1e")
        branch = git("branch", "--show-current").strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {"repository": project_root.name, "branch": "", "commits": []}
    for record in output.split("\x1e"):
        parts = record.strip().split("\x1f")
        if len(parts) == 5:
            sha, short_sha, author, date, message = parts
            commits.append({"sha": sha, "short_sha": short_sha, "author": author, "date": date, "message": message})
    return {"repository": project_root.name, "branch": branch, "commits": commits}


@app.get("/api/evaluation")
def evaluation_metrics():
    """Return stored evaluation results (v1 files + latest v2 latency/eval runs)."""

    def load_json(path: Path):
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    results_dir = PROJECT_ROOT / "evaluation" / "results"
    latest = {}
    summaries = {}
    if results_dir.exists():
        for prefix in ("latency", "eval_v2"):
            files = sorted(results_dir.glob(f"{prefix}_*.json"))
            latest[prefix] = load_json(files[-1]) if files else None
        # measured summaries written from the result files (see docs/EVALUATION_REPORT.md)
        for key, prefix in (("step6", "step6_summary"), ("q60", "q60_summary"), ("history_demo", "history_demo")):
            files = sorted(results_dir.glob(f"{prefix}_*.json"))
            summaries[key] = load_json(files[-1]) if files else None
            if summaries[key] is not None:
                summaries[key]["file"] = files[-1].name
    return {
        "baseline": load_json(PROJECT_ROOT / "evaluation" / "baseline_metrics.json"),
        "rag": load_json(PROJECT_ROOT / "evaluation" / "metrics.json"),
        "comparison": load_json(PROJECT_ROOT / "evaluation" / "graphs" / "comparison_values.json"),
        "v2": latest,
        "summaries": summaries,
    }


@app.post("/api/query")
async def query_repository(request: QueryRequest, _user: str | None = Depends(current_user)):
    """v1-compatible response shape, produced by the v2 pipeline."""
    question = request.question.strip()
    if not question:
        return {"answer": "Please provide a repository question.", "evidence": []}
    result = await answer_question(question)
    evidence = [
        {
            **e,
            "github_url": e.get("url"),
            "distance": None,  # v2 ranks by hybrid score (see "score")
        }
        for e in result["evidence"]
    ]
    return {**result, "question": question, "evidence": evidence}
