"""Evidence model shared by retrieval, generation, the API, the web UI and Android."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

CODE_TYPES = {"code", "github_file", "doc", "config"}
HISTORY_TYPES = {"commit", "github_commit"}
PR_ISSUE_TYPES = {"github_pull_request", "github_issue", "pull_request", "issue"}

_NONE_STRINGS = {"", "None", "none", "null"}


def _clean(value: Any) -> Any:
    if isinstance(value, str) and value.strip() in _NONE_STRINGS:
        return None
    return value


def _as_int(value: Any) -> int | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class Evidence(BaseModel):
    id: str
    chunk_id: str
    source_type: str
    repository: str | None = None
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    symbol: str | None = None
    commit_sha: str | None = None
    number: int | None = None
    author: str | None = None
    date: str | None = None
    message: str | None = None
    url: str | None = None
    score: float | None = None
    text: str = ""

    @property
    def label(self) -> str:
        """Short human-readable reference used inside prompts."""
        if self.source_type in HISTORY_TYPES and self.commit_sha:
            return f"commit {self.commit_sha[:10]}"
        if self.source_type in PR_ISSUE_TYPES and self.number:
            kind = "PR" if "pull" in self.source_type else "issue"
            return f"{kind} #{self.number}"
        if self.file_path:
            lines = (
                f":{self.start_line}-{self.end_line}"
                if self.start_line and self.end_line
                else ""
            )
            return f"{self.file_path}{lines}"
        return self.source_type


def build_url(meta: dict[str, Any], repository: str | None, branch: str = "main") -> str | None:
    """Prefer the stored URL; otherwise derive a GitHub link with line anchors."""
    url = _clean(meta.get("github_url")) or _clean(meta.get("url"))
    start, end = _as_int(meta.get("start_line")), _as_int(meta.get("end_line"))
    if url:
        if start and "#L" not in url and "/blob/" in url:
            url = f"{url}#L{start}" + (f"-L{end}" if end and end != start else "")
        return url
    if not repository or "/" not in repository or repository.startswith("/"):
        return None
    base = f"https://github.com/{repository}"
    sha = _clean(meta.get("commit_sha"))
    path = _clean(meta.get("file_path"))
    source_type = meta.get("source_type", "")
    if source_type in HISTORY_TYPES and sha:
        return f"{base}/commit/{sha}"
    if path:
        ref = sha or branch
        anchor = f"#L{start}" + (f"-L{end}" if end and end != start else "") if start else ""
        return f"{base}/blob/{ref}/{path}{anchor}"
    return None


def from_retrieved(item: dict[str, Any], index: int, branch: str = "main") -> Evidence:
    """Convert a retrieval result dict (v1 or v2 shape) into an Evidence object."""
    meta = {k: _clean(v) for k, v in (item.get("metadata") or {}).items()}
    repository = meta.get("repository")
    score = item.get("hybrid_score")
    if score is None and item.get("distance") is not None:
        score = 1.0 - float(item["distance"])
    return Evidence(
        id=f"E{index}",
        chunk_id=str(item.get("chunk_id", "")),
        source_type=str(meta.get("source_type") or "unknown"),
        repository=repository,
        file_path=meta.get("file_path"),
        start_line=_as_int(meta.get("start_line")),
        end_line=_as_int(meta.get("end_line")),
        symbol=meta.get("symbol"),
        commit_sha=meta.get("commit_sha"),
        number=_as_int(meta.get("number")),
        author=meta.get("author"),
        date=meta.get("date"),
        message=meta.get("message"),
        url=build_url(meta, repository, branch),
        score=round(float(score), 5) if score is not None else None,
        text=str(item.get("text") or ""),
    )


CITATION_RE = re.compile(r"\[E(\d+)\]")


def check_citations(answer: str, evidence: list[Evidence]) -> dict[str, Any]:
    """Validate [E#] citations: every cited id must exist; at least one citation if evidence exists."""
    cited = sorted({int(n) for n in CITATION_RE.findall(answer)})
    valid_ids = {int(e.id[1:]) for e in evidence}
    invalid = [n for n in cited if n not in valid_ids]
    says_insufficient = "insufficient" in answer.lower() or "not enough" in answer.lower()
    ok = not invalid and (bool(cited) or not evidence or says_insufficient)
    return {
        "cited": [f"E{n}" for n in cited],
        "invalid": [f"E{n}" for n in invalid],
        "valid": ok,
    }
