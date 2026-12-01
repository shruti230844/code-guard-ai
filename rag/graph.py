"""LangGraph workflow: classify → parallel retrieval → rank/pack → generate → verify citations.

    START → classify ─┬─► retrieve_code ─────┐
                      ├─► retrieve_history ──┼─► rank → generate → verify → END
                      └─► retrieve_pr_issue ─┘
                     (only the retrievers the intent needs run, in parallel)
If nothing relevant is retrieved, generate is skipped and an "insufficient evidence"
answer is returned without calling the LLM.
"""

from __future__ import annotations

import logging
import operator
import re
import time
from typing import Annotated, Any, TypedDict

from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from backend.config import get_settings
from rag.evidence import (
    CODE_TYPES,
    HISTORY_TYPES,
    PR_ISSUE_TYPES,
    Evidence,
    check_citations,
    from_retrieved,
)
from rag.history_overview import is_aggregate_history_question, overview_item
from rag.lc_retriever import RepositoryRetriever, document_to_item
from rag.llm import chat_model_candidates
from rag.prompts import prompt_for
from rag.store import get_collection

logger = logging.getLogger(__name__)

INSUFFICIENT = "The indexed evidence is insufficient to answer this question."


def merge_dicts(left: dict[str, float], right: dict[str, float]) -> dict[str, float]:
    return {**(left or {}), **(right or {})}


class GraphState(TypedDict, total=False):
    question: str
    history: str
    repository: str  # owner/name; empty = the primary repository from .env
    collection: str  # its Chroma collection; empty = the primary collection
    intent: str
    plan: list[str]
    retrieved: Annotated[list[dict[str, Any]], operator.add]
    evidence: list[dict[str, Any]]
    context: str
    answer: str
    prompt_version: str
    model: str
    citations: dict[str, Any]
    timings: Annotated[dict[str, float], merge_dicts]


# ------------------------------------------------------------------ classify
_BUG = re.compile(
    r"\b(bug|error|exception|crash|fail(s|ed|ing|ure)?|broken|broke|regression|traceback|"
    r"not working|wrong|caus(e|ed|es)|fix(ed)?)\b",
    re.I,
)
_HISTORY = re.compile(
    r"\b(why|changed?|changes|commit(s|ted)?|history|introduced|modified|added|removed|"
    r"who|when|last time|evolv\w*|refactor\w*|revert\w*)\b",
    re.I,
)
_PR_ISSUE = re.compile(r"\b(pull request|pr\s*#?\d*|prs|issues?|ticket|merged?)\b", re.I)
_DOCS = re.compile(r"\b(readme|documentation|docs?|setup|install\w*|configure|configuration)\b", re.I)

PLANS = {
    "bug": ["code", "history", "pr_issue"],
    "history": ["history", "pr_issue", "code"],
    "pr_issue": ["pr_issue", "history"],
    "docs": ["code"],
    "code": ["code"],
}


def classify_question(question: str) -> str:
    """Rule-based intent classification (no LLM call → no added latency)."""
    if _BUG.search(question):
        return "bug"
    if _PR_ISSUE.search(question):
        return "pr_issue"
    if _HISTORY.search(question):
        return "history"
    if _DOCS.search(question):
        return "docs"
    return "code"


def classify(state: GraphState) -> dict[str, Any]:
    started = time.perf_counter()
    intent = classify_question(state["question"])
    return {
        "intent": intent,
        "plan": PLANS[intent],
        "timings": {"classify_ms": round((time.perf_counter() - started) * 1000, 2)},
    }


def route(state: GraphState) -> list[Send]:
    return [Send(f"retrieve_{branch}", state) for branch in state["plan"]]


def evidence_limits(intent: str | None, settings: Any) -> tuple[int, int]:
    """(chunks per retriever and in the packed evidence, context characters) for an intent."""
    if intent == "bug":
        return settings.bug_top_k, settings.bug_max_context_chars
    return settings.top_k, settings.max_context_chars


# ----------------------------------------------------------------- retrieve
BRANCH_TYPES = {
    "code": sorted(CODE_TYPES | {"github_repository"}),
    "history": sorted(HISTORY_TYPES),
    "pr_issue": sorted(PR_ISSUE_TYPES),
}


def _make_retriever_node(branch: str):
    def node(state: GraphState) -> dict[str, Any]:
        settings = get_settings()
        started = time.perf_counter()
        collection = state.get("collection") or None
        top_k, _ = evidence_limits(state.get("intent"), settings)
        retriever = RepositoryRetriever(
            top_k=top_k, source_types=BRANCH_TYPES[branch], collection_name=collection
        )
        documents = retriever.invoke(state["question"])
        items = []
        for document in documents:
            item = document_to_item(document)
            item["branch"] = branch
            items.append(item)
        if branch == "history" and is_aggregate_history_question(state["question"]):
            # questions about the whole history need the commit list, not just top-k chunks
            overview = overview_item(
                get_collection(collection), state.get("repository") or settings.repository_full_name
            )
            if overview:
                overview["branch"] = branch
                items.insert(0, overview)
        return {
            "retrieved": items,
            "timings": {f"retrieve_{branch}_ms": round((time.perf_counter() - started) * 1000, 2)},
        }

    node.__name__ = f"retrieve_{branch}"
    return node


