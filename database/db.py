"""SQLite persistence for v2: users, index state, webhook dedup, jobs, query logs.

SQLite is deliberate: one small server, no extra container. The schema is
created on startup and kept intentionally simple (see docs/ARCHITECTURE.md).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'developer',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repo_state (
    repository TEXT PRIMARY KEY,
    branch TEXT NOT NULL,
    last_indexed_sha TEXT,
    last_indexed_at TEXT,
    chunk_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    delivery_id TEXT PRIMARY KEY,
    event TEXT NOT NULL,
    received_at TEXT NOT NULL,
    job_id INTEGER
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    trigger TEXT NOT NULL,
    status TEXT NOT NULL,
    detail TEXT,
    stats TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS query_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    intent TEXT,
    model TEXT,
    prompt_version TEXT,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    evidence_count INTEGER NOT NULL DEFAULT 0,
    citations_valid INTEGER,
    timings TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repositories (
    full_name TEXT PRIMARY KEY,
    branch TEXT NOT NULL,
    collection TEXT NOT NULL,
    private INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query_log_id INTEGER,
    rating INTEGER NOT NULL,
    comment TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    repository TEXT NOT NULL,
    kind TEXT NOT NULL,              -- change | what-if
    title TEXT NOT NULL,
    base TEXT,
    head TEXT,
    risk_level TEXT,
    risk_score REAL,
    summary TEXT NOT NULL,           -- JSON: counts for the history list
    result TEXT NOT NULL,            -- JSON: the full analysis
    duration_ms REAL NOT NULL,
    created_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS analyses_repo_time ON analyses (repository, created_at);
"""

