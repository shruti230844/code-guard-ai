# REQUIREMENTS GAP ANALYSIS — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Audit date:** 2026-11-27  
**Focus:** Suitability for real software development teams (company-oriented requirements).

**Method:** Each requirement is assessed against the actual source code (not README claims). Gaps are practical and framed around what a real engineering team would need.

---

## 1. Multi-repository support

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Index and query multiple repositories | `backend/config.py` has single `github_owner`/`github_repo`/`github_branch`. `database.db.repo_state` table is keyed by `repository` (partially prepared). | No API to select/switch repositories; retrieval has no repo scoping beyond metadata. | Add a repository registry, per-repo config, and scope Chroma queries + cache keys by `repository`. Keep single-repo as the default. |
| Per-repo credentials/tokens | Single `GITHUB_TOKEN` for one repo. | No per-repo token store. | Store per-repo tokens in the DB or `.env`-style mapping; scope GitHub API calls accordingly. |
| Cross-repo questions | Not supported. | "Which of my repos introduced this behavior?" cannot be answered. | Defer — single-repo is the current target; add only if multi-repo is a confirmed need. |

**Verdict:** PARTIAL. Prepared at the DB schema level but not exposed via API/UI. Not a blocker for a single team, but a real gap for a platform serving many repos.

---

## 2. Multi-language code intelligence

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Symbol-level parsing for multiple languages | `ingestion/chunkers.py` uses Python `ast` for symbol-level chunks; all other languages fall back to 60-line windows. | Java, TypeScript, Kotlin, Go, Rust, etc. get generic line windows without symbol/line-range metadata, reducing citation precision. | Add tree-sitter or language-specific AST parsing for the team's main languages (start with TypeScript/Java if used). Keep Python AST as-is. |
| Language detection | `classify_file()` maps extensions to languages. | Reasonable coverage of extensions. | None needed for detection; only parsing depth is the gap. |

**Verdict:** PARTIAL. Python is well supported; other languages are acceptable but not symbol-precise. Acceptable for a Python-heavy team; gap for polyglot teams.

---

## 3. Repository and branch isolation

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Branch isolation | Single `github_branch` in config; commit chunks carry `commit_sha` but queries are not filtered by branch. | No way to index or query multiple branches of the same repo. | Add `branch` to retrieval filters and cache keys; allow branch selection in the UI/API. |
| Per-user or per-team repo scoping | No multi-tenancy; all users see the same KB. | Not suitable as a shared team platform without isolation. | Add tenant/repo scoping to Chroma metadata + SQLite rows; enforce in retrieval. |

**Verdict:** PARTIAL / NOT IMPLEMENTED for multi-branch. Single branch is the target; branch isolation is a real gap for teams working on feature branches.


## 4. GitHub App integration and permissions

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| GitHub App (installation-based auth) | Uses a fine-grained PAT (`GITHUB_TOKEN`) + webhook secret (`GITHUB_WEBHOOK_SECRET`). | No GitHub App flow, no installation token rotation, no least-privilege scoping beyond the PAT's own scopes. | Evaluate migrating to a GitHub App for the live server (better security, no personal token). |
| Webhook event types | Push, PR, issues, issue_comment handled. | No `pull_request_review`, `pull_request_review_comment`, `release` events. | Add review events if PR-intelligence needs them. |
| Webhook signature verification | HMAC-SHA256, dedup by delivery id. | Implemented correctly. | None. |

**Verdict:** IMPLEMENTED for PAT-based access. GitHub App migration is a security hardening item, not a blocker.

## 5. Large repository scalability

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Incremental indexing (only changed files) | Fully implemented in `ingestion/indexer.py`; tested with real git repo. | None for the indexing path. | None. |
| Large file handling | `MAX_FILE_BYTES=200_000`; binary/skip filters in `chunkers.py`. | Very large files (>200 KB) are skipped entirely. | Document the limit; optional: index large files with windows only (no embed) for metadata search. |
| Full-repo clone for indexing | Clone into `data/repos`. | Clone+full index can be slow for very large repos; no shallow-clone option. | Add `--depth` shallow clone option for full_index when history depth isn't needed. |
| BM25 corpus in memory | Entire corpus loaded into `_ids`/`_docs`/`_metas`. | Memory usage grows with KB size; could be large for huge repos. | Monitor memory; consider on-disk BM25 or sharding if corpus exceeds ~100k chunks. |
| Chroma query candidate limit | Dense search limited to `4×k` candidates. | Good — avoids full-collection scan per query. | None. |

