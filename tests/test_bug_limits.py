"""Bug questions get a larger evidence budget; other intents keep the default.

Measured: evaluation/results/q60_summary_20261130T153531Z.json vs q60_summary_20261128T214039Z.json.
"""

from backend.config import get_settings
from rag.graph import evidence_limits, rank


def _retrieved(n: int) -> list[dict]:
    return [
        {"chunk_id": f"c{i}", "hybrid_score": 1 - i / 100, "branch": "code", "text": f"def f{i}(): pass",
         "metadata": {"source_type": "code", "file_path": f"m{i}.py", "repository": "acme/app"}}
        for i in range(n)
    ]


def test_evidence_limits_per_intent():
    s = get_settings()
    assert evidence_limits("bug", s) == (s.bug_top_k, s.bug_max_context_chars) == (10, 16000)
    for intent in ("code", "history", "pr_issue", "docs", None):
        assert evidence_limits(intent, s) == (s.top_k, s.max_context_chars) == (6, 9000)


def test_rank_packs_more_evidence_for_bug_questions():
    retrieved = _retrieved(14)
    bug = rank({"retrieved": retrieved, "plan": ["code", "history", "pr_issue"], "intent": "bug"})
    code = rank({"retrieved": retrieved, "plan": ["code"], "intent": "code"})
    assert len(bug["evidence"]) == 10
    assert len(code["evidence"]) == 6


def test_retrievers_use_the_intent_budget(monkeypatch):
    import rag.graph as graph

    seen = []

    class Recorder:
        def __init__(self, top_k, source_types, collection_name=None):
            seen.append(top_k)

        def invoke(self, question):
            return []

    monkeypatch.setattr(graph, "RepositoryRetriever", Recorder)
    for intent in ("code", "bug"):
        graph._make_retriever_node("code")({"question": "q", "intent": intent})
    s = get_settings()
    assert seen == [s.top_k, s.bug_top_k]


def test_answer_token_limit_allows_complete_cited_answers():
    assert get_settings().llm_max_tokens == 800