# columns added after the first release: (table, column, definition)
MIGRATIONS = [("repositories", "local_path", "TEXT")]


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    """Thin, thread-safe wrapper around one SQLite file."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            str(path), check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        for table, column, definition in MIGRATIONS:
            existing = {row[1] for row in self._conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @contextmanager
    def cursor(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
            finally:
                cur.close()

    # ------------------------------------------------------------------ users
    def create_user(self, username: str, password_hash: str, role: str = "developer") -> int:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
                (username, password_hash, role, utcnow()),
            )
            return int(cur.lastrowid)

    def get_user(self, username: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            row = cur.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            return dict(row) if row else None

    def count_users(self) -> int:
        with self.cursor() as cur:
            return int(cur.execute("SELECT COUNT(*) FROM users").fetchone()[0])

    # ------------------------------------------------------------- repo state
    def get_repo_state(self, repository: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            row = cur.execute(
                "SELECT * FROM repo_state WHERE repository = ?", (repository,)
            ).fetchone()
            return dict(row) if row else None

    def set_repo_state(
        self, repository: str, branch: str, sha: str, chunk_count: int
    ) -> None:
        with self.cursor() as cur:
            cur.execute(
                """INSERT INTO repo_state (repository, branch, last_indexed_sha, last_indexed_at, chunk_count)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(repository) DO UPDATE SET branch=excluded.branch,
                     last_indexed_sha=excluded.last_indexed_sha,
                     last_indexed_at=excluded.last_indexed_at,
                     chunk_count=excluded.chunk_count""",
                (repository, branch, sha, utcnow(), chunk_count),
            )

    # ------------------------------------------- added repositories (multi-repo)
    def add_repository(
        self, full_name: str, branch: str, collection: str, private: bool, local_path: str | None = None
    ) -> None:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO repositories (full_name, branch, collection, private, added_at, local_path)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (full_name, branch, collection, int(private), utcnow(), local_path),
            )

    # ------------------------------------------------------- impact analyses
    def save_analysis(self, record: dict[str, Any]) -> None:
        with self.cursor() as cur:
            cur.execute(
                """INSERT INTO analyses (id, repository, kind, title, base, head, risk_level, risk_score,
                     summary, result, duration_ms, created_by, created_at)
                   VALUES (:id, :repository, :kind, :title, :base, :head, :risk_level, :risk_score,
                     :summary, :result, :duration_ms, :created_by, :created_at)""",
                {**record, "summary": json.dumps(record["summary"]), "result": json.dumps(record["result"]),
                 "created_at": record.get("created_at") or utcnow()},
            )

    def get_analysis(self, analysis_id: str) -> dict[str, Any] | None:
        with self.cursor() as cur:
            row = cur.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if not row:
            return None
        return {**dict(row), "summary": json.loads(row["summary"]), "result": json.loads(row["result"])}

    def list_analyses(self, repository: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = "SELECT id, repository, kind, title, base, head, risk_level, risk_score, summary, duration_ms, created_by, created_at FROM analyses"
        args: list[Any] = []
        if repository:
            sql += " WHERE repository = ?"
            args.append(repository)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        args.append(limit)
        with self.cursor() as cur:
            rows = cur.execute(sql, args).fetchall()
        return [{**dict(r), "summary": json.loads(r["summary"])} for r in rows]

    def update_analysis_result(self, analysis_id: str, result: dict[str, Any]) -> None:
        with self.cursor() as cur:
            cur.execute("UPDATE analyses SET result = ? WHERE id = ?", (json.dumps(result), analysis_id))

    def delete_analysis(self, analysis_id: str) -> bool:
        with self.cursor() as cur:
            cur.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
            return cur.rowcount > 0

    def list_repositories(self) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            rows = cur.execute("SELECT * FROM repositories ORDER BY added_at, full_name").fetchall()
        return [{**dict(row), "private": bool(row["private"])} for row in rows]

    def delete_repository(self, full_name: str) -> None:
        with self.cursor() as cur:
            cur.execute("DELETE FROM repositories WHERE full_name = ?", (full_name,))
            cur.execute("DELETE FROM repo_state WHERE repository = ?", (full_name,))

    # ------------------------------------------------------ webhook dedup
    def register_delivery(self, delivery_id: str, event: str) -> bool:
        """Return True if this delivery is new, False if it was seen before."""
        with self.cursor() as cur:
            try:
                cur.execute(
                    "INSERT INTO webhook_deliveries (delivery_id, event, received_at) VALUES (?, ?, ?)",
                    (delivery_id, event, utcnow()),
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def link_delivery_job(self, delivery_id: str, job_id: int) -> None:
        with self.cursor() as cur:
            cur.execute(
                "UPDATE webhook_deliveries SET job_id = ? WHERE delivery_id = ?",
                (job_id, delivery_id),
            )

    # ------------------------------------------------------------------ jobs
    def create_job(self, kind: str, trigger: str, detail: dict[str, Any] | None = None) -> int:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO jobs (kind, trigger, status, detail, created_at) VALUES (?, ?, 'queued', ?, ?)",
                (kind, trigger, json.dumps(detail or {}), utcnow()),
            )
            return int(cur.lastrowid)

    def update_job(
        self,
        job_id: int,
        status: str,
        stats: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        now = utcnow()
        with self.cursor() as cur:
            if status == "running":
                cur.execute(
                    "UPDATE jobs SET status = ?, started_at = ? WHERE id = ?",
                    (status, now, job_id),
                )
            else:
                cur.execute(
                    "UPDATE jobs SET status = ?, finished_at = ?, stats = ?, error = ? WHERE id = ?",
                    (status, now, json.dumps(stats or {}), error, job_id),
                )

    def list_jobs(self, limit: int = 20, repository: str | None = None, primary: str | None = None) -> list[dict[str, Any]]:
        """Newest jobs first. With `repository`, only that repository's jobs
        (jobs without a repository in their detail belong to `primary`)."""
        jobs = self._jobs(limit if repository is None else max(limit * 10, 200))
        if repository is not None:
            key = repository.lower()
            jobs = [j for j in jobs if str(j["detail"].get("repository") or primary or "").lower() == key]
        return jobs[:limit]

    def _jobs(self, limit: int) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            rows = cur.execute(
                "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        jobs = []
        for row in rows:
            job = dict(row)
            for key in ("detail", "stats"):
                job[key] = json.loads(job[key]) if job.get(key) else {}
            jobs.append(job)
        return jobs

    # ------------------------------------------------------------ query logs
    def log_query(
        self,
        question: str,
        intent: str | None,
        model: str | None,
        prompt_version: str | None,
        cache_hit: bool,
        evidence_count: int,
        citations_valid: bool | None,
        timings: dict[str, float],
    ) -> int:
        with self.cursor() as cur:
            cur.execute(
                """INSERT INTO query_logs (question, intent, model, prompt_version, cache_hit,
                   evidence_count, citations_valid, timings, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    question[:2000],
                    intent,
                    model,
                    prompt_version,
                    int(cache_hit),
                    evidence_count,
                    None if citations_valid is None else int(citations_valid),
                    json.dumps(timings),
                    utcnow(),
                ),
            )
            return int(cur.lastrowid)

    def recent_timings(self, limit: int = 500) -> list[dict[str, Any]]:
        with self.cursor() as cur:
            rows = cur.execute(
                "SELECT model, cache_hit, intent, timings, created_at FROM query_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {**dict(row), "timings": json.loads(row["timings"])} for row in rows
        ]

    def add_feedback(self, query_log_id: int, rating: int, comment: str | None) -> int:
        with self.cursor() as cur:
            cur.execute(
                "INSERT INTO feedback (query_log_id, rating, comment, created_at) VALUES (?, ?, ?, ?)",
                (query_log_id, rating, comment, utcnow()),
            )
            return int(cur.lastrowid)


_db: Database | None = None
_db_lock = threading.Lock()


def get_db() -> Database:
    """Return the process-wide database (created on first use)."""
    global _db
    if _db is None:
        with _db_lock:
            if _db is None:
                from backend.config import get_settings

                _db = Database(get_settings().sqlite_path)
    return _db


def set_db(database: Database | None) -> None:
    """Swap the database (used by tests)."""
    global _db
    _db = database