**Verdict:** IMPLEMENTED for incremental indexing. Memory-based BM25 and full-clone are scalability concerns for very large repos but manageable for team-scale repos.

## 6. Incremental indexing reliability

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| A/M/D/R change detection | `git diff --name-status -M old..new`. | Implemented and tested. | None. |
| History rewrite / force-push fallback | `is_ancestor(last, head)` check falls back to full index. | Implemented and tested. | None. |
| Unchanged chunks not re-embedded | Content-hashed chunk IDs; `_upsert` skips existing IDs. | Implemented and tested. | None. |
| Stale chunk deletion | `_delete_file` + stale ID deletion in `_index_file`. | Implemented and tested. | None. |
| Job retries + backoff | `backend/jobs.py` (`run_job`): 3 attempts, exponential backoff. | Implemented. | None. |
| BM25 cache invalidation | `get_searcher().invalidate()` called after each job. | Implemented. | None. |
| Answer cache invalidation | Cache key includes `last_indexed_sha`. | Implemented. | None. |

**Verdict:** IMPLEMENTED and TESTED. This is the strongest reliability area. No gaps identified.


## 7. Evidence accuracy

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| File + line range citations | `Evidence` model has `file_path`, `start_line`, `end_line`, `symbol`; `build_url` adds `#L{start}-L{end}`. | Implemented and tested. | None. |
| Commit SHA + PR/issue references | `commit_sha`, `number`, `source_type` fields; GitHub URLs generated. | Implemented and tested. | None. |
| Citation validation | `check_citations()` validates `[E#]` existence and requires ≥1 citation when evidence exists. | Implemented and tested. | Faithfulness (answer grounded in cited text) is NOT checked. Consider an NLI/entailment check. |
| "No unproven causality" | Bug prompt forbids claiming cause without proof (per ARCHITECTURE.md). | Policy stated; prompt content not deeply audited. | Review `bug_v1.md` to confirm the no-unproven-causality rule is enforced in the prompt text. |
| Evidence sufficiency | No-evidence short-circuit returns "insufficient evidence" without calling LLM. | Implemented and tested. | None. |

**Verdict:** IMPLEMENTED and TESTED for citation structure and validation. Faithfulness checking is a meaningful gap for high-stakes bug/root-cause answers.

## 8. Bug investigation quality

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| "What caused this bug?" | Bug intent routes to code+history+PR branches; commit-diff chunks indexed. | Implemented at retrieval level. | No explicit bug-introducing-commit ranking beyond RRF score. |
| Ranked suspect commits with confidence | Stated in ARCHITECTURE.md / PROFESSOR_REQUIREMENTS. | `bug_v1.md` prompt exists; not deeply audited. | Confirm prompt text implements confidence-level ranking. |
| Seeded-bug benchmark | None. | **NOT IMPLEMENTED.** Cannot objectively prove root-cause quality. | Create a test repo with known-introduced bugs; measure whether the fix/introducing commit ranks in top-3 (per COMPANY_VALUE_AND_COMPETITORS.md §5). |

**Verdict:** PARTIAL. Retrieval supports bug investigation; objective quality benchmark is missing.

## 9. PR impact analysis

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| "Which modules might be affected?" | PR chunks index changed files; retrieval can surface PRs touching a file. | No dedicated impact analysis (e.g., dependency graph, test selection based on changed files). | Add changed-file → affected-module mapping if the team needs PR impact. Currently relies on semantic retrieval. |
| "Which PRs changed feature X?" | PR/issue retrieval supports this. | Implemented at retrieval level. | None. |

