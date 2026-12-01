"""v2 hybrid retrieval: Chroma dense + BM25S lexical + weighted RRF, with source filters.

Latency improvements over v1's rag/hybrid_retriever.py (kept for comparison):
* the BM25 index is built once and reused until the knowledge base changes
  (v1 rebuilt it on every question);
* the dense query asks only for the top candidates (v1 asked for every chunk);
* the query embedding is cached;
* the Chroma client is created once.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from typing import Any

import bm25s

from rag.hybrid_retriever import reciprocal_rank_fusion


class HybridSearcher:
    def __init__(
        self,
        collection: Any,
        embed_fn: Callable[[str], tuple[list[float], bool]],
        rrf_k: int = 60,
        semantic_weight: float = 3.0,
        keyword_weight: float = 1.0,
    ):
        self.collection = collection
        self.embed_fn = embed_fn
        self.rrf_k = rrf_k
        self.semantic_weight = semantic_weight
        self.keyword_weight = keyword_weight
        self._lock = threading.Lock()
        self._version: int | None = None
        self._ids: list[str] = []
        self._docs: list[str] = []
        self._metas: list[dict[str, Any]] = []
        self._bm25: bm25s.BM25 | None = None
        self.last_embedding_cache_hit = False

    # ----------------------------------------------------------- corpus cache
    def invalidate(self) -> None:
        with self._lock:
            self._version = None

    def _ensure_corpus(self) -> None:
        count = self.collection.count()
        if self._version == count and self._bm25 is not None:
            return
        with self._lock:
            if self._version == count and self._bm25 is not None:
                return
            records = self.collection.get(include=["documents", "metadatas"])
            self._ids = list(records.get("ids") or [])
            self._docs = [d or "" for d in (records.get("documents") or [])]
            self._metas = [m or {} for m in (records.get("metadatas") or [])]
            if self._docs:
                bm25 = bm25s.BM25()
                bm25.index(bm25s.tokenize(self._docs, stopwords="en", show_progress=False), show_progress=False)
                self._bm25 = bm25
            else:
                self._bm25 = None
            self._version = count

    # ----------------------------------------------------------------- search
    def keyword_search(self, question: str, limit: int, allowed: set[str] | None) -> list[str]:
        if self._bm25 is None or not self._ids:
            return []
        k = min(len(self._ids), max(limit * 8, limit))
        tokens = bm25s.tokenize(question, stopwords="en", show_progress=False)
        indices, scores = self._bm25.retrieve(tokens, k=k, sorted=True, show_progress=False)
        result = []
        for index, score in zip(indices[0], scores[0], strict=False):
            if float(score) <= 0:
                continue
            meta = self._metas[int(index)]
            if allowed and meta.get("source_type") not in allowed:
                continue
            result.append(self._ids[int(index)])
            if len(result) >= limit * 2:
                break
        return result

    def semantic_search(
        self, question: str, limit: int, allowed: set[str] | None
    ) -> tuple[list[str], dict[str, float]]:
        vector, hit = self.embed_fn(question)
        self.last_embedding_cache_hit = hit
        n = min(len(self._ids), max(limit * 4, limit))
        if n == 0:
            return [], {}
        kwargs: dict[str, Any] = {"query_embeddings": [vector], "n_results": n, "include": ["distances"]}
        if allowed:
            kwargs["where"] = {"source_type": {"$in": sorted(allowed)}}
        result = self.collection.query(**kwargs)
        ids = list(result["ids"][0])
        return ids, dict(zip(ids, result["distances"][0], strict=False))

    def search(
        self, question: str, top_k: int = 6, source_types: Iterable[str] | None = None
    ) -> list[dict[str, Any]]:
        if not question or not question.strip():
            return []
        self._ensure_corpus()
        if not self._ids:
            return []
        allowed = set(source_types) if source_types else None
        keyword_ids = self.keyword_search(question, top_k, allowed)
        semantic_ids, distances = self.semantic_search(question, top_k, allowed)
        ranked, scores, sem_ranks, kw_ranks = reciprocal_rank_fusion(
            semantic_ids,
            keyword_ids,
            rrf_k=self.rrf_k,
            semantic_weight=self.semantic_weight,
            keyword_weight=self.keyword_weight,
        )
        position = {cid: i for i, cid in enumerate(self._ids)}
        results = []
        for rank, chunk_id in enumerate(ranked[: max(1, top_k)], start=1):
            i = position.get(chunk_id)
            if i is None:
                continue
            results.append(
                {
                    "rank": rank,
                    "chunk_id": chunk_id,
                    "distance": distances.get(chunk_id),
                    "metadata": self._metas[i],
                    "text": self._docs[i],
                    "hybrid_score": scores[chunk_id],
                    "semantic_rank": sem_ranks.get(chunk_id),
                    "keyword_rank": kw_ranks.get(chunk_id),
                }
            )
        return results


_searcher: HybridSearcher | None = None  # primary repository
_others: dict[str, HybridSearcher] = {}  # one per added repository's collection


def _is_primary(collection_name: str | None) -> bool:
    from backend.config import get_settings

    return not collection_name or collection_name == get_settings().chroma_collection


def get_searcher(collection_name: str | None = None) -> HybridSearcher:
    """The searcher for a collection (primary by default); each keeps its own BM25 index."""
    global _searcher
    primary = _is_primary(collection_name)
    if (_searcher if primary else _others.get(collection_name)) is None:
        from backend.config import get_settings
        from rag.embeddings import embed_query
        from rag.store import get_collection

        s = get_settings()
        searcher = HybridSearcher(
            get_collection(None if primary else collection_name), embed_query, s.rrf_k, s.semantic_weight, s.keyword_weight
        )
        if primary:
            _searcher = searcher
        else:
            _others[collection_name] = searcher
    return _searcher if primary else _others[collection_name]


def set_searcher(searcher: HybridSearcher | None, collection_name: str | None = None) -> None:
    """Swap a searcher (tests). Primary by default; None for the primary clears all of them."""
    global _searcher
    if _is_primary(collection_name):
        _searcher = searcher
        if searcher is None:
            _others.clear()
    elif searcher is None:
        _others.pop(collection_name, None)
    else:
        _others[collection_name] = searcher
