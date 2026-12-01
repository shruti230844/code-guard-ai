"""Background indexing jobs with retries (run via FastAPI BackgroundTasks)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from backend.redact import redact
from database.db import get_db

logger = logging.getLogger(__name__)

# Overridable factory so tests can inject a fake indexer.
# Called with no arguments for the primary repository, or with the repository name.
indexer_factory: Callable[..., Any] | None = None


def _indexer(repository: str | None = None) -> Any:
    if indexer_factory is not None:
        return indexer_factory(repository) if repository else indexer_factory()
    from ingestion.indexer import default_indexer

    return default_indexer(repository)


def _invalidate(repository: str | None) -> None:
    from backend.repositories import find_target
    from rag.hybrid_v2 import get_searcher

    target = find_target(repository)
    if target is not None:
        get_searcher(None if target.primary else target.collection).invalidate()


def run_job(job_id: int, kind: str, params: dict[str, Any] | None = None, retries: int = 2) -> None:
    db = get_db()
    params = params or {}
    repository = params.get("repository") or None
    db.update_job(job_id, "running")
    for attempt in range(retries + 1):
        try:
            indexer = _indexer(repository)
            if kind == "full":
                stats = indexer.full_index()
            elif kind == "incremental":
                stats = indexer.incremental_index()
            elif kind == "github_item":
                stats = indexer.refresh_github_item(int(params["number"]))
            else:
                raise ValueError(f"Unknown job kind {kind}")
            _invalidate(repository)
            db.update_job(job_id, "succeeded", stats={**stats, "attempts": attempt + 1})
            logger.info("Job %s (%s) succeeded: %s", job_id, kind, stats)
            return
        except Exception as error:
            message = redact(str(error))
            logger.error("Job %s (%s) attempt %s failed: %s: %s", job_id, kind, attempt + 1, type(error).__name__, message)
            if attempt < retries:
                time.sleep(2 ** (attempt + 1))
                continue
            db.update_job(job_id, "failed", error=message[:1000])