**Verdict:** PARTIAL. Basic PR retrieval exists; no dedicated impact/dependency analysis.


## 10. Automated test recommendations

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| "What tests should be written for this code?" | No feature to recommend tests for indexed repository code. Qodo Cover runs on the project's *own* source, not user repos. | **NOT IMPLEMENTED.** | Defer — this is a product feature, not core RAG. Can be added later. |

**Verdict:** NOT IMPLEMENTED. Not core to the RAG assistant; a future enhancement.

## 11. CI/CD integration

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| CI pipeline | `ci.yml` (lint + pytest + coverage + container smoke). | Implemented; not yet run against this fork. | Push to GitHub (Milestone 2). |
| Auto KB update on push/PR/issue | `kb-update.yml` + webhook endpoint. | Implemented; requires target-repo secrets. | Configure in the target repository. |
| Deploy with approval | `deploy.yml` (approval-gated, rollback, smoke test). | Implemented; requires deploy secrets + server. | Milestone 6 (user approval needed). |
| AI issue → draft PR (Sweep-equivalent) | `issue-to-pr.yml` (Claude Code, draft PR only). | Implemented; requires ANTHROPIC_API_KEY. | Milestone 5. |
| AI test generation + PR review | `test-gen.yml`, `ai-review.yml`. | Implemented; requires OPENAI_API_KEY. | Milestone 5. |

**Verdict:** IMPLEMENTED (coded). Needs execution and secrets configuration.

## 12. Security and auditability

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Authentication (JWT + refresh) | `backend/auth.py` — scrypt, HS256, access+refresh. | Implemented and tested. | None. |
| Authorization / roles | `admin`/`developer` stored, not enforced per endpoint. | **PARTIAL.** | Add `ensure_admin_user` dependency on admin routes. |
| Login rate limiting | Sliding window per IP. | Implemented and tested. | None. |
| Webhook HMAC verification | SHA256, constant-time compare, dedup. | Implemented and tested. | None. |
| Secret management | `.env` only; `.env.example` placeholders; AGENTS.md rule. | Implemented (policy). | Verify `.env` is in `.gitignore`. |
| Security scanning | gitleaks, pip-audit, Trivy in `security.yml`. | Implemented (Trivy report-only, exit-code 0). | Consider exit-code 1 to block on CRITICAL/HIGH. |
| Audit trail | `jobs`, `webhook_deliveries`, `query_logs`, `feedback` tables in SQLite. | Implemented. | None. |
| CORS | Configurable origins; empty = same-origin only. | Implemented. | None. |

**Verdict:** Mostly IMPLEMENTED and TESTED. Role enforcement per endpoint is the main gap.

## 13. Concurrent users

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Concurrent users | SQLite single file + thread-safe wrapper; single-worker uvicorn assumed. | SQLite write locking under concurrent writes; in-memory BM25/answer caches per process. | For a small team this is fine. For many concurrent users, move to PostgreSQL + a shared cache (Redis already optional). |
| Multi-worker | Module-level singletons are per-process. | Not multi-worker safe for caches. | Use Redis as the shared cache and avoid in-memory caches in multi-worker mode. |

**Verdict:** PARTIAL. Suitable for a small team/single server; not a multi-tenant SaaS architecture.


## 14. Observability

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Per-stage latency (P50/P95/P99) | `rag/timing.py`, `/api/metrics/latency`, logged to `query_logs`. | Implemented and tested. | None. |
| Time to first token | Recorded in pipeline + SSE. | Implemented. | None. |
| Token usage / inference cost | Not tracked. | **NOT IMPLEMENTED.** | Log LLM input/output tokens; compute cost per query. |
| Distributed tracing | Langfuse optional callback (when keys set). | Implemented (optional). | None if Langfuse configured. |
| Prometheus metrics endpoint | None. | **NOT IMPLEMENTED.** | Add `/metrics` for scrap (optional). |
| Structured logs with request ID | `logging_setup.py`. | Implemented. | Add log rotation/aggregation for the live server. |

