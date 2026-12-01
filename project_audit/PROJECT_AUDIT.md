# PROJECT AUDIT — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Audit date:** 2026-11-27  
**Auditor:** Cline (Senior Software Architect / DevOps / AI-ML)  
**Scope:** Complete source-code audit (backend, RAG, ingestion, database, frontend, Android, CI/CD, Podman, docs, tests). No application code was modified.

---

## 1. Overall assessment

**Repository History Assistant v2** is a substantially complete, in-place upgrade of a v1 RAG system. It is built as a FastAPI service orchestrating a LangGraph workflow over a hybrid (ChromaDB dense + BM25S lexical + weighted RRF) retrieval stack, with GitHub/git ingestion, incremental indexing, signed webhooks, JWT auth, a web dashboard, a Kotlin/Android client, and 8 GitHub Actions workflows. The code is organized, documented, and follows the v1-preservation constraint (v1 modules and endpoints are kept for baseline comparison).

**State at audit time:** The v2 implementation exists as code and is covered by 49 automated tests (reported as passing in CI on 2026-11-26, Python 3.12/3.13). However, **the stack has not been run end-to-end in this environment**: no `.env` exists, the Podman compose stack has not been started here, no real LLM/Ollama run has been performed, the Android app has not been compiled, and all v2 latency/evaluation result files are pending (only the v1 Phase-0 baseline exists). Per the project rules, code presence is treated as **IMPLEMENTED**, not **VERIFIED**, unless it has been executed successfully.

**Verdict:** The project is architecturally sound and implementation-rich, but it is in a "pre-handover" state: every workflow is coded, but most are not yet evidenced by a live run on the user's machine, GitHub, or the live server.


## 2. Audit Methodology & Feature Status Classification

To ensure an accurate and rigorous assessment, features are classified according to five strict status tiers:

- **IMPLEMENTED**: Source code exists and is complete in structure, but runtime execution has not been validated in this local environment.
- **TESTED**: Automated unit/integration tests exist covering the code path, and tests are reported passing in CI (49 tests passing on 2026-11-26).
- **VERIFIED**: Code has been executed successfully end-to-end in this environment with verified runtime logs or output artifacts.
- **PARTIAL**: Basic framework or schema exists, but key functional aspects (e.g., UI endpoints, multi-language parsers, RBAC enforcement) are incomplete.
- **MISSING**: Feature is absent from the codebase or only represented by unfulfilled example templates (e.g., `questions_v2.json` dataset, v2 benchmark output files).


## 3. Features that are genuinely working (code + tests)

The following are **IMPLEMENTED and TESTED** (automated tests exist; reported passing in CI):

1. Config via pydantic-settings `.env` / `.env.example` (`backend/config.py`)
2. SQLite persistence: users, repo state, webhook dedup, jobs, query timings, feedback (`database/db.py`)
3. JWT auth: register/login/refresh/me, scrypt hashing, refresh rotation (`backend/auth.py`, `backend/routes/auth_routes.py`)
4. Login rate limiting per client IP (`backend/auth.py`)
5. Function/class-level code chunks with line ranges; markdown/config chunks; per-file commit diff chunks (`ingestion/chunkers.py`)
6. Full + incremental indexing (A/M/D/R; unchanged chunks not re-embedded) (`ingestion/indexer.py`)
7. GitHub PRs/issues ingestion with pagination, rate-limit handling, linked issues (`ingestion/github_v2.py`)
8. Hybrid retrieval v2: cached BM25, filtered dense search, weighted RRF (`rag/hybrid_v2.py`)
9. LangChain retriever wrapper (`rag/lc_retriever.py`)
10. LangGraph flow: classify → parallel retrievers → rank → generate → verify citations (`rag/graph.py`)
11. SSE streaming chat with TTFT and per-stage timings (`rag/pipeline.py`, `backend/routes/chat_routes.py`)
12. Answer cache (Redis with in-memory fallback) keyed by question + last_indexed_sha + model (`rag/cache.py`)
13. Webhooks (GitHub + CI): HMAC signature, dedup, routing, background job with 3 retries + exponential backoff (`backend/routes/webhook_routes.py`, `backend/jobs.py`)
14. v1 endpoints preserved (`/`, `/api/health`, `/api/history`, `/api/evaluation`, `/api/query`) (`backend/main.py`)
15. v2 dashboard `/app` served as static HTML/JS (`frontend/app.html`)
16. KB status, manual reindex, commit timeline, latency metrics APIs (`backend/routes/kb_routes.py`)
17. Podman Containerfile + compose (dev/prod) with health checks, volumes, resource limits, restart policies
18. Per-stage latency recording + P50/P95/P99 summarization (`rag/timing.py`, `GET /api/metrics/latency`)
19. Evaluation harness: `latency_benchmark.py`, `run_eval_v2.py`, `common_v2.py` (real requests, JSON result files)
20. Android app source (Kotlin + Jetpack Compose, Retrofit + OkHttp SSE, DataStore) — source exists, not compiled

