"""/api/kb — knowledge-base status, manual re-index, commit timeline; /api/metrics — latency."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query

from backend.auth import current_user
from backend.config import Settings, get_settings
from backend.jobs import run_job
from backend.repositories import get_target
from database.db import get_db
from rag.cache import get_cache
from rag.timing import summarize

router = APIRouter(prefix="/api", tags=["knowledge base"])


REPOSITORY = Query(None, max_length=200, description="owner/name; default: the primary repository")


@router.get("/kb/status")
def kb_status(
    repository: str | None = REPOSITORY,
    settings: Settings = Depends(get_settings),
    _user: str | None = Depends(current_user),
):
    db = get_db()
    target = get_target(repository, settings)
    jobs = (
        db.list_jobs(15)  # unchanged view for the primary repository: every job
        if repository is None
        else db.list_jobs(15, repository=target.full_name, primary=settings.repository_full_name)
    )
    return {
        "repository": target.full_name,
        "branch": target.branch,
        "primary": target.primary,
        "state": db.get_repo_state(target.full_name),
        "cache_backend": get_cache().backend_name,
        "composition": _composition(target),
        "jobs": jobs,
    }


def _composition(target) -> dict[str, int]:
    """Chunks in the repository's knowledge base, counted by source type."""
    from rag.store import get_collection

    try:
        metas = get_collection(None if target.primary else target.collection).get(include=["metadatas"])["metadatas"]
    except Exception:  # vector store unavailable: the status page still loads
        return {}
    counts: dict[str, int] = defaultdict(int)
    for meta in metas or []:
        counts[(meta or {}).get("source_type") or "other"] += 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


@router.post("/kb/reindex", status_code=202)
def kb_reindex(
    background: BackgroundTasks,
    mode: str = Query("incremental", pattern="^(incremental|full)$"),
    repository: str | None = REPOSITORY,
    _user: str | None = Depends(current_user),
):
    target = get_target(repository)
    params = {} if target.primary else {"repository": target.full_name}
    job_id = get_db().create_job(mode, "manual", params)
    background.add_task(run_job, job_id, mode, params)
    return {"status": "queued", "job_id": job_id, "kind": mode, "repository": target.full_name}


@router.get("/commits")
def commits(
    limit: int = Query(30, ge=1, le=200),
    file_path: str | None = None,
    repository: str | None = REPOSITORY,
    _user: str | None = Depends(current_user),
):
    """Commit timeline of an indexed repository, from its knowledge base."""
    from rag.store import get_collection

    target = get_target(repository)
    where: dict[str, Any] = {"source_type": "commit"}
    if file_path:
        where = {"$and": [{"source_type": "commit"}, {"file_path": file_path}]}
    records = get_collection(None if target.primary else target.collection).get(where=where, include=["metadatas"])
    by_sha: dict[str, dict[str, Any]] = {}
    for meta in records.get("metadatas") or []:
        sha = meta.get("commit_sha")
        if not sha:
            continue
        entry = by_sha.setdefault(
            sha,
            {
                "sha": sha,
                "short_sha": sha[:8],
                "author": meta.get("author"),
                "date": meta.get("date"),
                "message": meta.get("message"),
                "files": set(),
            },
        )
        if meta.get("file_path"):
            entry["files"].add(meta["file_path"])
    ordered = sorted(by_sha.values(), key=lambda c: c.get("date") or "", reverse=True)[:limit]
    for entry in ordered:
        entry["files"] = sorted(entry["files"])
    return {"repository": target.full_name, "commits": ordered}


STAGES = (
    "total_ms", "ttft_ms", "classify_ms", "retrieve_code_ms", "retrieve_history_ms",
    "retrieve_pr_issue_ms", "rank_ms", "generate_ms", "cache_lookup_ms",
)


@router.get("/metrics/latency")
def latency(limit: int = Query(500, ge=1, le=5000), _user: str | None = Depends(current_user)):
    rows = get_db().recent_timings(limit)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups["all"].append(row)
        groups["cached" if row["cache_hit"] else "uncached"].append(row)
        groups[f"model:{row['model']}"].append(row)
    summary = {
        name: {
            stage: summarize([float(r["timings"][stage]) for r in items if stage in r["timings"]])
            for stage in STAGES
        }
        for name, items in groups.items()
    }
    return {"samples": len(rows), "groups": summary, "recent": rows[:50]}
