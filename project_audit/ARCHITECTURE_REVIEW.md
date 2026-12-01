# ARCHITECTURE REVIEW — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Audit date:** 2026-11-27  
**Source reviewed:** `docs/ARCHITECTURE.md`, `backend/`, `rag/`, `ingestion/`, `database/`, `compose*.yaml`, `Containerfile`, `.github/workflows/`

---

## 1. High-level architecture (as implemented)

```
Clients:  web dashboard (/app), v1 dashboard (/), Kotlin/Android app
          └─► Caddy (HTTPS, live server only) ──► FastAPI api (Podman)
                                              │
         GitHub repo ───webhook HMAC───► /api/webhooks/github
         GitHub Actions kb-update ───► /api/webhooks/ci (signed)
                                              │
        FastAPI → LangGraph workflow → ChromaDB (vectors)
                              → BM25S (in-memory lexical index)
                              → Ollama (embeddings) / hosted LLM (generation)
                              → SQLite (users, jobs, index state, timings, feedback)
                              → Redis (answer + embedding cache; in-memory fallback)
```

**Architectural strengths:**
- Clean separation of concerns: API (FastAPI), orchestration (LangGraph), retrieval (hybrid_v2), ingestion (indexer), persistence (SQLite + Chroma).
- v1 preserved in parallel for baseline comparison — good engineering discipline.
- Single-server footprint: SQLite avoids an extra container; Chroma can run embedded (dev) or as a server container (prod).
- Rule-based intent classification avoids an extra LLM round trip (latency win).
- LangGraph `Send` fan-out runs only the retrieval branches the intent needs, in parallel.
- Citation verification node keeps answers evidence-grounded and surfaces low confidence when citations are invalid.
- Answer cache keyed by `question + last_indexed_sha + model` — new commits automatically invalidate stale answers.
- HMAC-signed, deduplicated webhooks with background jobs and exponential backoff — production-grade webhook handling.

**Architectural risks / limitations:**
- Module-level singletons (`get_collection`, `get_searcher`, `get_cache`, `get_db`) are fine for a single-worker uvicorn but would need rework for multi-worker or multi-tenant deployment.
- The BM25 corpus cache is invalidated by chunk count only; rare content-preserving rewrites that keep the same chunk count leave a stale BM25 index until `invalidate()` is called (mitigated because jobs call `invalidate()`).
- `compose.yaml` uses `depends_on: condition: service_healthy`, which may not be fully honored by Podman Compose; the API could start before Chroma/Redis are ready.
- No startup hard-fail if Ollama/LLM is unreachable; warm-up failure is logged and the first user query pays the cold-start cost.
- Retrieval is scoped to a single configured repository/branch; multi-repo and multi-tenant isolation are not present.


## 2. Component-by-component review

### Backend (FastAPI)
- `backend/main.py`: app factory, lifespan (DB init, admin bootstrap, warm-up thread), CORS, global 500 handler, v1+v2 routes, static file serving.
- `backend/config.py`: pydantic-settings `BaseSettings`, `.env`-driven, all fields documented in `.env.example`. Well-structured.
- `backend/auth.py`: scrypt hashing, JWT access/refresh (HS256), sliding-window login rate limit, `current_user` dependency (optional auth in dev).
- `backend/jobs.py`: background indexing jobs with 3 retries + exponential backoff, `indexer_factory` override for testing.
- `backend/logging_setup.py`: structured JSON logging, per-request `request_id`, response headers (`x-request-id`, `x-response-time-ms`, `x-content-type-options`).
- `backend/routes/`: `auth_routes`, `chat_routes`, `kb_routes`, `webhook_routes` — clean separation.

**Assessment:** Solid, production-appropriate FastAPI structure. Minor gap: role (`admin`/`developer`) is stored but not enforced per endpoint.

### Ingestion
- `ingestion/indexer.py` (`KnowledgeIndexer`): full + incremental indexing, git clone sync, A/M/D/R change detection, per-file re-chunking, content-hashed chunk IDs, commit-chunk indexing, GitHub PR/issue refresh, full-index fallback on history rewrite.
- `ingestion/chunkers.py`: Python AST function/class chunks with line ranges, markdown heading chunks, 60-line windows for other files, file filter.
- `ingestion/github_v2.py`: paginated GitHub REST client with rate-limit wait/retry, PR/issue chunks with linked issues.

**Assessment:** This is the strongest part of the implementation. Incremental indexing is fully fleshed out and tested against a real git repo and real ChromaDB.

### RAG
- `rag/graph.py` (LangGraph): classify → parallel retrieve (code/history/pr_issue) → rank → generate → verify citations.
- `rag/hybrid_v2.py` (`HybridSearcher`): Chroma dense (4×k candidates, source-type filter) + cached BM25S + weighted RRF.
- `rag/lc_retriever.py`: LangChain `BaseRetriever` wrapper.
- `rag/pipeline.py`: answer cache (keyed by question + sha + model), SSE streaming, per-stage timings, query logging.
- `rag/evidence.py`: `Evidence` model, GitHub URL building with line anchors, `[E#]` citation checker.
- `rag/llm.py`: Ollama + OpenAI-compatible chat models, fallback provider.
- `rag/embeddings.py`: Ollama embeddings with batching and query cache.
- `rag/store.py`: ChromaDB persistent/HTTP client, metadata sanitization.
- `rag/timing.py`: `StageTimer`, percentile/P50/P95/P99 summarization.
- `rag/cache.py`: Redis with in-memory fallback.
- `rag/prompts/`: versioned intent-specific prompts (`answer_v1`, `history_v1`, `bug_v1`, `system_v1`).

