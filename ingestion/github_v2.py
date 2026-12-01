"""GitHub REST access for v2: pagination, rate-limit awareness, PR/issue documents.

v1's ingestion/github_client.py is kept unchanged for the v1 pipeline/evaluation.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx

from ingestion.chunkers import Chunk

logger = logging.getLogger(__name__)
API = "https://api.github.com"
ISSUE_REF = re.compile(r"(?:(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+)?#(\d+)", re.I)


class GitHubAPI:
    def __init__(self, owner: str, repo: str, token: str = "", client: httpx.Client | None = None):
        self.owner, self.repo = owner, repo
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "repository-history-assistant-v2",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.http = client or httpx.Client(base_url=API, headers=headers, timeout=20)
        self.calls = 0

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"

    def _get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        for attempt in range(3):
            response = self.http.get(path, params=params)
            self.calls += 1
            remaining = response.headers.get("x-ratelimit-remaining")
            if response.status_code in (403, 429) and remaining == "0":
                reset = int(response.headers.get("x-ratelimit-reset", "0"))
                wait = max(1, min(60, reset - int(time.time())))
                logger.warning("GitHub rate limit reached; waiting %ss", wait)
                time.sleep(wait)
                continue
            if response.status_code >= 500 and attempt < 2:
                time.sleep(2**attempt)
                continue
            response.raise_for_status()
            return response
        response.raise_for_status()
        return response

    def paginate(self, path: str, params: dict[str, Any] | None = None, max_items: int = 100) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        params = {**(params or {}), "per_page": min(100, max_items)}
        url: str | None = path
        while url and len(items) < max_items:
            response = self._get(url, params=params)
            items.extend(response.json())
            url = response.links.get("next", {}).get("url")
            params = None  # the next URL already carries the query string
        return items[:max_items]

    # ----------------------------------------------------------- documents
    def pull_request_chunk(self, pr: dict[str, Any], with_files: bool = True) -> Chunk:
        number = pr["number"]
        files: list[str] = []
        if with_files:
            try:
                files = [f["filename"] for f in self.paginate(f"/repos/{self.full_name}/pulls/{number}/files", max_items=100)]
            except httpx.HTTPError as error:
                logger.warning("PR #%s files unavailable: %s", number, error)
        body = (pr.get("body") or "").strip()
        linked = sorted({int(n) for n in ISSUE_REF.findall(f"{pr.get('title', '')} {body}") if int(n) != number})
        state = "merged" if pr.get("merged_at") else pr.get("state", "")
        text = (
            f"Pull request #{number}: {pr.get('title', '')}\n"
            f"State: {state} · Author: {(pr.get('user') or {}).get('login', '')} · "
            f"Created: {pr.get('created_at', '')} · Merged: {pr.get('merged_at') or '-'}\n"
            f"Base: {(pr.get('base') or {}).get('ref', '')} ← Head: {(pr.get('head') or {}).get('ref', '')}\n"
            f"Linked issues: {', '.join('#' + str(n) for n in linked) or 'none'}\n"
            f"Changed files: {', '.join(files[:50]) or 'unknown'}\n\n{body[:4000]}"
        )
        meta = {
            "source_type": "github_pull_request",
            "repository": self.full_name,
            "number": number,
            "github_url": pr.get("html_url", ""),
            "author": (pr.get("user") or {}).get("login", ""),
            "date": pr.get("updated_at", ""),
            "message": pr.get("title", ""),
            "state": state,
            "commit_sha": pr.get("merge_commit_sha") or "",
            "linked_issues": ",".join(map(str, linked)),
            "files": ", ".join(files)[:500],
        }
        return Chunk(id=f"pr:{self.full_name}:{number}", text=text, metadata=meta)

    def issue_chunk(self, issue: dict[str, Any], with_comments: bool = True) -> Chunk:
        number = issue["number"]
        comments_text = ""
        if with_comments and issue.get("comments"):
            try:
                comments = self.paginate(f"/repos/{self.full_name}/issues/{number}/comments", max_items=10)
                comments_text = "\n".join(
                    f"- {(c.get('user') or {}).get('login', '')}: {(c.get('body') or '').strip()[:500]}" for c in comments
                )
            except httpx.HTTPError as error:
                logger.warning("Issue #%s comments unavailable: %s", number, error)
        labels = ", ".join(label.get("name", "") for label in issue.get("labels", []))
        text = (
            f"Issue #{number}: {issue.get('title', '')}\n"
            f"State: {issue.get('state', '')} · Author: {(issue.get('user') or {}).get('login', '')} · "
            f"Created: {issue.get('created_at', '')} · Closed: {issue.get('closed_at') or '-'}\n"
            f"Labels: {labels or 'none'}\n\n{(issue.get('body') or '').strip()[:3000]}"
            + (f"\n\nComments:\n{comments_text}" if comments_text else "")
        )
        meta = {
            "source_type": "github_issue",
            "repository": self.full_name,
            "number": number,
            "github_url": issue.get("html_url", ""),
            "author": (issue.get("user") or {}).get("login", ""),
            "date": issue.get("updated_at", ""),
            "message": issue.get("title", ""),
            "state": issue.get("state", ""),
            "labels": labels,
        }
        return Chunk(id=f"issue:{self.full_name}:{number}", text=text, metadata=meta)

    def recent_pr_issue_chunks(self, since: str | None = None, max_items: int = 60) -> list[Chunk]:
        """PRs and issues updated since `since` (ISO time) — or the most recent ones."""
        chunks: list[Chunk] = []
        params: dict[str, Any] = {"state": "all", "sort": "updated", "direction": "desc"}
        if since:
            params["since"] = since
        for item in self.paginate(f"/repos/{self.full_name}/issues", params, max_items=max_items):
            if "pull_request" in item:
                pr = self._get(f"/repos/{self.full_name}/pulls/{item['number']}").json()
                chunks.append(self.pull_request_chunk(pr))
            else:
                chunks.append(self.issue_chunk(item))
        return chunks

    def item_chunk(self, number: int) -> Chunk:
        issue = self._get(f"/repos/{self.full_name}/issues/{number}").json()
        if "pull_request" in issue:
            return self.pull_request_chunk(self._get(f"/repos/{self.full_name}/pulls/{number}").json())
        return self.issue_chunk(issue)