## 4. Features that exist but are UNVERIFIED

The following are **IMPLEMENTED** (code present) but **NOT VERIFIED** by a live run here (CHECKLIST.md items 14–23):

| # | Item | Checklist status | Note |
|---|------|-----------------|------|
| 14 | Podman compose up on PC + `/api/health/ready` | 🟦 implemented | Requires Podman Desktop + Ollama on Windows |
| 15 | GitHub Actions runs green (ci.yml, security.yml) | 🟦 implemented | YAML validated; not executed against this fork |
| 16 | Android app compiled + tests + emulator run | 🟦 implemented | No Android SDK in this environment |
| 17 | Real-model run (Ollama or hosted) + 5 questions | ⬜ not started | Requires Ollama models + `.env` |
| 18 | Latency benchmark v1 vs v2 | ⬜ not started | Needs running stack + real model |
| 19 | Evaluation v2 with verified `questions_v2.json` | ⬜ not started | `questions_v2.json` does not exist (only `.example`) |
| 20 | Sweep-equivalent demo (issue → draft PR) | ⬜ not started | Needs `ai-fix` label run + ANTHROPIC_API_KEY |
| 21 | Qodo Cover + PR-Agent runs + results table | ⬜ not started | Needs OPENAI_API_KEY; results table pending |
| 22 | Live server deploy + HTTPS + backup/restore drill | ⬜ not started | Requires server purchase + user approval |
| 23 | Company slides from measured numbers | ⬜ not started | Depends on measured results |

Additional unverified runtime concerns: `depends_on: condition: service_healthy` under Podman Compose; ChromaDB HTTP mode in container; Ollama reachability from containers via `host.containers.internal`; rootless port binding 80/443 on live server.


## 5. Missing and incomplete features

