"""High-level question answering used by the API: cache → LangGraph → log timings.

`astream_answer` yields Server-Sent-Event payloads:
  {"type": "status",   "stage": ..., "intent": ...}
  {"type": "evidence", "evidence": [...]}
  {"type": "token",    "text": "..."}
  {"type": "done",     "answer": ..., "evidence": [...], "timings": {...}, ...}
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from backend.repositories import RepoTarget, get_target
from database.db import get_db
from rag.cache import get_cache, make_key
from rag.graph import classify_question, get_graph
from rag.hybrid_v2 import get_searcher
from rag.llm import langfuse_callbacks, model_name
from rag.timing import StageTimer

logger = logging.getLogger(__name__)


def _index_version(target: RepoTarget) -> str:
    state = get_db().get_repo_state(target.full_name)
    return (state or {}).get("last_indexed_sha") or "unindexed"


def _cache_key(question: str, history: str, target: RepoTarget) -> str:
    parts = [question.strip().lower(), history.strip().lower(), _index_version(target), model_name()]
    if not target.primary:  # primary keys unchanged, so existing cached answers stay valid
        parts.append(target.full_name.lower())
    return make_key("answer", *parts)


def _graph_input(question: str, history: str, target: RepoTarget) -> dict[str, Any]:
    payload: dict[str, Any] = {"question": question, "history": history}
    if not target.primary:
        payload.update(repository=target.full_name, collection=target.collection)
    return payload


def _searcher_for(target: RepoTarget):
    return get_searcher(None if target.primary else target.collection)


def _finish(
    question: str,
    result: dict[str, Any],
    timer: StageTimer,
    cache_hit: bool,
    target: RepoTarget,
) -> dict[str, Any]:
    timings = {**result.get("timings", {}), **timer.finish()}
    citations = result.get("citations") or {}
    payload = {
        "question": question,
        "repository": target.full_name,
        "answer": result.get("answer", ""),
        "intent": result.get("intent"),
        "evidence": result.get("evidence", []),
        "citations": citations,
        "confidence": "low" if citations and not citations.get("valid") else "normal",
        "prompt_version": result.get("prompt_version"),
        # the model that answered (set by generate, kept in cached answers); configured model otherwise
        "model": result.get("model") or model_name(),
        "cache_hit": cache_hit,
        "timings": timings,
    }
    try:
        payload["query_id"] = get_db().log_query(
            question,
            payload["intent"],
            payload["model"],
            payload["prompt_version"],
            cache_hit,
            len(payload["evidence"]),
            citations.get("valid") if citations else None,
            timings,
        )
    except Exception as error:  # logging must never break answering
        logger.warning("Could not log query: %s", error)
    return payload


async def answer_question(
    question: str, history: str = "", use_cache: bool = True, repository: str | None = None
) -> dict[str, Any]:
    target = get_target(repository)
    timer = StageTimer()
    question = question.strip()
    cache = get_cache()
    key = _cache_key(question, history, target)
    if use_cache:
        with timer.stage("cache_lookup_ms"):
            cached = cache.get_json(key)
        if cached:
            return _finish(question, cached, timer, cache_hit=True, target=target)

    result = await get_graph().ainvoke(
        _graph_input(question, history, target), config={"callbacks": langfuse_callbacks()}
    )
    result = dict(result)
    result.pop("retrieved", None)
    result["timings"] = {
        **result.get("timings", {}),
        "embedding_cache_hit": float(_searcher_for(target).last_embedding_cache_hit),
    }
    if result.get("evidence") and result.get("prompt_version") != "none":
        cache.set_json(key, result)
    return _finish(question, result, timer, cache_hit=False, target=target)


async def astream_answer(
    question: str, history: str = "", use_cache: bool = True, repository: str | None = None
) -> AsyncIterator[dict[str, Any]]:
    target = get_target(repository)
    timer = StageTimer()
    question = question.strip()
    cache = get_cache()
    key = _cache_key(question, history, target)

    if use_cache:
        with timer.stage("cache_lookup_ms"):
            cached = cache.get_json(key)
        if cached:
            timer.mark("ttft_ms")
            yield {"type": "status", "stage": "cache_hit", "intent": cached.get("intent")}
            yield {"type": "evidence", "evidence": cached.get("evidence", [])}
            yield {"type": "token", "text": cached.get("answer", "")}
            yield {"type": "done", **_finish(question, cached, timer, cache_hit=True, target=target)}
            return

    yield {"type": "status", "stage": "retrieving", "intent": classify_question(question)}
    final: dict[str, Any] = {}
    async for mode, chunk in get_graph().astream(
        _graph_input(question, history, target),
        config={"callbacks": langfuse_callbacks()},
        stream_mode=["updates", "messages"],
    ):
        if mode == "messages":
            message, meta = chunk
            if meta.get("langgraph_node") == "generate":
                text = getattr(message, "content", "") or ""
                if text:
                    timer.mark("ttft_ms")
                    yield {"type": "token", "text": text}
            continue
        for node, update in chunk.items():
            if not update:
                continue
            for field, value in update.items():
                if field in ("retrieved", "timings"):
                    final.setdefault(field, [] if field == "retrieved" else {})
                    if field == "retrieved":
                        final[field].extend(value)
                    else:
                        final[field].update(value)
                else:
                    final[field] = value
            if node == "rank":
                yield {"type": "evidence", "evidence": update.get("evidence", [])}
                yield {"type": "status", "stage": "generating"}
            if node == "no_evidence":
                timer.mark("ttft_ms")
                yield {"type": "token", "text": update.get("answer", "")}

    final.pop("retrieved", None)
    final["timings"] = {
        **final.get("timings", {}),
        "embedding_cache_hit": float(_searcher_for(target).last_embedding_cache_hit),
    }
    if final.get("evidence") and final.get("prompt_version") != "none":
        cache.set_json(key, final)
    yield {"type": "done", **_finish(question, final, timer, cache_hit=False, target=target)}
