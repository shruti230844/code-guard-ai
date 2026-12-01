"""Tests for v2 retrieval, evidence, LangGraph flow and pipeline."""

import asyncio

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

from rag.evidence import Evidence, build_url, check_citations, from_retrieved
from rag.graph import classify_question, get_graph, pack_evidence
from rag.hybrid_v2 import get_searcher
from rag.lc_retriever import RepositoryRetriever
from rag.pipeline import answer_question, astream_answer
from rag.timing import percentile, summarize


def test_classifier_routes_intents():
    assert classify_question("Why was the login function changed?") == "history"
    assert classify_question("What caused the timeout error on login?") == "bug"
    assert classify_question("Which pull request touched auth?") == "pr_issue"
    assert classify_question("How do I install this project?") == "docs"
    assert classify_question("How does login validate the user?") == "code"


def test_hybrid_search_filters_by_source_type(fake_store):
    results = get_searcher().search("bcrypt password hashing", top_k=3, source_types=["commit"])
    assert results
    assert all(r["metadata"]["source_type"] == "commit" for r in results)


def test_bm25_index_is_reused_until_kb_changes(fake_store):
    searcher = get_searcher()
    searcher.search("login", top_k=2)
    first_index = searcher._bm25
    searcher.search("bcrypt", top_k=2)
    assert searcher._bm25 is first_index  # not rebuilt per query (v1 rebuilt it)
    fake_store.upsert(ids=["x"], documents=["new chunk"], metadatas=[{"source_type": "code"}])
    searcher.search("bcrypt", top_k=2)
    assert searcher._bm25 is not first_index


def test_langchain_retriever_returns_documents_with_metadata(fake_store):
    docs = RepositoryRetriever(top_k=2, source_types=["code"]).invoke("login password")
    assert docs and docs[0].metadata["source_type"] == "code"
    assert "chunk_id" in docs[0].metadata


def test_evidence_urls_have_line_anchors():
    url = build_url(
        {"source_type": "code", "file_path": "auth.py", "start_line": 10, "end_line": 12},
        "acme/app",
    )
    assert url == "https://github.com/acme/app/blob/main/auth.py#L10-L12"
    commit = build_url({"source_type": "commit", "commit_sha": "abc"}, "acme/app")
    assert commit == "https://github.com/acme/app/commit/abc"
    assert build_url({"source_type": "code"}, "/home/user/repo") is None


def test_from_retrieved_cleans_v1_none_strings():
    e = from_retrieved({"chunk_id": "1", "metadata": {"source_type": "code", "file_path": "None"}}, 1)
    assert e.file_path is None and e.id == "E1"


def test_citation_check():
    ev = [Evidence(id="E1", chunk_id="a", source_type="code"), Evidence(id="E2", chunk_id="b", source_type="commit")]
    assert check_citations("Uses bcrypt [E1][E2].", ev)["valid"]
    bad = check_citations("Uses bcrypt [E9].", ev)
    assert not bad["valid"] and bad["invalid"] == ["E9"]
    assert not check_citations("Uses bcrypt.", ev)["valid"]
    assert check_citations("The indexed evidence is insufficient.", ev)["valid"]


def test_pack_evidence_keeps_branch_diversity_and_budget():
    retrieved = [
        {"chunk_id": f"c{i}", "hybrid_score": 1 - i / 10, "branch": "code", "metadata": {"source_type": "code"}, "text": "x" * 500}
        for i in range(5)
    ] + [{"chunk_id": "h1", "hybrid_score": 0.01, "branch": "history", "metadata": {"source_type": "commit"}, "text": "y"}]
    packed = pack_evidence(retrieved, ["code", "history"], top_k=3, max_chars=10_000)
    assert [e.chunk_id for e in packed][:2] == ["c0", "h1"]
    tight = pack_evidence(retrieved, ["code"], top_k=5, max_chars=900)
    assert sum(len(e.text) for e in tight) <= 900 + 4


def test_graph_runs_only_needed_retrievers(fake_store, fake_llm):
    fake_llm()
    result = asyncio.run(get_graph().ainvoke({"question": "Why was password hashing changed?", "history": ""}))
    assert result["intent"] == "history"
    timing_keys = set(result["timings"])
    assert "retrieve_history_ms" in timing_keys and "retrieve_pr_issue_ms" in timing_keys
    assert result["citations"]["valid"]
    assert result["prompt_version"].endswith("history_v1")