| Feature | Gap |
|---------|-----|
| `questions_v2.json` | Only `questions_v2.example.json` exists; no verified history/bug/PR questions for the target repository |
| v2 latency / evaluation result files | `evaluation/results/` contains only `.gitkeep` and v1 Phase-0 files; no `latency_*.json` or `eval_v2_*.json` |
| Multi-repository support | `github_owner`/`github_repo` are single config values; DB `repo_state` is keyed by `repository` (partially prepared) but not exposed via API/UI |
| Multi-language code intelligence | Symbol-level parsing is Python-only (`ast.parse`); other languages get generic line windows |
| Repository/branch isolation | Single `github_branch`; no per-user or per-repo scoping in retrieval beyond `repository` metadata |
| GitHub App integration | Uses a fine-grained PAT + webhook secret; no GitHub App installation flow or token rotation |
| Automated test recommendations | No feature to auto-generate tests for indexed repository code (Qodo Cover runs on project's own source) |
| Test impact / PR impact analysis | No "which tests/modules affected" analysis beyond generic evidence retrieval |
| Evaluation dataset growth | v2 question set is the 20 v1 tech questions (targeted at a different repo) plus an unverified template |
| Enterprise SSO / RBAC | JWT roles exist (admin/developer) but are coarse; no SSO/OIDC or team-based access |
| Slack/Jira/other integrations | Only GitHub; acknowledged limitation in COMPANY_VALUE_AND_COMPETITORS.md |
| Observability beyond latency timings | Langfuse optional (callback only when keys set); no Prometheus metrics, distributed tracing, or alerting |
| Backup/restore automation verified | `deploy/backup.sh`, `deploy/restore.sh`, `deploy/rha.service` exist; restore drill not performed |

## 6. Critical bugs and architectural risks

| Risk | Location | Severity | Rationale |
|------|----------|----------|-----------|
| `HybridSearcher` corpus cache keyed only by chunk count | `rag/hybrid_v2.py:51` | Medium | If content changes but count stays identical, BM25 index is stale until `invalidate()`; mitigated because jobs call `invalidate()` |
| Module-level singletons (`get_collection`, `get_searcher`, `get_cache`) | `rag/store.py`, `rag/hybrid_v2.py`, `rag/cache.py` | Medium | Fine for single-worker uvicorn; multiple workers would each have separate in-memory BM25/answer cache (acceptable for single-server target) |
| `depends_on: condition: service_healthy` under Podman Compose | `compose.yaml:23-25` | Medium | Podman Compose support for Compose `depends_on` conditions is limited; API may start before Chroma/Redis ready |
| No startup validation that Ollama/LLM is reachable | `backend/main.py:_warm_up` | Low | Warm-up failure is logged, not fatal; first user query bears cold-start cost |
| Generic 500 without body echo | `backend/main.py:88-91` | Low | Acceptable; logs contain request_id |
| `docker.io/chromadb/chroma:1.5.9` image pin | `compose.yaml:37` | Low | Pin is good; verify image works under Podman |
| v1 target repo hardcoded in v1 scripts | `ingestion/knowledge_builder.py:14-15` | Low | v1-only baseline tooling; v2 uses `.env`-driven config |


## 7. Technologies worth retaining

| Technology | Role | Reason |
|------------|------|--------|
| FastAPI + Pydantic v2 | API | Modern, async, auto OpenAPI, already implemented and tested |
| LangChain + LangGraph | RAG orchestration | Well-maintained; implements classify→parallel retrieve→rank→generate→verify cleanly |
| ChromaDB | Vector store | Integrated; supports metadata filters, persistent + HTTP modes |
| BM25S | Lexical search | Fast, pure-Python; corpus-cache optimization in place |
| Weighted RRF | Fusion | Reused from v1; simple, explainable, tested |
| SQLite | Operational DB | Zero extra container, WAL mode, sufficient for single-server |
| Redis | Cache | Industry standard; in-memory fallback makes it optional |
| Ollama + hosted LLM fallback | Models | Privacy option (local) + speed option (hosted); fallback chain implemented |
| scrypt + JWT HS256 | Auth | scrypt is memory-hard; JWT is standard; short access + refresh rotation |
| GitHub Actions + GHCR | CI/CD | Standard for GitHub-hosted projects; Buildah/Podman image build is OCI-compliant |
| Caddy | HTTPS reverse proxy | Automatic Let's Encrypt; simple Caddyfile |
| Podman (rootless) | Containerization | Required by user; daemonless, OCI-compatible, same images as Docker/K8s |
| Kotlin + Jetpack Compose | Android | Google's recommended modern Android stack |
| ruff + pytest + coverage | Quality | Fast, well-maintained, CI-integrated |
| gitleaks / pip-audit / Trivy | Security | Standard supply-chain scans |

## 8. Technologies worth replacing

None strongly recommended for replacement at this stage — the stack is coherent and actively maintained. Two soft considerations (do not replace without a clear reason and user approval):

| Technology | Consideration | Recommendation |
|------------|---------------|----------------|
| Qodo Cover (`qodo-cover`) | Unmaintained since 2025-06 (noted in test-gen.yml) | Keep; pin a commit SHA; migrate only if it breaks |
| Qodo PR-Agent (`pr-agent==0.50.0`) | Older pin; confirm it still works with GitHub API | Keep; verify in CI |

Per AGENTS.md rule 7: do not add technologies outside the current stack without asking.

## 9. Priority order of remaining work

1. **Backend correctness & environment:** create `.env`, run Podman stack locally, run full index, ask 5 real questions, fix environment-specific issues (AGENTS.md Next task 1).
2. **CI green:** push to GitHub, get `ci.yml` and `security.yml` green (AGENTS.md Next task 2).
3. **Real-model latency & evaluation:** run `latency_benchmark.py` and `run_eval_v2.py` against real models; fill `LATENCY_ANALYSIS.md` and `EVALUATION_REPORT.md` from result files only (AGENTS.md Next task 4).
4. **Android:** build in Android Studio, fix compile errors, run unit tests, emulator run (AGENTS.md Next task 3).
5. **Sweep-equivalent + Qodo demo:** record evidence (issue → draft PR, test generation results) (AGENTS.md Next task 5).
6. **Live server:** deploy after user approves purchase (AGENTS.md Next task 6).
7. **Slides/demo script:** from COMPANY_VALUE_AND_COMPETITORS.md + measured results (AGENTS.md Next task 7).

Frontend redesign and Android feature development are explicitly deferred until the above are approved/complete.

## 10. First recommended implementation milestone

**Milestone 1 — Local Podman stack + end-to-end smoke test (no code changes required).**

Goal: Verify the v2 stack runs on the user's Windows PC and answers a real question with evidence.

Steps (require user approval before installing):
1. Install prerequisites: Git for Windows, Podman Desktop (WSL 2 machine, Compose extension enabled), Ollama for Windows, Python 3.12.
2. `Copy-Item .env.example .env` and edit: set `GITHUB_OWNER`/`GITHUB_REPO`/`GITHUB_BRANCH`, `GITHUB_TOKEN` (optional, read-only), `JWT_SECRET`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`.
3. `ollama pull nomic-embed-text` and `ollama pull llama3.2:1b`.
4. `podman compose -f compose.yaml -f compose.dev.yaml up -d --build`.
5. `podman compose ... exec api python -m scripts.index_repo --mode full` (clones configured GitHub repo into `data/repos`).
6. `curl http://127.0.0.1:8000/api/health/ready` → expect all checks true.
7. Ask 5 real questions via `POST /api/chat/stream` or `/app`; verify each answer cites evidence (file/line/commit/PR/issue URLs).
8. Record output in `docs/CHECKLIST.md` item 14 and update `CHANGELOG.md`.

Approval needed: installing Podman Desktop/Ollama/Python, creating `.env` with secrets, and running `podman compose up`. Do not modify application code until this milestone is approved.