# --------------------------------------------------------------------- rank
def pack_evidence(
    retrieved: list[dict[str, Any]], plan: list[str], top_k: int, max_chars: int
) -> list[Evidence]:
    """Deduplicate, keep at least the best item from each branch, then fill by score."""
    unique: dict[str, dict[str, Any]] = {}
    for item in retrieved:
        cid = item.get("chunk_id")
        if not cid:
            continue
        best = unique.get(cid)
        if best is None or (item.get("hybrid_score") or 0) > (best.get("hybrid_score") or 0):
            unique[cid] = item
    by_score = sorted(unique.values(), key=lambda i: -(i.get("hybrid_score") or 0))

    chosen: list[dict[str, Any]] = []
    for branch in plan:  # diversity: best item of each planned branch first
        for item in by_score:
            if item.get("branch") == branch and item not in chosen:
                chosen.append(item)
                break
    for item in by_score:
        if len(chosen) >= top_k:
            break
        if item not in chosen:
            chosen.append(item)

    packed: list[Evidence] = []
    used = 0
    for item in chosen[:top_k]:
        evidence = from_retrieved(item, len(packed) + 1)
        budget = max_chars - used
        if budget <= 200:
            break
        if len(evidence.text) > budget:
            evidence.text = evidence.text[:budget] + " …"
        used += len(evidence.text)
        packed.append(evidence)
    return packed


def format_context(evidence: list[Evidence]) -> str:
    blocks = []
    for e in evidence:
        header = [f"[{e.id}] {e.source_type} · {e.label}"]
        if e.author or e.date:
            header.append(f"author: {e.author or '?'} · date: {e.date or '?'}")
        if e.message and e.source_type not in CODE_TYPES:
            header.append(f"message: {e.message.strip()[:300]}")
        blocks.append("\n".join(header) + "\n" + e.text.strip())
    return "\n\n".join(blocks)


def rank(state: GraphState) -> dict[str, Any]:
    settings = get_settings()
    started = time.perf_counter()
    top_k, max_chars = evidence_limits(state.get("intent"), settings)
    evidence = pack_evidence(state.get("retrieved", []), state.get("plan", []), top_k, max_chars)
    return {
        "evidence": [e.model_dump() for e in evidence],
        "context": format_context(evidence),
        "timings": {"rank_ms": round((time.perf_counter() - started) * 1000, 2)},
    }


def after_rank(state: GraphState) -> str:
    return "generate" if state.get("evidence") else "no_evidence"


# ----------------------------------------------------------------- generate
async def generate(state: GraphState, config: RunnableConfig) -> dict[str, Any]:
    started = time.perf_counter()
    template, version = prompt_for(state.get("intent", "code"))
    inputs = {
        "question": state["question"],
        "history": state.get("history") or "(none)",
        "context": state["context"],
    }
    candidates = chat_model_candidates()
    for position, (label, model) in enumerate(candidates):
        chain = template | model | StrOutputParser()
        try:
            # config keeps LangGraph streaming + any Langfuse callbacks
            answer = await chain.ainvoke(inputs, config=config)
            break
        except Exception as error:  # same scope as with_fallbacks: any provider error
            if position == len(candidates) - 1:
                raise
            logger.warning(
                "LLM %s failed (%s); falling back to %s", label, type(error).__name__, candidates[position + 1][0]
            )
    return {
        "answer": answer.strip(),
        "prompt_version": version,
        "model": label,  # the model that actually produced this answer
        "timings": {"generate_ms": round((time.perf_counter() - started) * 1000, 2)},
    }


def no_evidence(state: GraphState) -> dict[str, Any]:
    return {
        "answer": INSUFFICIENT + " Try re-indexing the repository or rephrasing with a file, function or commit name.",
        "prompt_version": "none",
    }


# ------------------------------------------------------------------- verify
def verify(state: GraphState) -> dict[str, Any]:
    evidence = [Evidence(**e) for e in state.get("evidence", [])]
    return {"citations": check_citations(state.get("answer", ""), evidence)}


def build_graph():
    graph = StateGraph(GraphState)
    graph.add_node("classify", classify)
    for branch in ("code", "history", "pr_issue"):
        graph.add_node(f"retrieve_{branch}", _make_retriever_node(branch))
        graph.add_edge(f"retrieve_{branch}", "rank")
    graph.add_node("rank", rank)
    graph.add_node("generate", generate)
    graph.add_node("no_evidence", no_evidence)
    graph.add_node("verify", verify)

    graph.add_edge(START, "classify")
    graph.add_conditional_edges(
        "classify", route, ["retrieve_code", "retrieve_history", "retrieve_pr_issue"]
    )
    graph.add_conditional_edges("rank", after_rank, ["generate", "no_evidence"])
    graph.add_edge("generate", "verify")
    graph.add_edge("no_evidence", "verify")
    graph.add_edge("verify", END)
    return graph.compile()


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph
