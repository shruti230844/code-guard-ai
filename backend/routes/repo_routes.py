"""/api/repos — list, add and remove indexed repositories (multi-repository support)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field

from backend import repositories
from backend.auth import current_user
from backend.config import get_settings
from backend.jobs import run_job
from database.db import get_db

router = APIRouter(prefix="/api/repos", tags=["repositories"])


class AddRepository(BaseModel):
    repository: str = Field(min_length=3, max_length=300, description="owner/name or a github.com URL")
    branch: str | None = Field(default=None, max_length=200, description="defaults to the repository's default branch")


def _describe(target: repositories.RepoTarget) -> dict:
    db = get_db()
    primary = get_settings().repository_full_name
    jobs = db.list_jobs(1, repository=target.full_name, primary=primary)
    return {
        "repository": target.full_name,
        "branch": target.branch,
        "primary": target.primary,
        "private": target.private,
        "state": db.get_repo_state(target.full_name),
        "last_job": jobs[0] if jobs else None,
        "url": f"https://github.com/{target.full_name}",
    }


@router.get("")
def list_repositories(_user: str | None = Depends(current_user)):
    return {"repositories": [_describe(t) for t in repositories.list_targets()]}


@router.post("", status_code=202)
def add_repository(body: AddRepository, background: BackgroundTasks, _user: str | None = Depends(current_user)):
    """Check the repository on GitHub, register it and start a full index in the background."""
    target = repositories.add_repository(body.repository, body.branch)
    params = {"repository": target.full_name}
    job_id = get_db().create_job("full", "repository_added", params)
    background.add_task(run_job, job_id, "full", params)
    return {"status": "queued", "job_id": job_id, **_describe(target)}


@router.delete("/{owner}/{name}")
def remove_repository(owner: str, name: str, _user: str | None = Depends(current_user)):
    """Unregister an added repository and drop its knowledge base (the primary one cannot be removed)."""
    from rag import store
    from rag.hybrid_v2 import set_searcher

    target = repositories.remove_repository(f"{owner}/{name}")
    set_searcher(None, target.collection)
    store.delete_collection(target.collection)
    return {"status": "removed", "repository": target.full_name}
