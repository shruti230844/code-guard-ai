"""ChromaDB access (embedded for local dev, HTTP server mode in Podman).

One client per process. The primary repository uses CHROMA_COLLECTION; repositories added
from the dashboard each use their own collection (see backend/repositories.py).
"""

from __future__ import annotations

import threading
from typing import Any

import chromadb

from backend.config import get_settings

_lock = threading.Lock()
_client: Any = None
_collection: Any = None  # primary collection (tests may replace it with set_collection)
_others: dict[str, Any] = {}


def _get_client() -> Any:
    global _client
    if _client is None:
        settings = get_settings()
        if settings.chroma_mode == "http":
            _client = chromadb.HttpClient(host=settings.chroma_host, port=settings.chroma_port)
        else:
            _client = chromadb.PersistentClient(path=str(settings.chroma_path))
    return _client


def _is_primary(name: str | None) -> bool:
    return not name or name == get_settings().chroma_collection


def get_collection(name: str | None = None) -> Any:
    """Return a collection (the primary one by default), creating the client once."""
    global _collection
    if _is_primary(name):
        if _collection is None:
            with _lock:
                if _collection is None:
                    _collection = _get_client().get_or_create_collection(
                        name=get_settings().chroma_collection,
                        metadata={"hnsw:space": "cosine", "description": "Repository code and history"},
                    )
        return _collection
    if name not in _others:
        with _lock:
            if name not in _others:
                _others[name] = _get_client().get_or_create_collection(
                    name=name, metadata={"hnsw:space": "cosine", "description": "Repository code and history"}
                )
    return _others[name]


def delete_collection(name: str) -> None:
    """Drop an added repository's collection. The primary collection is never deleted here."""
    if _is_primary(name):
        raise ValueError("refusing to delete the primary collection")
    with _lock:
        _others.pop(name, None)
        try:
            _get_client().delete_collection(name)
        except Exception:  # already gone
            pass


def set_collection(collection: Any, name: str | None = None) -> None:
    """Swap a collection (tests). Without a name, the primary one; None clears added ones too."""
    global _collection
    if _is_primary(name):
        _collection = collection
        if collection is None:
            _others.clear()
    elif collection is None:
        _others.pop(name, None)
    else:
        _others[name] = collection


def sanitize_metadata(meta: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Chroma only stores scalars; drop None values."""
    clean: dict[str, str | int | float | bool] = {}
    for key, value in meta.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            clean[key] = value
        else:
            clean[key] = str(value)
    return clean
