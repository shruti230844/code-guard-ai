"""Multi-repository registry.

The repository configured in .env (GITHUB_OWNER / GITHUB_REPO) is the *primary* one and keeps
the existing Chroma collection (CHROMA_COLLECTION), so nothing already indexed has to be rebuilt.
Repositories added from the dashboard are stored in SQLite, and each one gets its **own** Chroma
collection. Chunk ids, file deletions and the commit log therefore never mix repositories.

Private repositories are read with GITHUB_TOKEN from .env. Tokens are never accepted over the API
or stored in the database.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from backend.config import Settings, get_settings
from database.db import get_db

# GitHub: owner up to 39 chars (letters, digits, hyphens); repository letters, digits, . _ -
_FULL_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_URL = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+/[^/\s#?]+?)(?:\.git)?/?(?:[#?].*)?$", re.I)
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")


class RepositoryError(ValueError):
    """A repository the user asked for cannot be used (bad name, not found, no access)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RepoTarget:
    full_name: str
    branch: str
    collection: str
    primary: bool = False
    private: bool = False
    local_path: str | None = None  # a Git repository already on this machine (named "local/<folder>")

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0]

    @property
    def repo(self) -> str:
        return self.full_name.split("/", 1)[1]

    @property
    def is_local(self) -> bool:
        return self.local_path is not None

    @property
    def web_url(self) -> str | None:
        return None if self.is_local else f"https://github.com/{self.full_name}"


def repo_path(target: RepoTarget, settings: Settings | None = None) -> Path:
    """Where the repository's working copy is on disk (a clone, or the user's own folder for local ones)."""
    settings = settings or get_settings()
    if target.local_path:
        return Path(target.local_path)
    return Path(settings.repo_clone_dir) / f"{target.owner}__{target.repo}"


def parse_repository(text: str) -> str:
    """Accept `owner/repo` or a github.com URL; return `owner/repo` or raise RepositoryError."""
    value = (text or "").strip()
    match = _URL.match(value)
    if match:
        value = match.group(1)
    value = value.removesuffix(".git")
    if not _FULL_NAME.match(value) or value.split("/", 1)[1] in (".", ".."):
        raise RepositoryError("Enter a GitHub repository as owner/name or https://github.com/owner/name")
    return value


def validate_branch(branch: str) -> str:
    if not _BRANCH.match(branch) or ".." in branch or branch.startswith(("-", "/")):
        raise RepositoryError("Invalid branch name")
    return branch


def collection_name(full_name: str, settings: Settings | None = None) -> str:
    """Chroma collection for an added repository: readable, unique and within 63 characters."""
    settings = settings or get_settings()
    slug = re.sub(r"[^a-z0-9]+", "-", full_name.lower()).strip("-")
    digest = hashlib.sha1(full_name.lower().encode()).hexdigest()[:8]
    prefix = re.sub(r"[^A-Za-z0-9_-]", "_", settings.chroma_collection)[:20]
    return f"{prefix}__{slug[: 63 - len(prefix) - 12]}-{digest}"


def primary_target(settings: Settings | None = None) -> RepoTarget:
    settings = settings or get_settings()
    return RepoTarget(settings.repository_full_name, settings.github_branch, settings.chroma_collection, primary=True)


def list_targets(settings: Settings | None = None) -> list[RepoTarget]:
    settings = settings or get_settings()
    primary = primary_target(settings)
    targets = [primary]
    for row in get_db().list_repositories():
        if row["full_name"].lower() != primary.full_name.lower():
            targets.append(RepoTarget(row["full_name"], row["branch"], row["collection"], private=row["private"],
                                      local_path=row.get("local_path")))
    return targets


def find_target(full_name: str | None, settings: Settings | None = None) -> RepoTarget | None:
    """The registered repository with this name (case-insensitive); the primary one for None/empty."""
    if not full_name:
        return primary_target(settings)
    for target in list_targets(settings):
        if target.full_name.lower() == full_name.strip().lower():
            return target
    return None


