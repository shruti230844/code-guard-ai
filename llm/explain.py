"""Explain an analysis in plain language with an LLM, grounded in the analysis facts and retrieved context (RAG).

Facts given to the model (all produced by static analysis, never invented):
  * the code of each changed function (new version, and the old one when it was modified or deleted)
  * affected functions with the link that makes them affected, call-site checks, API endpoints
  * the risk factors with their evidence, and the recommended tests
Retrieved context [E1..En]: the most relevant chunks from the repository's knowledge base (code, commit
messages and diffs, pull requests, issues) found with the existing hybrid search (BM25 + embeddings).
The model must cite [F] for facts from the analysis and [E#] for retrieved context, and label guesses as such.
Citations to unknown sources are reported, not hidden.
"""

from __future__ import annotations

import re
import time
from typing import Any

from analyzer.repo import WORKING, RepoAccess
from database.db import utcnow

MAX_FUNCTIONS = 6
MAX_CODE_LINES = 60
SYSTEM = """You are CodeGuard AI, a careful senior engineer reviewing the impact of a code change.
Use ONLY the facts and the retrieved context you are given. Never invent functions, files, tests or behaviour.
Cite [F] after statements that come from the analysis facts and [E1], [E2], ... after statements that rely on
retrieved context. When you infer something that the facts do not prove (for example a possible logical
regression), start the sentence with "Possibly" or "It is likely that" and say what would confirm it.
Write Markdown with exactly these sections:
## Summary
## What could break and why
## Possible logical regressions
## Tests to run first
## Recommendation
Keep it under 450 words. Prefer concrete names (functions, files, tests) over general advice."""


def _code(access: RepoAccess | None, rev: str | None, row: dict[str, Any]) -> str:
    if access is None or rev is None or row.get("cell"):
        return ""
    text = access.read_file(rev, row["file"])
    lines = text.splitlines()[row["start_line"] - 1 : row["end_line"]]
    if len(lines) > MAX_CODE_LINES:
        lines = lines[:MAX_CODE_LINES] + [f"... ({len(lines) - MAX_CODE_LINES} more lines)"]
    return "\n".join(lines)


def build_facts(record: dict[str, Any], access: RepoAccess | None) -> tuple[str, str]:
    """(facts text, retrieval query) for an analysis record."""
    r = record["result"]
    out: list[str] = []
    names: list[str] = []
    if record["kind"] == "what-if":
        t = r["target"]
        names.append(t["qualname"])
        out.append(f"Hypothetical change: {r['change']} of {t['kind']} {t['qualname']} in {t['file']}"
                   + (f" (signature {t.get('signature')})" if t.get("signature") else ""))
        code = _code(access, r.get("revision"), t)
        if code:
            out.append(f"Current code of {t['qualname']}:\n```\n{code}\n```")
        if r.get("new_code"):
            out.append(f"Proposed new code:\n```\n{r['new_code'][:4000]}\n```")
        for cid, c in list(r.get("call_checks", {}).items())[:10]:
            out.append(f"Call-site check {cid}: {'BREAKS' if c['breaks'] else 'compatible'}; " + "; ".join(c["problems"][:3]))
    else:
        ch = r["changes"]
        out.append(f"Change: {record['title']} ({ch['labels']['base']} -> {ch['labels']['head']}); "
                   f"{ch['stats']['files']} files, +{ch['stats']['added_lines']} -{ch['stats']['removed_lines']} lines.")
        for f in ch["functions"][:MAX_FUNCTIONS]:
            names.append(f["qualname"])
            sig = f" signature {f.get('signature_before')} -> {f.get('signature')}" if f.get("signature_changed") else ""
            out.append(f"Changed: {f['status']} {f['kind']} {f['qualname']} in {f['file']}{sig}")
            if f["status"] != "deleted":
                code = _code(access, ch["head"], f)
                if code:
                    out.append(f"New code of {f['qualname']}:\n```\n{code}\n```")
            if f["status"] != "added" and ch.get("base"):
                old = _code(access, ch["base"], _old_location(access, ch["base"], f) or f)
                if old:
                    out.append(f"Previous code of {f['qualname']}:\n```\n{old}\n```")
        if len(ch["functions"]) > MAX_FUNCTIONS:
            out.append(f"... and {len(ch['functions']) - MAX_FUNCTIONS} more changed functions.")
    imp = r["impact"]
    s = imp["summary"]
    out.append(f"Impact: {s['direct']} direct callers, {s['code']} affected functions, {s['tests']} tests, "
               f"{s.get('possible', 0)} links matched by name only.")
    for a in imp["affected"][:15]:
        out.append(f"Affected (depth {a['depth']}, {a['confidence']}): {a['qualname']} in {a['file']} "
                   f"{a['relation']} {a['via_name']}" + (f"; serves {a['api']}" if a.get("api") else ""))
    for api in imp.get("apis", [])[:8]:
        out.append(f"API endpoint: {api['api']} -> {api['function']} ({api['how']})")
    risk = r["risk"]
    out.append(f"Risk: {risk['level']} ({risk['score']}/100, confidence {risk['confidence']}).")
    for f in risk["factors"]:
        out.append(f"Risk factor ({f['basis']}): {f['title']}: {f['detail']} Evidence: {'; '.join(f['evidence'][:3])}")
    for t in (r.get("tests") or {}).get("tests", [])[:10]:
        out.append(f"Recommended test ({t['basis']}): {t['nodeid']} because {t['reason']}")
    query = " ".join(names[:6]) or record["title"]
    return "\n".join(out), query


