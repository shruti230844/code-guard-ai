# Architecture (v2)

## Overview

```mermaid
flowchart LR
  subgraph Clients
    W[Web dashboard /app]:::c
    A[Android app]:::c
    V1[v1 dashboard /]:::c
  end
  subgraph Server["Podman stack"]
    C[Caddy HTTPS]
    API[FastAPI api]
    G[LangGraph workflow]
    R[(Redis cache)]
    S[(SQLite: users, jobs, index state, timings)]
    CH[(ChromaDB vectors)]
    O[Ollama embeddings / local LLM]
  end
  GH[GitHub repo] -- webhook HMAC --> API
  GA[GitHub Actions kb-update] -- signed call --> API
  W & A & V1 --> C --> API
  API --> G --> CH
  G --> O
  G --> LLM[Hosted LLM API]
  API --> R
  API --> S
  API -- incremental indexer --> CH
classDef c fill:#e8eefc,stroke:#2457d6
```

## Question answering (LangGraph)

```mermaid
flowchart LR
  START --> classify
  classify -->|code / docs| rc[retrieve_code]
  classify -->|history| rh[retrieve_history]
  classify -->|bug / history / PR| rp[retrieve_pr_issue]
  rc --> rank
  rh --> rank
  rp --> rank
  rank -->|evidence found| gen[generate - streamed]
  rank -->|nothing relevant| none[insufficient-evidence answer, no LLM call]
  gen --> verify[verify citations]
  none --> verify
  verify --> END
```

| Node | Responsibility | Uses an LLM? |
|---|---|---|
| `classify` | Rule-based intent (`code`, `docs`, `history`, `bug`, `pr_issue`) and the retrieval plan. No LLM, so no added latency | no |
| `retrieve_*` | LangChain `RepositoryRetriever` over hybrid search, filtered by source type. Run in parallel via LangGraph `Send` | no |
| `rank` | Dedupe; keep the best item from each planned branch (diversity); fill by RRF score; pack into a character budget; number as `E1…En` | no |
| `generate` | Versioned prompt for the intent (`answer_v1`, `history_v1`, `bug_v1`) → chat model → tokens streamed to the client | yes |
| `verify` | Every `[E#]` must exist, and answers must cite evidence (or say evidence is insufficient). Otherwise `confidence: low` | no |

Design choices:
* **Rule-based classification** instead of an LLM router saves one model round trip (hundreds of ms to seconds on a slow model).
* **No automatic regeneration** when citations fail: the answer is flagged instead, so the user doesn't wait twice.
* **The bug prompt** asks for ranked *candidate* commits with confidence levels and next steps. It forbids claiming a cause without proof.

## Retrieval

`rag/hybrid_v2.HybridSearcher`:
1. **Dense:** query embedding (`nomic-embed-text`, cached) → Chroma top `4×k` with `where: {source_type: {$in: …}}`.
2. **Lexical:** BM25S over the whole corpus. The index is kept in memory and rebuilt only when the knowledge base changes. The indexer calls `invalidate()`, and a change in chunk count also triggers a rebuild.
3. **Weighted RRF:** reuses v1's `reciprocal_rank_fusion`, with semantic 3.0 and keyword 1.0.

v1's `rag/retriever.py` and `rag/hybrid_retriever.py` are unchanged, so the v1 baseline can be reproduced.

## Knowledge base and incremental indexing

| Source | Chunking | Key metadata |
|---|---|---|
| Python code | one chunk per top-level function/class (large classes split per method); module-level code in line windows | `file_path, start_line, end_line, symbol, commit_sha` |
| Other code / config | 60-line windows (10 overlap) | same |
| Markdown | per heading section | `symbol` = heading |
| Commits | one chunk per changed file: message + that file's diff (capped) | `commit_sha, author, date, message, file_path, files` |
| Pull requests | title, state, author, linked issues, changed files, description | `number, url, state, linked_issues` |
| Issues | title, labels, body, first comments | `number, url, state, labels` |

**Chunk IDs contain a content hash.** On re-index, unchanged chunks are skipped and only new or changed ones are embedded. Stale chunks of a modified file are deleted.

The incremental update (`ingestion/indexer.py`):
1. Fetch the clone.
2. Run `git diff --name-status -M last..HEAD`. For A/M re-chunk the file, for D delete its chunks, for R delete the old path and index the new one.
3. Index the commits in `last..HEAD`.
4. Refresh PRs and issues updated since the last run.
5. Store `last_indexed_sha`.

