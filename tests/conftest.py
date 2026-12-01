"""Shared fixtures: isolated settings, in-memory DB/cache, fake vector store and LLM."""

from __future__ import annotations

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from backend.config import Settings, get_settings
from database.db import Database, set_db
from rag import hybrid_v2, llm, store
from rag.cache import Cache, set_cache
from tests.fakes import fake_embed_query, sample_collection


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Every test gets clean settings, a temp DB and an in-memory cache."""
    # Never read the developer's .env: tests must give the same result on every machine and in CI.
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for key in ("AUTH_REQUIRED", "REDIS_URL", "LLM_PROVIDER", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("JWT_SECRET", "test-secret-value-that-is-long-enough-1234")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "gh-secret")
    monkeypatch.setenv("CI_WEBHOOK_SECRET", "ci-secret")
    monkeypatch.setenv("GITHUB_OWNER", "acme")
    monkeypatch.setenv("GITHUB_REPO", "app")
    get_settings.cache_clear()
    set_db(Database(":memory:"))
    set_cache(Cache())
    yield
    set_db(None)
    set_cache(None)
    hybrid_v2.set_searcher(None)
    store.set_collection(None)
    llm.set_chat_model(None)
    get_settings.cache_clear()


@pytest.fixture
def fake_store():
    collection = sample_collection()
    store.set_collection(collection)
    searcher = hybrid_v2.HybridSearcher(collection, fake_embed_query)
    hybrid_v2.set_searcher(searcher)
    return collection


@pytest.fixture
def fake_llm():
    """A fake chat model that always answers with citations."""

    def make(text: str = "Password hashing moved to bcrypt because md5 was insecure [E1][E2]."):
        model = GenericFakeChatModel(messages=iter([text] * 50))
        llm.set_chat_model(model)
        return model

    return make
