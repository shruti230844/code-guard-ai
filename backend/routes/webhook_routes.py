"""Webhooks: GitHub (signed with the webhook secret) and CI (signed by kb-update.yml).

Both verify an HMAC-SHA256 signature over the raw body, deduplicate by delivery id,
and queue the smallest indexing job that covers the event.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from backend.config import Settings, get_settings
from backend.jobs import run_job
from backend.repositories import RepoTarget, find_target
from database.db import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])
MAX_BODY = 5 * 1024 * 1024


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str | None) -> None:
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhook secret is not configured")
    if not header or not hmac.compare_digest(sign(secret, body), header):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature")


async def _read_body(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Payload too large")
    return body


def _scope(target: RepoTarget) -> dict[str, str]:
    """Job params naming the repository; empty for the primary one (jobs default to it)."""
    return {} if target.primary else {"repository": target.full_name}


def _queue(
    background: BackgroundTasks, delivery_id: str, event: str, kind: str, trigger: str, params: dict[str, Any]
) -> dict[str, Any]:
    db = get_db()
    if not db.register_delivery(delivery_id, event):
        logger.info("Duplicate delivery %s ignored", delivery_id)
        return {"status": "duplicate", "delivery_id": delivery_id}
    job_id = db.create_job(kind, trigger, {"event": event, "delivery_id": delivery_id, **params})
    db.link_delivery_job(delivery_id, job_id)
    background.add_task(run_job, job_id, kind, params)
    return {"status": "queued", "job_id": job_id, "kind": kind}


@router.post("/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request, background: BackgroundTasks, settings: Settings = Depends(get_settings)
):
    body = await _read_body(request)
    verify_signature(settings.github_webhook_secret, body, request.headers.get("x-hub-signature-256"))
    event = request.headers.get("x-github-event", "")
    delivery_id = request.headers.get("x-github-delivery", "")
    if not delivery_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing X-GitHub-Delivery")
    if event == "ping":
        return {"status": "pong"}
    payload = json.loads(body or b"{}")
    repo = (payload.get("repository") or {}).get("full_name", "")
    target = find_target(repo, settings) if repo else None
    if target is None:
        return {"status": "ignored", "reason": f"repository {repo} is not indexed"}
    scope = _scope(target)

    if event == "push":
        if payload.get("ref") != f"refs/heads/{target.branch}":
            return {"status": "ignored", "reason": "not the indexed branch"}
        return _queue(
            background, delivery_id, event, "incremental", "github_push", {"after": payload.get("after"), **scope}
        )
    if event == "pull_request":
        # A merged PR also produces a push event, which re-indexes the code; here we refresh the PR text.
        number = (payload.get("pull_request") or {}).get("number")
        return _queue(background, delivery_id, event, "github_item", "github_pull_request", {"number": number, **scope})
    if event in ("issues", "issue_comment"):
        number = (payload.get("issue") or {}).get("number")
        return _queue(background, delivery_id, event, "github_item", f"github_{event}", {"number": number, **scope})
    return {"status": "ignored", "reason": f"event {event} not handled"}


@router.post("/ci", status_code=status.HTTP_202_ACCEPTED)
async def ci_webhook(request: Request, background: BackgroundTasks, settings: Settings = Depends(get_settings)):
    body = await _read_body(request)
    verify_signature(settings.ci_webhook_secret, body, request.headers.get("x-signature-256"))
    delivery_id = request.headers.get("x-delivery-id", "")
    if not delivery_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing X-Delivery-Id")
    payload = json.loads(body or b"{}")
    repo = payload.get("repository", "")
    target = find_target(repo, settings) if repo else None
    if target is None:
        return {"status": "ignored", "reason": f"repository {repo} is not indexed"}
    scope = _scope(target)
    number = payload.get("number")
    if payload.get("event") in ("issues", "issue_comment", "pull_request") and number:
        return _queue(
            background, f"ci:{delivery_id}", payload["event"], "github_item", "ci", {"number": int(number), **scope}
        )
    return _queue(
        background, f"ci:{delivery_id}", payload.get("event", "push"), "incremental", "ci",
        {"sha": payload.get("sha"), **scope},
    )
