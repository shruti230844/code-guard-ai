# v1 baseline: what existed, what it measured, and what v2 kept

## What v1 has (keep and improve)
| Area | Files | v2 action |
|---|---|---|
| API | `backend/main.py`: `/`, `/api/health`, `/api/history`, `/api/evaluation`, `POST /api/query` | Keep the endpoints. Add streaming, auth, webhooks and timings |
| GitHub ingestion | `ingestion/github_client.py`, `github_document_generator.py` (repo, commits, PRs, issues, contents) | Add pagination, rate-limit handling, diffs per commit, PR↔issue links |
| Local git | `ingestion/git_history.py`, `git_repository.py`, `document_generator.py` | Add incremental "changed since last indexed SHA" |
| Code parsing | `ingestion/code_parser.py` (Python `ast`) | Add line ranges per function/class so citations can point to lines |
| KB build | `ingestion/knowledge_builder.py` → `data/*.json` (full rebuild; target repo `AI-Email-Automation-System`) | Make it incremental; make the repo configurable via `.env` |
| Chunking / embeddings | `rag/chunker.py` (800 chars / 100 overlap), `rag/embedder.py` (Ollama `nomic-embed-text`) | Symbol-level chunks for code; Redis cache for embeddings |
| Retrieval | `rag/retriever.py` (Chroma), `rag/hybrid_retriever.py` (BM25S + RRF) | Wrap as a LangChain retriever; filter by source type |
| Generation | `rag/answer_generator.py` (Ollama `llama3.2:1b`, fallback answer) | Move to LangChain chat model + prompt templates; hosted/local switch |
| Dashboard | `frontend/index.html` | Add login, streaming chat, evidence links, latency panel |
| Evaluation | `evaluation/` (20 questions, baseline vs RAG, semantic vs hybrid, graphs) | Reuse; add v2 runs and latency percentiles |
| CI | `.github/workflows/ci.yml` (compile, pytest, coverage) | Extend (see PLAN_V2 §6) |
| Container | `Dockerfile`, `docs/podman-deployment.md` (Podman 5.7, rootless, host network) | Rename to `Containerfile`; compose with Chroma + Redis; no host network |

## v1 measured results (source: `evaluation/*.md`, `*.json`)
| Metric | No-RAG baseline | v1 RAG (semantic, top-5) |
|---|---:|---:|
| Questions | 20 | 20 |
| Success rate | 95% | 100% |
| Expected-source hit rate | n/a | 90% |
| Avg keyword coverage | 23.71% | 17.25% |
| **Avg latency** | **11.32 s** | **37.11 s** |
| Min / max latency | 7.20 / 45.09 s | 8.33 / 67.63 s |

Retrieval only: semantic 90% hit rate, 0.183 s average; hybrid 90% hit rate, 0.154 s average.
Settings: Llama 3.2 1B, temperature 0.1, `num_predict` 60, `num_ctx` 1536, top-5.

## What this tells v2
- About 99% of the latency is LLM generation, not retrieval. That is the target for streaming, a faster model, caching and warm-up.
- Keyword coverage under-rates grounded answers. Add citation correctness and a small human rating.
- 20 questions is a small set. Grow it to about 60 (more history and bug questions), each with expected sources.
- Hybrid search showed no gain at this size. Re-test after symbol-level chunking, and report honestly either way.

## v1 re-run on Windows (Phase 0, measured on the project PC)
Source: `evaluation/results/phase0_windows_metrics.json` and `phase0_windows_results.json`. The original v1 numbers above are unchanged.

| Metric | v1 RAG, original (Ubuntu) | v1 RAG, Windows re-run |
|---|---:|---:|
| Success rate | 100% | 100% (20/20) |
| Expected-source hit rate | 90% | 90% |
| Avg latency | 37.11 s | 11.88 s |
| Median latency | n/a | 10.62 s |
| Min / max latency | 8.33 / 67.63 s | 7.70 / 38.19 s |
| Fallback answers | n/a | 0 |

Accuracy reproduced exactly. The latency difference comes from different hardware (Windows PC, Intel i5-1135G7, 7.75 GB RAM), so the v2 comparison must state which machine each baseline ran on and must not mix them.
