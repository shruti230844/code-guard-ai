"""API tests for v2: auth, chat, SSE streaming, webhooks, KB status, latency metrics."""

import json

import pytest
from fastapi.testclient import TestClient

from backend import jobs
from backend.config import get_settings
from backend.main import app
from backend.routes.webhook_routes import sign
from database.db import get_db

client = TestClient(app)


class FakeIndexer:
    calls: list = []

    def incremental_index(self):
        FakeIndexer.calls.append(("incremental",))
        return {"mode": "incremental", "embedded": 1}

    def full_index(self):
        FakeIndexer.calls.append(("full",))
        return {"mode": "full"}

    def refresh_github_item(self, number):
        FakeIndexer.calls.append(("item", number))
        return {"mode": "github_item", "number": number}


@pytest.fixture(autouse=True)
def fake_indexer(fake_store):
    FakeIndexer.calls = []
    jobs.indexer_factory = FakeIndexer
    yield
    jobs.indexer_factory = None


def push_payload(repo="acme/app", ref="refs/heads/main"):
    return json.dumps({"ref": ref, "after": "abc", "repository": {"full_name": repo}}).encode()


def gh_headers(body, event="push", delivery="d-1", secret="gh-secret"):
    return {
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery,
        "X-Hub-Signature-256": sign(secret, body),
        "Content-Type": "application/json",
    }