**Verdict:** PARTIAL. Latency observability is strong; cost/token tracking and Prometheus are missing.

## 15. Latency and inference cost

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Streaming (SSE) + TTFT | `/api/chat/stream`, `ttft_ms`. | Implemented and tested. | None. |
| Fast hosted model + local fallback | `rag/llm.py` provider switch + fallback. | Implemented and tested. | None. |
| Answer + embedding cache | Redis + in-memory fallback. | Implemented and tested. | None. |
| Warm-up + keep_alive | `backend/main.py:_warm_up`, Ollama `keep_alive`. | Implemented. | None. |
| Cost measurement | None. | **NOT IMPLEMENTED.** | Track tokens × provider price; surface cost in dashboard. |
| Baseline vs optimized experiment | v1 baseline (37.11 s) documented; v2 results pending. | v2 not yet measured. | Run `latency_benchmark.py` + `run_eval_v2.py` (Milestone 3). |

**Verdict:** PARTIAL. Architecture supports low latency; cost measurement and the actual v2 vs v1 experiment are pending.

## 16. Cloud deployment and recovery

| Requirement | Current state | Gap | Recommended improvement |
|-------------|--------------|-----|-------------------------|
| Podman containers | `Containerfile` + `compose*.yaml` (+ prod overrides). | Implemented; not run in this environment. | `podman compose up` (Milestone 1). |
| HTTPS (Caddy + Let's Encrypt) | `compose.prod.yaml` + `deploy/Caddyfile`. | Implemented; requires domain + DNS. | Milestone 6. |
| Persistent volumes | `app_data`, `chroma_data`, `redis_data`, `ollama_models`, `caddy_data`. | Implemented. | None. |
| Health checks | Container HEALTHCHECK + `/api/health/ready` + Redis healthcheck. | Implemented. | Confirm `depends_on` conditions under Podman Compose. |
| Restart policies | `unless-stopped`. | Implemented. | None. |
| Resource limits | CPU/memory limits in `deploy:` sections. | Implemented. | None. |
| Backup / restore | `deploy/backup.sh`, `deploy/restore.sh`. | Implemented; restore drill not performed. | Perform and document a restore drill. |
| Systemd service | `deploy/rha.service` (rootless user service). | Implemented. | None. |
| Rollback on unhealthy deploy | `deploy/deploy.sh` (per DEPLOYMENT.md). | Implemented (documented). | Not run here. |

**Verdict:** IMPLEMENTED (coded and documented). Requires a server, domain, and user approval to execute (Milestone 6).

## 17. Summary of gaps by category

| Category | Key gaps | Blocker? |
|----------|----------|----------|
| Multi-repository | No repo selection API/UI; single config values | No (single-team target) |
| Multi-language | Symbol parsing is Python-only | No for Python teams |
| Branch isolation | Single branch only | No for main-branch workflows |
| GitHub App | PAT used instead of GitHub App | No (security hardening) |
| Scalability | In-memory BM25; full clone | No for team-scale repos |
| Incremental indexing | None — fully implemented & tested | No |
| Evidence accuracy | No faithfulness/entailment check | No (enhancement) |
| Bug investigation | No seeded-bug benchmark | No (enhancement) |
| PR impact analysis | No dependency-aware impact analysis | No (enhancement) |
| Test recommendations | Not for indexed repos | No (future feature) |
| CI/CD | Coded; needs execution + secrets | No (execution item) |
| Security/auditability | Role not enforced per endpoint | Minor |
| Concurrent users | SQLite single-file; per-process caches | No for small teams |
| Observability | No token/cost tracking; no Prometheus | No (enhancement) |
| Latency/cost | v2 results pending; cost not tracked | No (measurement item) |
| Cloud deployment/recovery | Coded; needs server + restore drill | No (execution item) |

**Overall:** The project is suitable for a small-to-medium development team as a single-repository, self-hosted developer-intelligence tool. The gaps are enhancements and execution items, not architectural blockers. The highest-value gap to close first is evidence faithfulness and the seeded-bug benchmark if root-cause correctness is a core selling point.