If there is no previous SHA, or history was rewritten (force-push), it runs a full index instead.

## Automation path

```
push / PR / issue on GitHub
  ├─► GitHub webhook ─► POST /api/webhooks/github   (X-Hub-Signature-256, X-GitHub-Delivery)
  └─► kb-update.yml   ─► POST /api/webhooks/ci       (X-Signature-256, X-Delivery-Id = run_id-attempt)
        → verify HMAC → dedupe delivery id (SQLite) → job row → background task (3 attempts, backoff)
        → push: incremental index · PR/issue: refresh that one item → invalidate BM25 cache
        → answer cache keys include last_indexed_sha, so new commits are never answered from stale cache
```

## Data stores

| Store | Content | Why |
|---|---|---|
| ChromaDB (server container) | chunk text, vectors, metadata | v1 already used it; supports metadata filters |
| SQLite (`/app/data/app.db`) | users, `repo_state`, `webhook_deliveries`, `jobs`, `query_logs` (per-stage timings), `feedback` | one-server deployment; no extra container |
| Redis | answer cache, query-embedding cache | fast, standard, TTL eviction |

Future scale-up path, intentionally not used: PostgreSQL instead of SQLite, Qdrant, Celery workers, Kubernetes, Prometheus/Grafana.

## CI/CD pipeline (GitHub Actions)

```mermaid
flowchart LR
  push[push / PR to main] --> ci[ci.yml]
  push --> sec[security.yml]
  push --> build[build.yml]
  push --> kb[kb-update.yml]
  ci --> py[ruff + pytest + coverage]
  ci --> img[Podman build + /api/health smoke test]
  ci --> apk[Android unit tests + debug APK]
  sec --> gl[gitleaks, checksum-verified]
  sec --> pa[pip-audit, pinned]
  sec --> tv[Trivy image scan]
  build --> ghcr[(GHCR image tagged with the git SHA)]
  ghcr -. manual approval .-> deploy[deploy.yml: SSH, compose.prod.yaml, rollback]
  kb -. signed call .-> api[/api/webhooks/ci/]
  label[label ai-tests / manual run] --> tg[test-gen.yml: Qodo Cover on Gemini] --> dpr[draft PR, human review]
  pr[PR opened] --> rv[ai-review.yml: Qodo PR-Agent comments]
  issue[issue labelled ai-fix] --> i2p[issue-to-pr.yml: agent opens draft PR]
```

Every third-party action is pinned to a full commit SHA, with its version noted in a comment. Workflows default to `permissions: contents: read`, and only the draft-PR workflows get write access. No workflow uses `pull_request_target`, and nothing is merged automatically.

## As verified in November 2026

| Part | How it runs | Evidence |
|---|---|---|
| Primary LLM | Gemini `gemini-3.5-flash-lite` through Google's OpenAI-compatible endpoint (`LLM_PROVIDER=openai_compatible`), with Ollama `llama3.2:1b` as the fallback. The answer's `model` field names the model that actually answered | `docs/LATENCY_ANALYSIS.md` |
| Vector store | Embedded Chroma locally. v2 uses the collection `repository_history_v2`, so it never mixes with v1's `repository_history` (kept for the v1 baseline) | `CHANGELOG.md` (step 6) |
| Embeddings | Ollama `nomic-embed-text` on the local GPU | `docs/LATENCY_ANALYSIS.md` |
| Containers | Image built and smoke-tested with Podman in CI (Linux). The full compose stack has not been run on a server yet | `docs/CHECKLIST.md` item 14 |
| Android | Compiled and unit-tested in CI; not yet run on a device | `docs/ANDROID_SETUP.md` |

## Security model

* JWT access tokens (30 min) and refresh tokens (7 days), HS256, with a secret of at least 32 characters. Passwords are hashed with scrypt.
* `AUTH_REQUIRED=true` on the live server, set by `compose.prod.yaml`. Health and webhooks stay public; webhooks are protected by HMAC.
* Login is rate-limited per IP. Webhook bodies are size-capped. There is a request ID on every response, and logs are structured JSON.
* Retrieved text is treated as data: the system prompt tells the model to ignore instructions found inside evidence.
* Secrets come only from `.env` and GitHub Secrets. gitleaks runs in CI.
* AI automation (Sweep-equivalent, Qodo) can only open **draft** PRs. Nothing is merged automatically.