def _old_location(access: RepoAccess | None, base: str, f: dict[str, Any]) -> dict[str, Any] | None:
    if access is None:
        return None
    from analyzer.callgraph import file_functions

    for old in file_functions(f["file"], access.read_file(base, f["file"])):
        if old.qualname == f["qualname"]:
            return old.public()
    return None


def retrieve(collection: str | None, query: str, k: int = 5) -> list[dict[str, Any]]:
    """Related chunks from the repository's knowledge base; [] when it is not indexed or unavailable."""
    try:
        from rag.hybrid_v2 import get_searcher

        hits = get_searcher(collection).search(query, top_k=k)
    except Exception:  # vector store or embedding model down: explain from the facts alone
        return []
    out = []
    for i, h in enumerate(hits, 1):
        m = h.get("metadata") or {}
        where = m.get("file_path") or (f"#{m.get('number')}" if m.get("number") else "")
        if m.get("commit_sha"):
            where = f"commit {str(m['commit_sha'])[:7]} {where}".strip()
        out.append({"id": f"E{i}", "source_type": m.get("source_type"), "where": where, "text": (h.get("text") or "")[:1200]})
    return out


def explain(record: dict[str, Any], access: RepoAccess | None, collection: str | None, model=None) -> dict[str, Any]:
    from langchain_core.messages import HumanMessage, SystemMessage

    from rag.llm import get_chat_model, model_name

    started = time.perf_counter()
    facts, query = build_facts(record, access)
    evidence = retrieve(collection, query)
    context = "\n\n".join(f"[{e['id']}] ({e['source_type']} {e['where']})\n{e['text']}" for e in evidence) or "(none: the knowledge base is not indexed)"
    prompt = f"ANALYSIS FACTS [F]:\n{facts}\n\nRETRIEVED CONTEXT:\n{context}\n\nWrite the report."
    llm = model or get_chat_model()
    reply = llm.invoke([SystemMessage(content=SYSTEM), HumanMessage(content=prompt)])
    text = getattr(reply, "content", str(reply))
    if isinstance(text, list):  # some providers return content parts
        text = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in text)
    known = {e["id"] for e in evidence}
    cited = set(re.findall(r"\[(E\d+)\]", text))
    return {
        "markdown": text.strip(),
        "model": model_name() if model is None else getattr(model, "model_name", type(model).__name__),
        "evidence": evidence,
        "citations": {"used": sorted(cited), "unknown": sorted(cited - known), "facts_cited": "[F]" in text},
        "generated_at": utcnow(),
        "seconds": round(time.perf_counter() - started, 2),
        "grounding": "analysis facts + " + (f"{len(evidence)} retrieved chunks" if evidence else "no retrieved context"),
        "working_tree": record.get("head") == WORKING,
    }