def test_graph_code_question_skips_history(fake_store, fake_llm):
    fake_llm("login checks the password [E1].")
    result = asyncio.run(get_graph().ainvoke({"question": "How does login validate the user?", "history": ""}))
    assert "retrieve_history_ms" not in result["timings"]


def test_graph_without_evidence_does_not_call_llm(fake_llm):
    from rag import hybrid_v2, store
    from tests.fakes import FakeCollection, fake_embed_query

    empty = FakeCollection()
    store.set_collection(empty)
    hybrid_v2.set_searcher(hybrid_v2.HybridSearcher(empty, fake_embed_query))
    result = asyncio.run(get_graph().ainvoke({"question": "Why was X changed?", "history": ""}))
    assert result["prompt_version"] == "none"
    assert "insufficient" in result["answer"].lower()


def test_pipeline_caches_answers(fake_store, fake_llm):
    fake_llm()
    first = asyncio.run(answer_question("Why was password hashing changed?"))
    second = asyncio.run(answer_question("why was password hashing changed?  "))
    assert not first["cache_hit"] and second["cache_hit"]
    assert second["answer"] == first["answer"]
    assert first["timings"]["total_ms"] > 0 and "query_id" in first


def test_streaming_emits_evidence_tokens_and_done(fake_store, fake_llm):
    fake_llm("Hashing moved to bcrypt [E1].")

    async def collect():
        return [event async for event in astream_answer("Why was password hashing changed?", use_cache=False)]

    events = asyncio.run(collect())
    types = [e["type"] for e in events]
    assert types[0] == "status" and "evidence" in types and types[-1] == "done"
    tokens = "".join(e["text"] for e in events if e["type"] == "token")
    assert "bcrypt" in tokens
    done = events[-1]
    assert done["timings"]["ttft_ms"] <= done["timings"]["total_ms"]
    assert done["evidence"][0]["id"] == "E1"


class _FailingChatModel(BaseChatModel):
    """Stands in for a provider that rejects every call (e.g. OpenAI HTTP 429, no credits)."""

    @property
    def _llm_type(self) -> str:
        return "failing"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise RuntimeError("Error code: 429 - You have no credits remaining.")


def _primary_fails_then_backup(monkeypatch, answer: str = "Hashing moved to bcrypt [E1]."):
    from rag import graph

    backup = GenericFakeChatModel(messages=iter([answer] * 5))
    monkeypatch.setattr(
        graph,
        "chat_model_candidates",
        lambda: [("api.openai.com/gpt-4.1-mini", _FailingChatModel()), ("ollama/llama3.2:1b", backup)],
    )


def test_fallback_answer_reports_the_model_that_answered(fake_store, monkeypatch):
    from database.db import get_db

    _primary_fails_then_backup(monkeypatch)
    result = asyncio.run(answer_question("Why was password hashing changed?", use_cache=False))
    assert "bcrypt" in result["answer"]
    assert result["model"] == "ollama/llama3.2:1b"
    assert get_db().recent_timings(limit=1)[0]["model"] == "ollama/llama3.2:1b"  # latency metrics too


def test_streamed_fallback_answer_reports_the_model_that_answered(fake_store, monkeypatch):
    _primary_fails_then_backup(monkeypatch)

    async def collect():
        return [event async for event in astream_answer("Why was password hashing changed?", use_cache=False)]

    events = asyncio.run(collect())
    assert "bcrypt" in "".join(e["text"] for e in events if e["type"] == "token")
    assert events[-1]["type"] == "done" and events[-1]["model"] == "ollama/llama3.2:1b"


def test_primary_answer_reports_the_primary_model(fake_store, monkeypatch):
    from rag import graph

    primary = GenericFakeChatModel(messages=iter(["Hashing moved to bcrypt [E1]."] * 5))
    monkeypatch.setattr(graph, "chat_model_candidates", lambda: [("api.openai.com/gpt-4.1-mini", primary)])
    result = asyncio.run(answer_question("Why was password hashing changed?", use_cache=False))
    assert result["model"] == "api.openai.com/gpt-4.1-mini"


def test_error_is_raised_when_every_model_fails(fake_store, monkeypatch):
    from rag import graph

    monkeypatch.setattr(graph, "chat_model_candidates", lambda: [("a/x", _FailingChatModel()), ("b/y", _FailingChatModel())])
    with pytest.raises(RuntimeError, match="429"):
        asyncio.run(answer_question("Why was password hashing changed?", use_cache=False))


def test_percentiles():
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50.0 and percentile(values, 95) == 95.0
    summary = summarize(values)
    assert summary["p99"] == 99.0 and summary["count"] == 100
    assert summarize([1.0])["p99"] is None
