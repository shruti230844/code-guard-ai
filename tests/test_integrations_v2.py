"""GitHub API client, embeddings client, LLM provider switch and Redis cache (no network)."""

import json

import fakeredis
import httpx
import pytest

from backend.config import get_settings
from ingestion.github_v2 import GitHubAPI
from rag import embeddings, llm
from rag.cache import Cache, make_key


def github_transport(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/repos/acme/app/issues" and request.url.params.get("page") != "2":
        return httpx.Response(
            200,
            json=[
                {"number": 8, "pull_request": {}, "title": "Use bcrypt"},
                {"number": 7, "title": "Login timeout", "state": "open", "body": "Fails after bcrypt", "comments": 1,
                 "user": {"login": "asha"}, "labels": [{"name": "bug"}], "html_url": "https://github.com/acme/app/issues/7"},
            ],
            headers={"link": '<https://api.github.com/repos/acme/app/issues?page=2>; rel="next"'},
        )
    if path == "/repos/acme/app/issues":
        return httpx.Response(200, json=[])
    if path == "/repos/acme/app/pulls/8":
        return httpx.Response(200, json={"number": 8, "title": "Use bcrypt", "body": "Fixes #7", "state": "closed",
                                         "merged_at": "2026-01-02", "user": {"login": "ravi"}, "merge_commit_sha": "abc",
                                         "html_url": "https://github.com/acme/app/pull/8", "base": {"ref": "main"}, "head": {"ref": "bcrypt"}})
    if path == "/repos/acme/app/pulls/8/files":
        return httpx.Response(200, json=[{"filename": "auth.py"}])
    if path == "/repos/acme/app/issues/7/comments":
        return httpx.Response(200, json=[{"user": {"login": "ravi"}, "body": "Reproduced"}])
    if path == "/repos/acme/app/issues/7":
        return httpx.Response(200, json={"number": 7, "title": "Login timeout", "state": "open", "comments": 0})
    return httpx.Response(404, json={})


def test_github_pr_and_issue_chunks():
    api = GitHubAPI("acme", "app", client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(github_transport)))
    chunks = api.recent_pr_issue_chunks()
    by_type = {c.metadata["source_type"]: c for c in chunks}
    pr = by_type["github_pull_request"]
    assert pr.metadata["number"] == 8 and pr.metadata["state"] == "merged"
    assert pr.metadata["linked_issues"] == "7" and "auth.py" in pr.text
    issue = by_type["github_issue"]
    assert "Reproduced" in issue.text and issue.metadata["labels"] == "bug"
    assert api.item_chunk(7).id == "issue:acme/app:7"


def test_github_rate_limit_waits_then_retries(monkeypatch):
    calls = {"n": 0}

    def transport(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "0"})
        return httpx.Response(200, json=[])

    slept = []
    monkeypatch.setattr("ingestion.github_v2.time.sleep", slept.append)
    api = GitHubAPI("acme", "app", client=httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(transport)))
    assert api.paginate("/repos/acme/app/issues") == []
    assert slept and calls["n"] == 2


def test_embeddings_batch_and_query_cache(monkeypatch):
    seen = []

    def transport(request):
        body = json.loads(request.content)
        seen.append(body["input"])
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]] * len(body["input"])})

    monkeypatch.setattr(embeddings, "_client", httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(transport)))
    assert len(embeddings.embed_texts(["a"] * 40, batch_size=32)) == 40
    assert [len(batch) for batch in seen] == [32, 8]
    vec, hit = embeddings.embed_query("Why?")
    vec2, hit2 = embeddings.embed_query("why?")
    assert not hit and hit2 and vec == vec2
    monkeypatch.setattr(embeddings, "_client", None)


def test_llm_provider_switch(monkeypatch):
    model = llm.get_chat_model()
    assert type(model).__name__ == "ChatOllama"
    assert llm.model_name() == "ollama/llama3.2:1b"
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        llm.get_chat_model()  # key missing → clear error, not a silent failure
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "ollama")
    get_settings.cache_clear()
    with_fallback = llm.get_chat_model()
    assert type(with_fallback).__name__ == "RunnableWithFallbacks"
    assert llm.model_name().endswith("/llama-3.1-8b-instant")


def test_chat_model_candidates_are_labelled_in_fallback_order(monkeypatch):
    assert [label for label, _ in llm.chat_model_candidates()] == ["ollama/llama3.2:1b"]
    monkeypatch.setenv("LLM_PROVIDER", "openai_compatible")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "ollama")
    get_settings.cache_clear()
    candidates = llm.chat_model_candidates()
    assert [label for label, _ in candidates] == ["api.openai.com/gpt-4.1-mini", "ollama/llama3.2:1b"]
    assert [type(model).__name__ for _, model in candidates] == ["ChatOpenAI", "ChatOllama"]
    fake = object()
    llm.set_chat_model(fake)  # an injected model (tests, benchmarks) is the only candidate
    assert [model for _, model in llm.chat_model_candidates()] == [fake]


def test_redis_cache_roundtrip():
    cache = Cache(client=fakeredis.FakeRedis())
    key = make_key("answer", "q", "sha1")
    assert cache.backend_name == "redis" and cache.get_json(key) is None
    cache.set_json(key, {"answer": "x"}, ttl=60)
    assert cache.get_json(key) == {"answer": "x"} and cache.ping()
    assert make_key("answer", "q", "sha2") != key  # new commit → new key
