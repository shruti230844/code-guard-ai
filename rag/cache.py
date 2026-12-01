"""Cache for embeddings and answers: Redis when configured, otherwise in-process LRU.

Answer cache keys include the repository's last indexed SHA, so a new commit
automatically invalidates old answers.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Any

logger = logging.getLogger(__name__)


def make_key(namespace: str, *parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:32]
    return f"rha:{namespace}:{digest}"


class MemoryCache:
    def __init__(self, max_items: int = 2048):
        self._data: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._max = max_items
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires, value = item
            if expires < time.time():
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: str, value: str, ttl: int) -> None:
        with self._lock:
            self._data[key] = (time.time() + ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def ping(self) -> bool:
        return True


class Cache:
    """JSON cache facade. Falls back to memory if Redis is unreachable."""

    def __init__(self, redis_url: str = "", ttl: int = 3600, client: Any = None):
        self.ttl = ttl
        self.backend_name = "memory"
        self._memory = MemoryCache()
        self._redis = client
        if self._redis is None and redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(
                    redis_url, socket_timeout=0.5, socket_connect_timeout=0.5
                )
                self._redis.ping()
            except Exception as error:  # pragma: no cover - depends on environment
                logger.warning("Redis unavailable (%s); using in-process cache", error)
                self._redis = None
        if self._redis is not None:
            self.backend_name = "redis"

    def get_json(self, key: str) -> Any | None:
        raw: Any = None
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
            except Exception as error:  # pragma: no cover
                logger.warning("Redis get failed: %s", error)
        if raw is None:
            raw = self._memory.get(key)
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl: int | None = None) -> None:
        raw = json.dumps(value)
        ttl = ttl or self.ttl
        if self._redis is not None:
            try:
                self._redis.set(key, raw, ex=ttl)
                return
            except Exception as error:  # pragma: no cover
                logger.warning("Redis set failed: %s", error)
        self._memory.set(key, raw, ttl)

    def ping(self) -> bool:
        if self._redis is None:
            return True
        try:
            return bool(self._redis.ping())
        except Exception:
            return False


_cache: Cache | None = None


def get_cache() -> Cache:
    global _cache
    if _cache is None:
        from backend.config import get_settings

        settings = get_settings()
        _cache = Cache(settings.redis_url, settings.cache_ttl_seconds)
    return _cache


def set_cache(cache: Cache | None) -> None:
    global _cache
    _cache = cache