def get_target(full_name: str | None, settings: Settings | None = None) -> RepoTarget:
    target = find_target(full_name, settings)
    if target is None:
        raise RepositoryError(f"Repository {full_name} has not been added", status=404)
    return target


def lookup_github(full_name: str, token: str) -> dict[str, Any]:
    """Check the repository exists and is readable; return GitHub's repository JSON."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = httpx.get(f"https://api.github.com/repos/{full_name}", headers=headers, timeout=15)
    except httpx.HTTPError as error:
        raise RepositoryError(f"Could not reach GitHub: {type(error).__name__}", status=502) from error
    if response.status_code == 404:
        hint = (
            "the token in .env cannot read it" if token
            else "if it is private, set GITHUB_TOKEN in .env to a token with read access and restart the server"
        )
        raise RepositoryError(f"{full_name} was not found or is not accessible ({hint}).", status=404)
    if response.status_code in (401, 403):
        raise RepositoryError(f"GitHub refused access to {full_name} (HTTP {response.status_code}).", status=403)
    if response.status_code != 200:
        raise RepositoryError(f"GitHub returned HTTP {response.status_code} for {full_name}", status=502)
    return response.json()


def add_repository(text: str, branch: str | None = None, settings: Settings | None = None) -> RepoTarget:
    """Validate with GitHub and register. Indexing is started by the caller."""
    settings = settings or get_settings()
    full_name = parse_repository(text)
    requested = validate_branch(branch.strip()) if branch and branch.strip() else None  # before any network call
    if find_target(full_name, settings) is not None:
        raise RepositoryError(f"{full_name} is already added", status=409)
    info = lookup_github(full_name, settings.github_token)
    canonical = info.get("full_name") or full_name  # GitHub's spelling (case, renames)
    if find_target(canonical, settings) is not None:
        raise RepositoryError(f"{canonical} is already added", status=409)
    chosen = requested or validate_branch(info.get("default_branch") or "main")
    target = RepoTarget(canonical, chosen, collection_name(canonical, settings), private=bool(info.get("private")))
    get_db().add_repository(target.full_name, target.branch, target.collection, target.private)
    return target


def add_local_repository(path_text: str, settings: Settings | None = None) -> RepoTarget:
    """Register a Git repository that is already on this machine. Only when local repositories are enabled."""
    settings = settings or get_settings()
    if not settings.allow_local_repos:
        raise RepositoryError("Local repository paths are disabled on this server (LOCAL_REPOS_ENABLED=false).", status=403)
    path = Path(path_text.strip().strip('"')).expanduser()
    if not path.is_absolute():
        raise RepositoryError("Give the full path of the repository folder, e.g. D:\\code\\my-project")
    path = path.resolve()
    if not path.is_dir():
        raise RepositoryError(f"Folder not found: {path}", status=404)
    if not (path / ".git").exists():
        raise RepositoryError(f"{path} is not a Git repository (no .git folder)")
    from analyzer.repo import RepoAccess  # local import: GitPython is only needed for analysis

    branch = RepoAccess(path).current_branch() or "HEAD"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", path.name).strip("-.") or "repo"
    full_name = f"local/{slug}"
    existing = {t.full_name.lower(): t for t in list_targets(settings)}
    if full_name.lower() in existing:
        if existing[full_name.lower()].local_path == str(path):
            raise RepositoryError(f"{path} is already added as {full_name}", status=409)
        full_name = f"local/{slug}-{hashlib.sha1(str(path).encode()).hexdigest()[:6]}"
    target = RepoTarget(full_name, branch, collection_name(full_name, settings), private=True, local_path=str(path))
    get_db().add_repository(target.full_name, target.branch, target.collection, True, local_path=str(path))
    return target


def remove_repository(full_name: str, settings: Settings | None = None) -> RepoTarget:
    target = get_target(full_name, settings)
    if target.primary:
        raise RepositoryError("The primary repository (set in .env) cannot be removed", status=400)
    get_db().delete_repository(target.full_name)
    return target
