# Professor's requirements → implementation → evidence

**Project:** An AI-powered developer tool that uses RAG and LLMs to understand the current codebase and its development history. It retrieves code, commits, pull requests, issues and documentation to answer questions such as "Why was this code changed?" or "What caused this bug?" with evidence-based explanations. It integrates with GitHub Actions to update the knowledge base automatically when the repository changes.

Status key:
- **Built + tested** means the code exists and the automated tests pass.
- **Needs your run** means you must still run it on your PC, GitHub or the server to collect the evidence.

| Rubric item | Weight | Implementation | Status | Evidence to show |
|---|---:|---|---|---|
| RAG Q&A bot + LangChain/LlamaIndex | 10% | `rag/lc_retriever.py` (LangChain `BaseRetriever`), `rag/prompts/` (LangChain `ChatPromptTemplate`, versioned), `rag/llm.py` (LangChain chat models: Ollama / OpenAI-compatible, with fallback), hybrid Chroma + BM25S + RRF, streamed cited answers | Built + tested | Live chat on web and Android; `tests/test_rag_v2.py` |
| GitHub Actions CI/CD + Sweep.dev | 10% | `ci.yml`, `security.yml`, `build.yml` (Buildah → GHCR), `deploy.yml` (approval-gated, rollback), `kb-update.yml`, `issue-to-pr.yml` (**Sweep-equivalent**; Sweep's bot is discontinued, see `SWEEP_EVALUATION.md`) | Built; needs your run on GitHub | Actions run history; issue → draft PR → CI → review |
| Test generation (Codium AI → Qodo) | 5% | `test-gen.yml` (Qodo Cover, coverage before/after, draft PR), `ai-review.yml` (Qodo PR-Agent) | Built; needs your run on GitHub | Results table in `TESTING.md` |
| Integration quality + documentation | 5% | README + 12 docs, OpenAPI at `/docs`, `CHECKLIST.md` | Built | `docs/` |
| Retrieval + automation pipeline integration | **15%** | Signed webhooks + `kb-update.yml` → dedup → job → **incremental** re-index (changed files, new commits, updated PRs/issues) → BM25/answer caches invalidated | Built + tested | Live: push a commit → job succeeds → "why was X changed?" cites the new SHA; job timing on the Knowledge base page |
| Multiple tools, coordinated flow | 10% | LangGraph: classify → parallel retrievers (code / history / PR-issue) → rank → generate → verify; plus git, GitHub API, Chroma, BM25S, Redis, SQLite, Ollama/hosted LLM | Built + tested | Graph diagram (`ARCHITECTURE.md`); per-stage timings on every answer |
| Prompt design, code search, evaluation | 5% | Intent-specific prompts (`answer_v1`, `history_v1`, `bug_v1`); function-level code search with line ranges; `run_eval_v2.py`, `latency_benchmark.py` | Built; numbers need your run | `EVALUATION_REPORT.md`, `LATENCY_ANALYSIS.md` |
| Functional completeness + innovation | 5% | Bug-cause ranking with confidence levels, citation verification, auto KB updates, self-hosted Podman stack, Android app, live HTTPS server | Built; Android and server need your run | Demo |
| Presentation, team, usability | 5% | Web dashboard (5 tabs), Android app, company comparison | Built | Slides + demo video |

**Extra expectations:**
- How it helps companies, and the comparison with company products → `COMPANY_VALUE_AND_COMPETITORS.md`.
- Latency → `LATENCY_ANALYSIS.md`.
- Podman → `compose*.yaml`.
- Android → `android/`.
- Live server → `DEPLOYMENT.md` §2.

The rubric shown totals 70%. Ask the professor what the remaining 30% covers.
