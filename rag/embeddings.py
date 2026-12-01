"""Ollama embeddings with a persistent HTTP client, batching and caching."""

from __future__ import annotations

import httpx

from backend.config import get_settings
from rag.cache import get_cache, make_key

_client: httpx.Client | None = None


def _http() -> httpx.Client:
    global _client
    if _client is None:
        settings = get_settings()
        _client = httpx.Client(
            base_url=settings.ollama_base_url.rstrip("/"),
            timeout=settings.embedding_timeout_seconds,
        )
    return _client


def embed_texts(texts: list[str], batch_size: int = 32) -> list[list[float]]:
    """Embed many texts (used during indexing). Not cached: chunks are hashed instead."""
    settings = get_settings()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        response = _http().post(
            "/api/embed",
            json={"model": settings.embedding_model, "input": batch, "keep_alive": settings.ollama_keep_alive},
        )
        response.raise_for_status()
        vectors.extend(response.json()["embeddings"])
    return vectors


def embed_query(text: str) -> tuple[list[float], bool]:
    """Embed one query, using the cache. Returns (vector, cache_hit)."""
    settings = get_settings()
    cache = get_cache()
    key = make_key("emb", settings.embedding_model, text.strip().lower())
    cached = cache.get_json(key)
    if cached is not None:
        return cached, True
    vector = embed_texts([text])[0]
    cache.set_json(key, vector, ttl=7 * 24 * 3600)
    return vector, False


def warm_up() -> bool:
    """Load the embedding model into memory so the first user query is not slow."""
    try:
        embed_texts(["warm up"])
        return True
    except Exception:
        return False
