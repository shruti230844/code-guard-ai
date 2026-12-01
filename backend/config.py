"""Central configuration for v2, read from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """All runtime settings. Every field is documented in .env.example."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- general -----------------------------------------------------------
    app_env: str = "development"  # development | production
    log_level: str = "INFO"
    data_dir: Path = PROJECT_ROOT / "data"
    cors_origins: str = ""  # comma-separated; empty = same-origin only

    # --- target repository ------------------------------------------------
    github_owner: str = "pallets"
    github_repo: str = "itsdangerous"
    github_branch: str = "main"
    github_token: str = ""
    github_api_enabled: bool = True  # fetch PRs/issues via the GitHub REST API
    # Local clone used for incremental indexing (created if missing).
    repo_clone_dir: Path = PROJECT_ROOT / "data" / "repos"

    # --- CodeGuard AI: impact analysis -------------------------------------
    # Analyse Git repositories that already exist on this machine (by path). Unset = on in development,
    # off in production (a public server must not read arbitrary folders).
    local_repos_enabled: bool | None = None
    # Run a repository's own tests in a throwaway Podman container (no network, CPU/memory/time limits).
    # Unset = on in development, off in production. Needs `podman` on PATH.
    test_sandbox_enabled: bool | None = None
    test_sandbox_image: str = "docker.io/library/python:3.12.9-slim"
    test_sandbox_timeout_seconds: int = 300
    analysis_max_depth: int = 6

    # --- vector store -----------------------------------------------------
    chroma_mode: str = "persistent"  # persistent | http
    chroma_path: Path = PROJECT_ROOT / "data" / "chroma"
    chroma_host: str = "localhost"
    chroma_port: int = 8000
    chroma_collection: str = "repository_history"

    # --- models -----------------------------------------------------------
    llm_provider: str = "ollama"  # ollama | openai_compatible
    llm_fallback_provider: str = ""  # optional second provider
    llm_temperature: float = 0.1
    llm_max_tokens: int = 800  # 400 cut off a cited answer mid-sentence (C10 in the AI-judge rating)
    llm_timeout_seconds: float = 45.0

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:1b"
    ollama_keep_alive: str = "30m"
    ollama_num_ctx: int = 4096

    openai_base_url: str = "https://api.groq.com/openai/v1"
    openai_api_key: str = ""
    openai_model: str = "llama-3.1-8b-instant"

    embedding_model: str = "nomic-embed-text"
    embedding_timeout_seconds: float = 30.0

    # --- retrieval --------------------------------------------------------
    top_k: int = 6
    max_context_chars: int = 9000
    # Bug questions need more of the code: the evaluation showed the right file but the wrong part of it
    # being retrieved with 6 slots (evaluation/results/eval_v2_20261128T212400Z.json, B04-B16).
    bug_top_k: int = 10
    bug_max_context_chars: int = 16000
    rrf_k: int = 60
    semantic_weight: float = 3.0
    keyword_weight: float = 1.0

    # --- cache ------------------------------------------------------------
    redis_url: str = ""  # empty = in-process cache only
    warmup_on_start: bool = True
    cache_ttl_seconds: int = 3600

    # --- security ---------------------------------------------------------
    auth_required: bool = False  # set true on the live server
    jwt_secret: str = Field(default="dev-only-insecure-jwt-secret-change-me", min_length=32)
    jwt_access_minutes: int = 30
    jwt_refresh_days: int = 7
    allow_registration: bool = True  # set false on the live server after creating accounts
    admin_username: str = ""
    admin_password: str = ""
    github_webhook_secret: str = ""
    ci_webhook_secret: str = ""
    login_rate_limit_per_minute: int = 10

    # --- observability (optional) ----------------------------------------
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @field_validator("jwt_secret", mode="before")
    @classmethod
    def _default_secret(cls, value: str | None) -> str:
        return value or "dev-only-insecure-jwt-secret-change-me"

    @property
    def sqlite_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def repository_full_name(self) -> str:
        return f"{self.github_owner}/{self.github_repo}"

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def allow_local_repos(self) -> bool:
        return (not self.is_production) if self.local_repos_enabled is None else self.local_repos_enabled

    @property
    def allow_test_sandbox(self) -> bool:
        return (not self.is_production) if self.test_sandbox_enabled is None else self.test_sandbox_enabled


@lru_cache
def get_settings() -> Settings:
    return Settings()