# ----------------------------------------------------------------- health
def test_health_and_ready():
    assert client.get("/api/health").json() == {"status": "healthy"}
    ready = client.get("/api/health/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["vector_store"]


# ------------------------------------------------------------------- auth
def test_register_login_refresh_me():
    assert client.post("/api/auth/register", json={"username": "alice", "password": "s3cret-pass"}).json()["role"] == "admin"
    assert client.post("/api/auth/register", json={"username": "alice", "password": "s3cret-pass"}).status_code == 409
    bad = client.post("/api/auth/login", json={"username": "alice", "password": "wrong-pass"})
    assert bad.status_code == 401
    tokens = client.post("/api/auth/login", json={"username": "alice", "password": "s3cret-pass"}).json()
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}).json()
    assert me["username"] == "alice" and me["role"] == "admin"
    refreshed = client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    wrong_kind = client.post("/api/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert wrong_kind.status_code == 401


def test_auth_required_blocks_anonymous(monkeypatch, fake_llm):
    fake_llm()
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    get_settings.cache_clear()
    assert client.post("/api/chat", json={"question": "Why was hashing changed?"}).status_code == 401
    client.post("/api/auth/register", json={"username": "dev1", "password": "password-123"})
    token = client.post("/api/auth/login", json={"username": "dev1", "password": "password-123"}).json()["access_token"]
    ok = client.post("/api/chat", json={"question": "Why was hashing changed?"}, headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200
    assert client.get("/api/health").status_code == 200  # health stays public


def test_login_rate_limit(monkeypatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT_PER_MINUTE", "3")
    get_settings.cache_clear()
    from backend.auth import login_limiter

    login_limiter._hits.clear()
    codes = [
        client.post("/api/auth/login", json={"username": "nobody", "password": "whatever1"}, headers={"x-forwarded-for": "9.9.9.9"}).status_code
        for _ in range(4)
    ]
    assert codes[-1] == 429
    login_limiter._hits.clear()


# ------------------------------------------------------------------- chat
def test_chat_returns_cited_answer_and_timings(fake_llm):
    fake_llm()
    data = client.post("/api/chat", json={"question": "Why was password hashing changed?"}).json()
    assert data["intent"] == "history"
    assert data["evidence"] and data["evidence"][0]["id"] == "E1"
    assert data["citations"]["valid"]
    for key in ("total_ms", "classify_ms", "rank_ms", "generate_ms"):
        assert key in data["timings"]


def test_v1_query_endpoint_keeps_response_shape(fake_llm):
    fake_llm()
    data = client.post("/api/query", json={"question": "How does login work?"}).json()
    assert {"question", "answer", "evidence"} <= set(data)
    assert {"id", "source_type", "file_path", "commit_sha", "github_url", "text"} <= set(data["evidence"][0])
    assert client.post("/api/query", json={"question": "  "}).json()["evidence"] == []


def test_chat_stream_sse(fake_llm):
    fake_llm("bcrypt replaced md5 [E1].")
    with client.stream("POST", "/api/chat/stream", json={"question": "Why was password hashing changed?", "use_cache": False}) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    assert [e["type"] for e in events][-1] == "done"
    assert any(e["type"] == "token" for e in events)
    assert "ttft_ms" in events[-1]["timings"]


def test_feedback_and_latency_metrics(fake_llm):
    fake_llm()
    first = client.post("/api/chat", json={"question": "How does login work?"}).json()
    client.post("/api/chat", json={"question": "How does login work?"})  # cached
    assert client.post("/api/feedback", json={"query_id": first["query_id"], "rating": 1}).status_code == 200
    metrics = client.get("/api/metrics/latency").json()
    assert metrics["samples"] == 2
    assert metrics["groups"]["cached"]["total_ms"]["count"] == 1
    assert metrics["groups"]["uncached"]["total_ms"]["count"] == 1


# --------------------------------------------------------------- webhooks
def test_github_webhook_rejects_bad_signature():
    body = push_payload()
    headers = gh_headers(body)
    headers["X-Hub-Signature-256"] = "sha256=" + "0" * 64
    assert client.post("/api/webhooks/github", content=body, headers=headers).status_code == 401
    assert FakeIndexer.calls == []


def test_github_push_queues_incremental_and_dedups():
    body = push_payload()
    first = client.post("/api/webhooks/github", content=body, headers=gh_headers(body, delivery="same-id"))
    assert first.status_code == 202 and first.json()["status"] == "queued"
    second = client.post("/api/webhooks/github", content=body, headers=gh_headers(body, delivery="same-id"))
    assert second.json()["status"] == "duplicate"
    assert FakeIndexer.calls == [("incremental",)]
    job = get_db().list_jobs(1)[0]
    assert job["status"] == "succeeded" and job["trigger"] == "github_push"


def test_github_webhook_ignores_other_repos_branches_and_ping():
    body = push_payload(repo="someone/else")
    assert client.post("/api/webhooks/github", content=body, headers=gh_headers(body, delivery="a")).json()["status"] == "ignored"
    body = push_payload(ref="refs/heads/feature")
    assert client.post("/api/webhooks/github", content=body, headers=gh_headers(body, delivery="b")).json()["status"] == "ignored"
    body = b"{}"
    assert client.post("/api/webhooks/github", content=body, headers=gh_headers(body, event="ping", delivery="c")).json()["status"] == "pong"
    assert FakeIndexer.calls == []


def test_issue_and_pr_events_refresh_one_item():
    body = json.dumps({"action": "opened", "issue": {"number": 7}, "repository": {"full_name": "acme/app"}}).encode()
    client.post("/api/webhooks/github", content=body, headers=gh_headers(body, event="issues", delivery="i1"))
    body = json.dumps({"action": "closed", "pull_request": {"number": 8, "merged": True}, "repository": {"full_name": "acme/app"}}).encode()
    client.post("/api/webhooks/github", content=body, headers=gh_headers(body, event="pull_request", delivery="p1"))
    assert FakeIndexer.calls == [("item", 7), ("item", 8)]


def test_ci_webhook():
    body = json.dumps({"repository": "acme/app", "sha": "abc", "event": "push"}).encode()
    headers = {"X-Signature-256": sign("ci-secret", body), "X-Delivery-Id": "run-1-1"}
    assert client.post("/api/webhooks/ci", content=body, headers=headers).json()["status"] == "queued"
    assert client.post("/api/webhooks/ci", content=body, headers=headers).json()["status"] == "duplicate"
    headers["X-Signature-256"] = sign("wrong", body)
    assert client.post("/api/webhooks/ci", content=body, headers={**headers, "X-Delivery-Id": "run-2"}).status_code == 401


def test_webhook_without_secret_configured(monkeypatch):
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "")
    get_settings.cache_clear()
    body = push_payload()
    assert client.post("/api/webhooks/github", content=body, headers=gh_headers(body)).status_code == 503


# --------------------------------------------------------------- KB / UI
def test_kb_status_reindex_and_commits():
    queued = client.post("/api/kb/reindex?mode=full").json()
    assert queued["kind"] == "full" and FakeIndexer.calls == [("full",)]
    status = client.get("/api/kb/status").json()
    assert status["repository"] == "acme/app" and status["jobs"][0]["status"] == "succeeded"
    commits = client.get("/api/commits").json()["commits"]
    assert commits[0]["short_sha"] == "abc1234d" and commits[0]["files"] == ["auth.py"]


def test_v2_dashboard_page_served():
    response = client.get("/app")
    assert response.status_code == 200 and "Repository History Assistant" in response.text