**Assessment:** Well-designed RAG stack. The no-evidence short-circuit (no LLM call) and citation verification are good correctness choices.

### Database
- `database/db.py`: single SQLite file with WAL mode, thread-safe wrapper. Schema: users, repo_state, webhook_deliveries, jobs, query_logs, feedback. `get_db()` singleton.

**Assessment:** Appropriate for single-server deployment. SQLite is not suitable for concurrent multi-user write workloads beyond a small team, but matches the stated target.

### Frontend
- `frontend/app.html`: v2 dashboard — login, Ask (SSE streaming), Commits, KB status/jobs, Latency (P50/P95/P99), Evaluation tabs; evidence chips with GitHub links; feedback buttons.
- `frontend/index.html`: v1 dashboard (kept).

**Assessment:** Functional single-file dashboards. v2 is a complete SPA in one HTML file. No framework (React/Vue) — fine for the scope, but limits future frontend complexity.

### Android
- `android/`: Kotlin + Jetpack Compose (Material 3), MVVM, Retrofit + OkHttp (incl. SSE), DataStore for tokens. `buildConfigField DEFAULT_BASE_URL` points to `10.0.2.2:8000` (emulator → host).
- Not compiled yet (no Android SDK in this environment).

**Assessment:** Source is complete and follows modern Android patterns. Verification requires Android Studio build + emulator run.

### CI/CD
- 8 workflows: ci, security, build, deploy, kb-update, issue-to-pr, test-gen, ai-review.
- `ci.yml`: lint + pytest + coverage + Podman container build + smoke test.
- `security.yml`: gitleaks, pip-audit, Trivy (report only).
- `deploy.yml`: approval-gated `production` environment, rollback, HTTPS smoke test.
- `issue-to-pr.yml`: Sweep-equivalent (Claude Code agent, `ai-fix` label, draft PR only).
- `test-gen.yml`: Qodo Cover. `ai-review.yml`: Qodo PR-Agent.

**Assessment:** Comprehensive CI/CD. All workflows are coded but not yet executed against this fork.

### DevOps / containers
- `Containerfile`: non-root user, HEALTHCHECK, pinned Python 3.12.9-slim.
- `compose.yaml` + `compose.dev.yaml` + `compose.prod.yaml`: multi-service stack with volumes, health checks, restart policies, resource limits, Caddy HTTPS in prod.
- `deploy/`: `deploy.sh`, `backup.sh`, `restore.sh`, `rha.service`, `Caddyfile`.

**Assessment:** Complete Podman-based deployment story. Not yet verified by running `podman compose up` in this environment.


## 3. Design decisions that work well

| Decision | Rationale | Audit comment |
|----------|-----------|---------------|
| Rule-based intent classifier | No LLM latency for routing | Correct and fast; limits classifier expressiveness but acceptable |
| Parallel retrieval branches via LangGraph `Send` | Retrieval time ≈ slowest branch | Good for latency; verified in tests |
| BM25 corpus cached in memory, rebuilt on KB change | Avoids per-query rebuild cost (v1 flaw) | Tested (`test_bm25_index_is_reused_until_kb_changes`) |
| Answer cache keyed by `last_indexed_sha` | New commits invalidate stale answers | Correct cache-invalidation strategy |
| No LLM call when no evidence | Avoids hallucination on empty KB | Good correctness choice |
| Citation verification + `confidence: low` | Evidence traceability | Aligns with project's evidence-driven mandate |
| SQLite single file | No extra container | Fits single-server target |
| v1 kept in parallel | Baseline reproducibility | Strong academic/engineering practice |

## 4. Design decisions / gaps to address

| Gap | Location | Impact | Recommendation |
|-----|----------|--------|----------------|
| Multi-repository not supported | `backend/config.py` (`github_owner`/`github_repo` single values) | Can't serve multiple teams/repos | Add repo selection; scope retrieval by `repository` metadata |
| Single branch only | `github_branch` config | No branch isolation | Add branch context to cache keys and retrieval filters |
| Non-Python symbol parsing | `ingestion/chunkers.py` (`_python_chunks` uses `ast`) | Java/TS/Kotlin get generic windows only | Consider tree-sitter for major languages (optional) |
| Role not enforced per endpoint | `backend/auth.py`, routes | `developer` can access admin-only areas | Add `ensure_admin_user` dependency on sensitive routes |
| `depends_on: condition` under Podman Compose | `compose.yaml` | API may start before Chroma/Redis ready | Confirm by running; add retry/startup wait in api if needed |
| No Prometheus metrics endpoint | `rag/timing.py` stores to SQLite only | No external observability | Add `/metrics` or export to Prometheus (optional) |
| No cache-size / hit-rate metrics | `rag/cache.py`, `rag/pipeline.py` | Can't measure cache effectiveness | Log cache hits/misses; expose via `/api/metrics/latency` |
| Qodo Cover unmaintained | `.github/workflows/test-gen.yml` | May break | Pin commit SHA; monitor |

## 5. Conclusion

The architecture is sound, coherent, and appropriate for the stated scope (single-server, evidence-based RAG over code + history). The strongest elements are the incremental indexer, the hybrid retrieval with cached BM25 + RRF, the LangGraph workflow with citation verification, and the HMAC-signed webhook/incremental-update automation. No major redesign is required; the remaining work is environment setup, real runs, verification, and the gap items above — none of which require rewriting existing code.
