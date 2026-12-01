# FEATURE STATUS MATRIX — Repository History Assistant v2

**Status key:**
- **IMPLEMENTED** — Code exists.
- **TESTED** — Automated test exists and passes (reported in CI, 2026-11-26: 49 passed).
- **VERIFIED** — Functionality executed successfully in this environment.
- **PARTIAL** — Some functionality exists but is incomplete.
- **NOT IMPLEMENTED** — Functionality is missing.
- **BLOCKED** — Cannot verify due to a dependency or environment issue.

**Important:** This audit did **not** execute the application, run the test suite, or start the Podman stack in this environment. TESTED/VERIFIED claims below rely on the project's own CHECKLIST.md, docs/TESTING.md, and CI result notes (49 passed on 2026-11-26). Code presence alone is marked IMPLEMENTED, not VERIFIED.

---

## 1. Backend architecture and API routes

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| FastAPI app + lifespan | `backend/main.py` | IMPLEMENTED + TESTED | App factory, lifespan (warm-up, admin user, CORS), exception handler, v1+v2 routes | `tests/test_api.py`, `tests/test_api_v2.py` | Not run here | None apparent | Run pytest locally (Milestone 1) |
| `/api/health` | `backend/main.py` | IMPLEMENTED + TESTED | `{"status": "healthy"}` | `tests/test_api.py::test_health_endpoint_returns_healthy` | Not run here | None | — |
| `/api/health/ready` | `backend/main.py` | IMPLEMENTED + TESTED | Checks DB, cache, vector store; 200/503 | `tests/test_api_v2.py::test_health_and_ready` | Not run here | Readiness does not confirm LLM reachable | — |
| `/api/history` (v1) | `backend/main.py` | IMPLEMENTED + TESTED | Recent commits of own repo via `git log` | `tests/test_api.py` | Not run here | None | — |
| `/api/evaluation` (v1) | `backend/main.py` | IMPLEMENTED | Reads evaluation/results JSON files | — | Not run here | None | — |
| `/api/query` (v1-compatible) | `backend/main.py` | IMPLEMENTED + TESTED | Full JSON answer via v2 pipeline | `tests/test_api_v2.py::test_v1_query_endpoint_keeps_response_shape` | Not run here | None | — |
| `/api/chat` | `backend/routes/chat_routes.py` | IMPLEMENTED + TESTED | JSON answer with history + cache flag | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/chat/stream` (SSE) | `backend/routes/chat_routes.py` | IMPLEMENTED + TESTED | SSE events (status/evidence/token/done/error) | `tests/test_api_v2.py::test_chat_stream_sse` | Not run here | Client-side reconnect on drop | — |
| `/api/auth/register` | `backend/routes/auth_routes.py` | IMPLEMENTED + TESTED | Register, admin if first user, 409 on dup | `tests/test_api_v2.py::test_register_login_refresh_me` | Not run here | Email verification, password reset | — |
| `/api/auth/login` | `backend/routes/auth_routes.py` | IMPLEMENTED + TESTED | JWT pair, scrypt verify, rate limit | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/auth/refresh` | `backend/routes/auth_routes.py` | IMPLEMENTED + TESTED | Refresh token rotation | `tests/test_api_v2.py` | Not run here | Token revocation/blacklist | — |
| `/api/auth/me` | `backend/routes/auth_routes.py` | IMPLEMENTED + TESTED | Current user or anonymous | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/kb/status` | `backend/routes/kb_routes.py` | IMPLEMENTED + TESTED | Repo state, cache backend, recent jobs | `tests/test_api_v2.py::test_kb_status_reindex_and_commits` | Not run here | None | — |
| `/api/kb/reindex` | `backend/routes/kb_routes.py` | IMPLEMENTED + TESTED | Queues full/incremental job | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/commits` | `backend/routes/kb_routes.py` | IMPLEMENTED + TESTED | Commit timeline from Chroma metadata, file filter | `tests/test_api_v2.py` | Not run here | Pagination beyond `limit` cap | — |
| `/api/metrics/latency` | `backend/routes/kb_routes.py` | IMPLEMENTED + TESTED | P50/P95/P99 per stage, grouped | `tests/test_api_v2.py::test_feedback_and_latency_metrics` | Not run here | Persisted across restarts (in SQLite already) | — |
| `/api/feedback` | `backend/routes/chat_routes.py` | IMPLEMENTED + TESTED | 👍/👎 rating + comment | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/webhooks/github` | `backend/routes/webhook_routes.py` | IMPLEMENTED + TESTED | HMAC verify, dedup, push/PR/issue routing | `tests/test_api_v2.py` | Not run here | None | — |
| `/api/webhooks/ci` | `backend/routes/webhook_routes.py` | IMPLEMENTED + TESTED | HMAC verify, dedup, CI-triggered indexing | `tests/test_api_v2.py::test_ci_webhook` | Not run here | None | — |
| Static pages (`/`, `/app`) | `backend/main.py` | IMPLEMENTED + TESTED | Serves frontend/index.html and frontend/app.html | `tests/test_api_v2.py::test_v2_dashboard_page_served` | Not run here | None | — |


## 2. Git and GitHub ingestion

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Local git clone + sync | `ingestion/indexer.py` (`GitRepo`, `sync_clone`) | IMPLEMENTED + TESTED | Clone if missing, fetch/checkout branch, `head()`, `is_ancestor()` | `tests/test_indexing_v2.py` (real temp repo) | Not run here | Shallow clone option for large repos | Consider `--depth` for very large repos |
| Commit history + diffs | `ingestion/indexer.py` (`GitRepo.commits`, `file_diffs`) | IMPLEMENTED + TESTED | `git log` format, `git show --unified=2` per file | `tests/test_indexing_v2.py`, `tests/test_real_chroma.py` | Not run here | None | — |
| Changed-file detection (A/M/D/R) | `ingestion/indexer.py` (`GitRepo.changes`) | IMPLEMENTED + TESTED | `git diff --name-status -M old..new` | `tests/test_indexing_v2.py` | Not run here | Copy detection beyond rename (`-M`) | — |
| GitHub REST client (v2) | `ingestion/github_v2.py` (`GitHubAPI`) | IMPLEMENTED + TESTED | Pagination, rate-limit wait/retry, PR/issue chunks, linked issues | `tests/test_integrations_v2.py` (mocked httpx) | Not run here | None | — |
| GitHub client (v1) | `ingestion/github_client.py` (`GitHubClient`) | IMPLEMENTED | Repository, commits, PRs, issues, contents (urllib) | — | Not run here | Kept for v1 baseline | — |
| Git history (v1) | `ingestion/git_history.py` (`GitHistory`) | IMPLEMENTED | Commit diff/stat/changed files/file diff | — | Not run here | Kept for v1 baseline | — |
| Git repository (v1) | `ingestion/git_repository.py` (`GitRepository`) | IMPLEMENTED | Tracked files, commits, file history, summary | `tests/test_code_parser.py` (indirectly) | Not run here | Kept for v1 baseline | — |
| GitHub webhook ingestion | `backend/routes/webhook_routes.py` + `.github/workflows/kb-update.yml` | IMPLEMENTED + TESTED | HMAC-signed, dedup, queues indexing job | `tests/test_api_v2.py` | Not run here | Webhook delivery retry UI | — |

## 3. Code parsing and AST extraction

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Python AST parsing | `ingestion/code_parser.py` (`CodeParser`) | IMPLEMENTED + TESTED | Imports, classes, methods, functions with line ranges | `tests/test_code_parser.py` | Not run here | Python only | — |
| v2 code chunker | `ingestion/chunkers.py` (`_python_chunks`, `chunk_file`) | IMPLEMENTED + TESTED | Function/class chunks, large class split per method, module-level windows | `tests/test_indexing_v2.py::test_python_chunks_have_symbols_and_line_ranges` | Not run here | Non-Python symbol parsing | Java/TS/Kotlin AST would need tree-sitter |
| Markdown chunking | `ingestion/chunkers.py` (`_markdown_chunks`) | IMPLEMENTED + TESTED | Per-heading sections, windowed long sections | `tests/test_indexing_v2.py::test_markdown_and_config_classification` | Not run here | None | — |
| Config/window chunking | `ingestion/chunkers.py` (`_window_chunks`, `classify_file`) | IMPLEMENTED + TESTED | 60-line windows (10 overlap), language classification | `tests/test_indexing_v2.py` | Not run here | None | — |
| File filter (`should_index`) | `ingestion/chunkers.py` | IMPLEMENTED + TESTED | Skip dirs/files, size cap, extension/name allowlist | `tests/test_indexing_v2.py::test_should_index_skips_vendor_and_binaries` | Not run here | None | — |


## 4. Document processing and chunking

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Per-file commit diff chunks | `ingestion/chunkers.py` (`commit_chunks`) | IMPLEMENTED + TESTED | One chunk per changed file: message + diff (capped) | `tests/test_indexing_v2.py::test_commit_chunks_one_per_file` | Not run here | Diff truncation at 3000 chars documented | — |
| PR/issue document generation | `ingestion/github_v2.py` (`pull_request_chunk`, `issue_chunk`) | IMPLEMENTED + TESTED | Title, state, author, linked issues, files, comments | `tests/test_integrations_v2.py::test_github_pr_and_issue_chunks` | Not run here | PR diff content (only file list) | Consider including PR diff for review questions |
| Document generator (v1) | `ingestion/document_generator.py`, `knowledge_builder.py` | IMPLEMENTED | JSON output of code+commit documents | — | Not run here | v1 baseline only | — |

## 5. Embedding generation

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Ollama embeddings (batch) | `rag/embeddings.py` (`embed_texts`) | IMPLEMENTED + TESTED | `/api/embed` endpoint, batching 32, persistent httpx client | `tests/test_integrations_v2.py::test_embeddings_batch_and_query_cache` | Not run here | None | — |
| Query embedding + cache | `rag/embeddings.py` (`embed_query`) | IMPLEMENTED + TESTED | Cached by model+text, TTL 7 days | `tests/test_integrations_v2.py` | Not run here | Cache invalidation on model change | Key includes model already |
| Warm-up | `rag/embeddings.py` (`warm_up`), `backend/main.py:_warm_up` | IMPLEMENTED | Embeds "warm up" at startup; LLM invoke | — | Not run here | None | — |

## 6. ChromaDB / vector database

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Persistent + HTTP client | `rag/store.py` (`get_collection`) | IMPLEMENTED + TESTED | `PersistentClient` or `HttpClient`, `get_or_create_collection`, cosine space | `tests/test_real_chroma.py` (real ChromaDB) | Not run here | Collection migration/versioning | — |
| Metadata sanitization | `rag/store.py` (`sanitize_metadata`) | IMPLEMENTED | Scalars only, drops None | — | Not run here | None | — |
| Upsert with batching | `ingestion/indexer.py` (`_upsert`) | IMPLEMENTED + TESTED | Batch 64, skips existing IDs | `tests/test_indexing_v2.py` | Not run here | None | — |
| Delete by file / by ID | `ingestion/indexer.py` (`_delete_file`, `refresh_github_item`) | IMPLEMENTED + TESTED | `where` filter + `ids` delete | `tests/test_real_chroma.py` | Not run here | None | — |


## 7. Semantic retrieval

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Dense search (Chroma) | `rag/hybrid_v2.py` (`semantic_search`) | IMPLEMENTED + TESTED | Query embedding → `collection.query` with `where: source_type $in`, 4×k candidates | `tests/test_rag_v2.py::test_hybrid_search_filters_by_source_type`, `tests/test_real_chroma.py` | Not run here | None | — |
| LangChain retriever | `rag/lc_retriever.py` (`RepositoryRetriever`) | IMPLEMENTED + TESTED | Wraps HybridSearcher, returns LangChain Documents with metadata | `tests/test_rag_v2.py::test_langchain_retriever_returns_documents_with_metadata` | Not run here | None | — |
| v1 retriever (kept) | `rag/retriever.py`, `rag/hybrid_retriever.py` | IMPLEMENTED | Persistent Chroma, full-collection query per question | `tests/test_hybrid_retriever.py` | Not run here | Kept for baseline comparison | — |

## 8. BM25 and hybrid retrieval

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| BM25S corpus cache | `rag/hybrid_v2.py` (`_ensure_corpus`) | IMPLEMENTED + TESTED | Built once, reused until count changes | `tests/test_rag_v2.py::test_bm25_index_is_reused_until_kb_changes` | Not run here | None | — |
| Keyword search + source filter | `rag/hybrid_v2.py` (`keyword_search`) | IMPLEMENTED + TESTED | `limit*8` candidates, `source_type` filter, positive scores only | `tests/test_rag_v2.py` | Not run here | None | — |
| Weighted RRF | `rag/hybrid_retriever.py` (`reciprocal_rank_fusion`) | IMPLEMENTED + TESTED | Semantic weight 3.0, keyword weight 1.0, rrf_k 60 | `tests/test_hybrid_retriever.py` | Not run here | None | — |
| Hybrid search (v2) | `rag/hybrid_v2.py` (`HybridSearcher.search`) | IMPLEMENTED + TESTED | Dense + keyword + RRF, scores/ranks per result | `tests/test_rag_v2.py`, `tests/test_real_chroma.py` | Not run here | None | — |
| Embedding query cache | `rag/hybrid_v2.py` (`last_embedding_cache_hit`) | IMPLEMENTED | Tracks whether query embedding was cached | `tests/test_rag_v2.py` | Not run here | None | — |

## 9. LangChain and LangGraph workflows

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Intent classification | `rag/graph.py` (`classify_question`, `classify`) | IMPLEMENTED + TESTED | Rule-based (bug/history/pr_issue/docs/code), no LLM call | `tests/test_rag_v2.py::test_classifier_routes_intents` | Not run here | LLM-based fallback classifier | — |
| Parallel retrieval (fan-out) | `rag/graph.py` (`route`, `_make_retriever_node`) | IMPLEMENTED + TESTED | `Send` to retrieve_code/history/pr_issue based on plan | `tests/test_rag_v2.py::test_graph_runs_only_needed_retrievers` | Not run here | None | — |
| Evidence ranking/packing | `rag/graph.py` (`rank`, `pack_evidence`) | IMPLEMENTED + TESTED | Dedup, branch diversity, score fill, char budget | `tests/test_rag_v2.py::test_pack_evidence_keeps_branch_diversity_and_budget` | Not run here | None | — |
| Generation | `rag/graph.py` (`generate`) | IMPLEMENTED | Versioned prompt → LangChain chat model → StrOutputParser | `tests/test_rag_v2.py` | Not run here | Prompt A/B beyond version names | — |
| No-evidence short-circuit | `rag/graph.py` (`no_evidence`, `after_rank`) | IMPLEMENTED + TESTED | Insufficient-evidence answer, no LLM call | `tests/test_rag_v2.py::test_graph_without_evidence_does_not_call_llm` | Not run here | None | — |
| Citation verification | `rag/graph.py` (`verify`), `rag/evidence.py` (`check_citations`) | IMPLEMENTED + TESTED | `[E#]` existence + at-least-one citation rule | `tests/test_rag_v2.py::test_citation_check` | Not run here | No auto-regeneration on failure (by design) | — |
| Prompt versioning | `rag/prompts/__init__.py` + `prompt_for` | IMPLEMENTED | Intent → template file + version name | — | Not run here | `answer_v2.md` not yet created | Add per evaluation plan |
| Pipeline (cache→graph→log) | `rag/pipeline.py` (`answer_question`, `astream_answer`) | IMPLEMENTED + TESTED | Answer cache keyed by question+sha+model, SSE streaming, query logging | `tests/test_rag_v2.py::test_pipeline_caches_answers`, `test_streaming_emits_*` | Not run here | None | — |


## 10. LLM integrations and fallback mechanisms

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Ollama chat model | `rag/llm.py` (`_build`, `get_chat_model`) | IMPLEMENTED + TESTED | `ChatOllama`, temperature, num_ctx, keep_alive, timeout | `tests/test_integrations_v2.py::test_llm_provider_switch` | Not run here | None | — |
| OpenAI-compatible chat model | `rag/llm.py` | IMPLEMENTED + TESTED | `ChatOpenAI`, base URL, API key, streaming, fallback wrapper | `tests/test_integrations_v2.py` | Not run here | Missing key raises clear error (by design) | — |
| Fallback provider | `rag/llm.py` (`llm_fallback_provider`) | IMPLEMENTED + TESTED | `primary.with_fallbacks([fallback])` | `tests/test_integrations_v2.py` | Not run here | None | — |
| Langfuse tracing | `rag/llm.py` (`langfuse_callbacks`) | IMPLEMENTED | Optional `CallbackHandler` when keys set | — | Not run here | No traces exported if keys missing | — |
| Model warm-up at startup | `backend/main.py:_warm_up` | IMPLEMENTED | Embeddings + LLM invoke in background thread | — | Not run here | Warm-up failure is non-fatal | — |

## 11. Evidence retrieval and citation validation

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Evidence model | `rag/evidence.py` (`Evidence`) | IMPLEMENTED + TESTED | File/line/commit/PR/issue fields, `label`, `url` | `tests/test_rag_v2.py::test_from_retrieved_cleans_v1_none_strings` | Not run here | None | — |
| GitHub URL building | `rag/evidence.py` (`build_url`) | IMPLEMENTED + TESTED | Stored URL preferred; line anchors; commit links; invalid repo → None | `tests/test_rag_v2.py::test_evidence_urls_have_line_anchors` | Not run here | None | — |
| Retrieved → Evidence | `rag/evidence.py` (`from_retrieved`) | IMPLEMENTED + TESTED | Cleans `"None"` strings, score from hybrid_score or distance | `tests/test_rag_v2.py` | Not run here | None | — |
| Citation checker | `rag/evidence.py` (`check_citations`) | IMPLEMENTED + TESTED | `[E#]` regex, invalid detection, sufficient-evidence exception | `tests/test_rag_v2.py::test_citation_check` | Not run here | Faithfulness (answer grounded in cited text) not checked | Could add NLI-based faithfulness |

## 12. Bug investigation

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Bug intent classification | `rag/graph.py` (`_BUG` regex) | IMPLEMENTED + TESTED | Routes bug queries to code+history+PR branches | `tests/test_rag_v2.py::test_classifier_routes_intents` | Not run here | None | — |
| Bug prompt | `rag/prompts/bug_v1.md` | IMPLEMENTED | Ranked suspect commits with confidence, forbids unproven causality | — | Not run here | Prompt not yet read in detail (kept for baseline) | Review bug_v1.md content |
| Commit-diff evidence | `ingestion/chunkers.py` (`commit_chunks`) | IMPLEMENTED + TESTED | Message + per-file diff enables "what caused this bug" | `tests/test_indexing_v2.py` | Not run here | No explicit bug-introducing commit ranking beyond RRF score | — |
| Seeded-bug benchmark | — | NOT IMPLEMENTED | No test repo with known-introduced bugs | — | — | Required to prove root-cause quality | Add per COMPANY_VALUE_AND_COMPETITORS.md §5 |


## 13. PR and issue intelligence

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| PR chunks (files, linked issues) | `ingestion/github_v2.py` (`pull_request_chunk`) | IMPLEMENTED + TESTED | Changed files, linked issue refs, state, author, dates | `tests/test_integrations_v2.py` | Not run here | PR diff content not indexed | — |
| Issue chunks (comments, labels) | `ingestion/github_v2.py` (`issue_chunk`) | IMPLEMENTED + TESTED | First comments, labels, state, author | `tests/test_integrations_v2.py` | Not run here | All-comment pagination capped at 10 | — |
| PR/issue intent | `rag/graph.py` (`_PR_ISSUE` regex) | IMPLEMENTED + TESTED | Routes to pr_issue+history branches | `tests/test_rag_v2.py::test_classifier_routes_intents` | Not run here | None | — |
| PR webhook refresh | `backend/routes/webhook_routes.py` + `indexer.refresh_github_item` | IMPLEMENTED + TESTED | Re-indexes single PR/issue on webhook | `tests/test_api_v2.py::test_issue_and_pr_events_refresh_one_item` | Not run here | None | — |

## 14. Incremental indexing

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Full index | `ingestion/indexer.py` (`full_index`) | IMPLEMENTED + TESTED | Sync clone, all files, commits (max 300), GitHub items | `tests/test_indexing_v2.py::test_full_then_incremental_only_touches_changed_files` | Not run here | None | — |
| Incremental (A/M/D/R) | `ingestion/indexer.py` (`incremental_index`) | IMPLEMENTED + TESTED | `git diff --name-status -M`, re-chunk changed files, delete stale, index new commits | `tests/test_indexing_v2.py` | Not run here | None | — |
| No-op incremental embeds nothing | `ingestion/indexer.py` | IMPLEMENTED + TESTED | `last == head` → no changes, embeds 0 | `tests/test_indexing_v2.py::test_incremental_without_changes_embeds_nothing` | Not run here | None | — |
| Full-index fallback on rewrite | `ingestion/indexer.py` (`is_ancestor` check) | IMPLEMENTED + TESTED | Falls back to full if `last` not ancestor of `head` | `tests/test_indexing_v2.py::test_incremental_falls_back_to_full_when_never_indexed` | Not run here | None | — |
| Only-changed-chunk re-embed | `ingestion/indexer.py` (`_index_file`) | IMPLEMENTED + TESTED | Content-hashed chunk IDs, stale deletion | `tests/test_indexing_v2.py::test_modified_file_reembeds_only_changed_functions` | Not run here | None | — |
| GitHub item refresh | `ingestion/indexer.py` (`refresh_github_item`) | IMPLEMENTED | Re-index single PR/issue by number | — | Not run here | None | — |
| BM25 invalidation on change | `backend/jobs.py` (`get_searcher().invalidate()`) | IMPLEMENTED | Called after each job succeeds | — | Not run here | None | — |
| Answer cache invalidation | `rag/pipeline.py` (`_cache_key` includes `last_indexed_sha`) | IMPLEMENTED | New commit → new cache key | — | Not run here | None | — |

## 15. GitHub webhooks

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| GitHub webhook endpoint | `backend/routes/webhook_routes.py` | IMPLEMENTED + TESTED | HMAC-SHA256, dedup by `X-GitHub-Delivery`, repo/branch filter | `tests/test_api_v2.py` | Not run here | None | — |
| CI webhook endpoint | `backend/routes/webhook_routes.py` | IMPLEMENTED + TESTED | HMAC-SHA256, dedup by `X-Delivery-Id` | `tests/test_api_v2.py::test_ci_webhook` | Not run here | None | — |
| Webhook secret validation | `verify_signature` | IMPLEMENTED + TESTED | 503 if secret not configured, 401 if bad signature | `tests/test_api_v2.py::test_webhook_without_secret_configured` | Not run here | None | — |
| Background jobs + retries | `backend/jobs.py` (`run_job`) | IMPLEMENTED + TESTED | 3 attempts, exponential backoff, job status in SQLite | `tests/test_api_v2.py` | Not run here | None | — |
| kb-update.yml workflow | `.github/workflows/kb-update.yml` | IMPLEMENTED | Signed POST to `/api/webhooks/ci` on push/PR/issue | — | Not run here | Requires `KB_API_URL`/`KB_WEBHOOK_SECRET` in target repo | Configure in target repo |


## 16. Authentication and authorization

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| JWT access + refresh tokens | `backend/auth.py` | IMPLEMENTED + TESTED | HS256, 30-min access, 7-day refresh, jti | `tests/test_api_v2.py` | Not run here | Token revocation | — |
| scrypt password hashing | `backend/auth.py` | IMPLEMENTED + TESTED | Memory-hard parameters (2^14, 8, 1) | `tests/test_api_v2.py` | Not run here | None | — |
| Login rate limit | `backend/auth.py` (`LoginRateLimiter`) | IMPLEMENTED + TESTED | Sliding window per client IP | `tests/test_api_v2.py::test_login_rate_limit` | Not run here | Distributed (Redis) rate limit | — |
| `AUTH_REQUIRED` toggle | `backend/auth.py` (`current_user`) | IMPLEMENTED + TESTED | Anonymous allowed in dev; enforced in prod | `tests/test_api_v2.py::test_auth_required_blocks_anonymous` | Not run here | None | — |
| Admin user bootstrap | `backend/auth.py` (`ensure_admin_user`) | IMPLEMENTED | From `ADMIN_USERNAME`/`ADMIN_PASSWORD` if no users | — | Not run here | None | — |
| Role-based access | `backend/routes/auth_routes.py` | PARTIAL | `admin`/`developer` roles stored, not enforced per endpoint | — | Not run here | Admin-only endpoints not enforced | Add `ensure_admin_user` dependency where needed |

## 17. Caching and performance tracking

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Answer cache | `rag/cache.py` (`Cache`, `MemoryCache`) | IMPLEMENTED + TESTED | Redis with in-memory fallback, TTL, LRU eviction | `tests/test_integrations_v2.py::test_redis_cache_roundtrip`, `tests/test_rag_v2.py::test_pipeline_caches_answers` | Not run here | Cache size metrics | — |
| Query-embedding cache | `rag/embeddings.py` (`embed_query`) | IMPLEMENTED + TESTED | Cached by model + normalized text, TTL 7 days | `tests/test_integrations_v2.py` | Not run here | None | — |
| BM25 corpus cache | `rag/hybrid_v2.py` (`_ensure_corpus`) | IMPLEMENTED + TESTED | Rebuilt only when chunk count changes | `tests/test_rag_v2.py` | Not run here | None | — |
| Persistent clients | `rag/embeddings.py` (`_http`), `rag/store.py` | IMPLEMENTED | Reused httpx.Client and Chroma collection | — | Not run here | None | — |
| Per-stage timings | `rag/timing.py` (`StageTimer`), `backend/routes/kb_routes.py` | IMPLEMENTED + TESTED | P50/P95/P99 per stage from SQLite `query_logs` | `tests/test_rag_v2.py::test_percentiles` | Not run here | Export to Prometheus | — |
| Query logging | `database/db.py` (`log_query`, `recent_timings`) | IMPLEMENTED + TESTED | Intent, model, cache_hit, evidence_count, timings | `tests/test_api_v2.py` | Not run here | None | — |

## 18. Evaluation scripts and datasets

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| v1 questions + runner | `evaluation/questions.json`, `run_evaluation.py` | IMPLEMENTED | 20 tech questions, v1 baseline comparison | — | Not run here (Phase-0 results exist) | None | — |
| Latency benchmark | `evaluation/latency_benchmark.py` | IMPLEMENTED | P50/P95/P99 per stage, client TTFT, JSON results | — | Not run here | Requires running stack + real model | Run in Milestone 3 |
| v2 evaluation runner | `evaluation/run_eval_v2.py` | IMPLEMENTED | Source hit, citation validity, keyword coverage, latency | — | Not run here | Requires running stack + real model | Run in Milestone 3 |
| v2 questions dataset | `evaluation/questions_v2.example.json` | PARTIAL | Example template only; no `questions_v2.json` | — | — | Must be filled with verified repo questions | Create verified `questions_v2.json` |
| Result storage | `evaluation/common_v2.py` (`write_result`) | IMPLEMENTED | Timestamped JSON to `evaluation/results/` | — | Not run here | None | — |
| v1 baseline results | `evaluation/results/phase0_windows_*.json`, `baseline_metrics.json` | VERIFIED (v1) | Phase-0: 20/20 success, 90% hit, 11.88 s avg on Windows | docs/V1_BASELINE.md | Verified on project PC (v1) | v2 results pending | — |


## 19. Automated tests

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| pytest suite | `tests/` | IMPLEMENTED + TESTED | 49 tests, fakes (deterministic embedder, fake Chroma, fake LLM, fakeredis, mocked httpx) | `tests/*.py` | Not run here (CI: 49 passed 2026-11-26) | None | Run pytest locally |
| ruff lint | `pyproject.toml` (`[tool.ruff]`) | IMPLEMENTED | E, F, W, I, UP, B; CI runs `ruff check .` | `.github/workflows/ci.yml` | Not run here | None | — |
| Coverage | `tests/` + CI | IMPLEMENTED | `--cov=backend --cov=rag --cov=ingestion --cov=database` | `.github/workflows/ci.yml` | Not run here | Coverage gate not enforced | — |
| Real ChromaDB test | `tests/test_real_chroma.py` | IMPLEMENTED + TESTED | Indexer + hybrid search against real ChromaDB | `tests/test_real_chroma.py` | Not run here | None | — |
| Qodo test generation | `.github/workflows/test-gen.yml` | IMPLEMENTED | Qodo Cover, coverage before/after, draft PR | — | Not run here | Requires OPENAI_API_KEY; results table pending | Run in Milestone 5 |

## 20. GitHub Actions workflows

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| CI (lint+test+container smoke) | `.github/workflows/ci.yml` | IMPLEMENTED | Python 3.12, ruff, pytest+coverage, Podman build + smoke test | — | Not run here | None | Push to GitHub (Milestone 2) |
| Security (gitleaks, pip-audit, Trivy) | `.github/workflows/security.yml` | IMPLEMENTED | Weekly + on push; Trivy exit-code 0 (report only) | — | Not run here | None | Push to GitHub (Milestone 2) |
| Build → GHCR | `.github/workflows/build.yml` | IMPLEMENTED | Buildah/Podman, OCI, tags by SHA | — | Not run here | None | — |
| Deploy (approval-gated) | `.github/workflows/deploy.yml` | IMPLEMENTED | `production` environment, rollback, HTTPS smoke test | — | Not run here | Requires deploy secrets + server | Milestone 6 |
| KB update | `.github/workflows/kb-update.yml` | IMPLEMENTED | Signed webhook on push/PR/issue | — | Not run here | Requires target-repo secrets | Configure target repo |
| Sweep-equivalent (issue→draft PR) | `.github/workflows/issue-to-pr.yml` | IMPLEMENTED | Claude Code action, `ai-fix` label, draft PR only | — | Not run here | Requires ANTHROPIC_API_KEY | Milestone 5 |
| AI test generation | `.github/workflows/test-gen.yml` | IMPLEMENTED | Qodo Cover on `ai-tests` label or dispatch | — | Not run here | Requires OPENAI_API_KEY | Milestone 5 |
| AI PR review | `.github/workflows/ai-review.yml` | IMPLEMENTED | Qodo PR-Agent describe + review | — | Not run here | Requires OPENAI_API_KEY | — |

## 21. Android source code

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| App source (Kotlin + Compose) | `android/app/src/main/java/com/rha/assistant/` | IMPLEMENTED | MainActivity, ApiService, Models, Repository, AppViewModel, SseParser, Screens, Theme, data/ui packages | `android/app/src/test/java/.../SseParserTest.kt` | Not compiled here | None apparent in source | Build in Android Studio (Milestone 4) |
| Gradle config | `android/build.gradle.kts`, `app/build.gradle.kts`, `settings.gradle.kts`, `gradle-wrapper.properties` | IMPLEMENTED | Compose BOM 2024.09, Retrofit+OkHttp+SSE, DataStore, minSdk 26/targetSdk 34, compileSdk 34 | `ci.yml` android job | Not run here | Gradle wrapper not yet generated (`gradle wrapper`) | Generate wrapper / build |
| Manifest + network config | `AndroidManifest.xml`, `res/xml/network_security_config*.xml` | IMPLEMENTED | INTERNET permission, cleartext debug only to 10.0.2.2/localhost | — | Not run here | None | — |
| Unit tests | `android/app/src/test/` | IMPLEMENTED | SseParserTest | `SseParserTest.kt` | Not run here | Limited test coverage | Expand tests |

## 22. Existing web dashboard

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| v2 dashboard | `frontend/app.html` | IMPLEMENTED | Login, Ask (SSE streaming), Commits, KB, Latency, Eval tabs; evidence chips with links; feedback | `tests/test_api_v2.py::test_v2_dashboard_page_served` | Playwright run in build env (reported, no console errors) | None apparent | — |
| v1 dashboard | `frontend/index.html` | IMPLEMENTED | Single-page ask/answer with evidence cards | — | Not run here | Kept for baseline | — |
| OpenAPI docs | Auto via FastAPI | IMPLEMENTED | `/api/docs` | — | Not run here | None | — |


## 23. Qodo / AI-assisted testing integration

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Qodo Cover test generation | `.github/workflows/test-gen.yml` | IMPLEMENTED | Coverage before/after, draft PR, results summary via `scripts/coverage_summary.py` | — | Not run here | Requires OPENAI_API_KEY; results table pending in TESTING.md | Run in Milestone 5 |
| Qodo PR-Agent review | `.github/workflows/ai-review.yml` | IMPLEMENTED | PR describe + review comments | — | Not run here | Requires OPENAI_API_KEY | — |
| Human-in-the-loop | `issue-to-pr.yml`, `test-gen.yml` | IMPLEMENTED | Draft PRs only; nothing auto-merged; human review required | — | Not run here | None | — |

## 24. Podman Containerfiles and Compose configurations

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Containerfile | `Containerfile` | IMPLEMENTED | Python 3.12.9-slim, git, non-root appuser, HEALTHCHECK, EXPOSE 8000, pinned deps | `.github/workflows/ci.yml` (container job) | Not run here | None | `podman compose up` (Milestone 1) |
| Base compose | `compose.yaml` | IMPLEMENTED | api + chromadb + redis, volumes, health checks, restart policies, resource limits, networks | — | Not run here | `depends_on` conditions under Podman Compose unconfirmed | Confirm in Milestone 1 |
| Dev compose | `compose.dev.yaml` | IMPLEMENTED | Ports 8000/8001, Ollama via `host.containers.internal`, development env | — | Not run here | None | — |
| Prod compose | `compose.prod.yaml` | IMPLEMENTED | Caddy HTTPS, Ollama container, `ollama-pull` job, production env, `AUTH_REQUIRED=true` | — | Not run here | Requires server + domain + secrets | Milestone 6 |
| `.containerignore` | `.containerignore` | IMPLEMENTED | Excludes `.venv`, `android`, `data`, etc. | — | Not run here | None | — |

## 25. Monitoring and Langfuse integration

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Langfuse callbacks | `rag/llm.py` (`langfuse_callbacks`) | IMPLEMENTED | Optional `CallbackHandler` when public/secret keys set | — | Not run here | No traces if keys missing | Configure keys for observability |
| Latency dashboard tab | `frontend/app.html` | IMPLEMENTED | P50/P95/P99 per stage from `/api/metrics/latency` | — | Not run here | None | — |
| Metrics API | `backend/routes/kb_routes.py` (`/api/metrics/latency`) | IMPLEMENTED + TESTED | Grouped by all/cached/uncached/model | `tests/test_api_v2.py::test_feedback_and_latency_metrics` | Not run here | Prometheus export | — |
| Structured JSON logging | `backend/logging_setup.py` | IMPLEMENTED | `request_id` per request, JSON lines, `x-response-time-ms` header | — | Not run here | Log aggregation/rotation | — |
| Health/readiness | `backend/main.py` | IMPLEMENTED + TESTED | `/api/health`, `/api/health/ready` | `tests/test_api.py`, `tests/test_api_v2.py` | Not run here | Container HEALTHCHECK hits `/api/health` only | — |


## 26. Logging, error handling and security

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| Structured JSON logging | `backend/logging_setup.py` | IMPLEMENTED | Request ID middleware, JSON formatter | — | Not run here | None | — |
| Global exception handler | `backend/main.py` | IMPLEMENTED | 500 with `detail`, logs exception | — | Not run here | None | — |
| Webhook HMAC verification | `backend/routes/webhook_routes.py` | IMPLEMENTED + TESTED | SHA256, constant-time compare | `tests/test_api_v2.py` | Not run here | None | — |
| Request body size cap | `backend/routes/webhook_routes.py` (`MAX_BODY`) | IMPLEMENTED | 5 MB limit → 413 | — | Not run here | None | — |
| Security headers | `backend/logging_setup.py` (`RequestIdMiddleware`) | IMPLEMENTED | `x-content-type-options: nosniff` | — | Not run here | CSP, HSTS (Caddy handles HTTPS) | — |
| gitleaks / pip-audit / Trivy | `.github/workflows/security.yml` | IMPLEMENTED | Secret scan, dependency audit, image scan | — | Not run here | Trivy exit-code 0 (report only) | Consider exit-code 1 to block |
| Secrets only in `.env`/GitHub Secrets | `.env.example`, AGENTS.md rule 5 | IMPLEMENTED (policy) | No secrets committed; `.env.example` has placeholders | — | Not run here | None | — |
| `.gitignore` | `.gitignore` | IMPLEMENTED | Excludes `.env`, `__pycache__`, `data`, `*.sqlite` | — | Not run here | Verify `.env` not tracked | — |

## 27. Android source code

(Covered in section 21 — Kotlin + Jetpack Compose app; not compiled; Retrofit + OkHttp SSE; DataStore token storage.)

## 28. Existing web dashboard

(Covered in section 22 — v2 `/app` and v1 `/` dashboards.)

## 29. Deployment scripts and documentation

| Feature | File paths | Status | Existing implementation | Test file | Verification result | Missing functionality | Recommended next action |
|---------|------------|--------|------------------------|-----------|---------------------|----------------------|-------------------------|
| deploy.sh | `deploy/deploy.sh` | IMPLEMENTED | Pull image, restart, rollback if unhealthy | — | Not run here | Requires server + secrets | Milestone 6 |
| backup.sh / restore.sh | `deploy/backup.sh`, `deploy/restore.sh` | IMPLEMENTED | Backup SQLite + Chroma + Redis volumes | — | Not run here | Restore drill not performed | Perform restore drill |
| systemd unit | `deploy/rha.service` | IMPLEMENTED | Rootless Podman user service at boot | — | Not run here | None | — |
| Caddyfile | `deploy/Caddyfile` | IMPLEMENTED | HTTPS reverse proxy to api | — | Not run here | Requires domain + DNS | Milestone 6 |
| DEPLOYMENT.md | `docs/DEPLOYMENT.md` | IMPLEMENTED | Local + live server instructions, security checklist | — | Not run here | None | — |
| .env.example | `.env.example` | IMPLEMENTED | Fully documented settings with comments | — | Not run here | `.env` must be created by user | Milestone 1 |

## Summary of statuses

- **IMPLEMENTED + TESTED (code + tests exist):** ~70 features across backend, RAG, ingestion, retrieval, auth, webhooks, caching, tests.
- **IMPLEMENTED only (not yet run in this environment):** Podman stack, real-model LLM, Android build, CI workflows on GitHub, deploy scripts, backup/restore drill.
- **PARTIAL:** Role-based access (not enforced per endpoint), v2 questions dataset (template only).
- **NOT IMPLEMENTED:** Multi-repository API/UI, multi-language symbol parsing (non-Python), enterprise SSO, Slack/Jira integrations, seeded-bug benchmark, Prometheus export, `questions_v2.json`.
- **BLOCKED:** None fundamentally; all items are blocked only by environment setup (Podman, Ollama, Android SDK, API keys, server) — none require code changes to unblock.
