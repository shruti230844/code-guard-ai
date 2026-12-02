# CodeGuard AI

**CodeGuard AI** tells developers what a code change can break **before** it is merged or deployed: which functions, classes, API endpoints and tests are affected, **why** (the exact call chain), how risky the change is (**Low / Medium / High**, with a score, a confidence and the evidence), and which tests to run first. It can explain the impact in plain language with a local **Ollama** model (or a hosted one), grounded in the analysis and in retrieved repository context (RAG), and it posts the same report on **GitHub pull requests**.

It also keeps its original ability to answer questions about a repository's code and history with cited evidence (see *Knowledge features* below).

## CodeGuard AI: impact analysis

| Feature | How it works | Where |
|---|---|---|
| Repositories | Clone any public GitHub repository (blobless clone, full history), or register a local Git folder (local mode only) | `POST /repository/clone`, **Add repository** |
| Change detection | Any two revisions (commits, branches, tags; branches use the merge base like a PR), a single commit, or **uncommitted changes** (local). Files added/modified/deleted/renamed and the exact **functions** added/modified/deleted | `POST /analyze`, **Analyze change** |
| Dependency analysis | Call graph and import graph. **Python**: syntax tree (`ast`) with scopes, imports, relative imports, `self`/`super()`, base classes, constructors, type hints and `x = C()` receivers, `@property` reads, callbacks, notebooks (`.ipynb` code cells). **JavaScript/TypeScript**: **Tree-sitter** (functions, arrow functions, classes, methods, `import`/`require`, `new`). **API endpoints**: FastAPI/Flask/Express routes (with router prefixes); test-client requests are linked to the routes they hit | `analyzer/callgraph.py`, `analyzer/js_ts.py` |
| Impact prediction | Everything that calls or uses the changed code, level by level, each with the link that makes it affected; callers of **deleted** functions are flagged as breaking; files that only import a changed module are listed | every analysis |
| Risk assessment | Rule-based and explainable: breaking calls, interface (signature) changes, blast radius, API endpoints, untested changed code, hotspots, size. Each factor shows points, evidence, and whether it is **verified** (diff + resolved links) or **inferred** (name-matched links, heuristics) | `analyzer/risk.py` |
| What-If | Pick a function and a planned change (behaviour / signature / rename / delete), optionally paste the new code: every Python call site is checked against the new parameters | `POST /what-if`, **Predict impact** |
| Test selection | Tests that reach the change through the call graph (with the chain as the reason), plus tests that import or are named after changed modules; ready-to-run `pytest` command; optional **sandboxed run** (local mode: Podman, no network, limits) | **Test recommendations** |
| Dependency graph | Interactive graph (Cytoscape.js): change in the centre, rings of callers, tests, dependencies; name-only links dashed | `GET /analysis/{id}/graph`, **Dependency graph** |
| AI explanation | Facts from the analysis + top chunks from the repository knowledge base → LLM report (Summary, What could break and why, Possible regressions, Tests, Recommendation) with `[F]`/`[E#]` citations that are checked | `POST /analysis/{id}/explain` |
| Reports | JSON (`codeguard.analysis/v1`) and PDF | `GET /analysis/{id}/report.json`, `.pdf`, **Reports** |
| CI / pull requests | `python -m analyzer.cli` (no server needed) and the `CodeGuard AI impact` workflow: comments on every PR update, step summary, JSON artifact, warning on high risk | `.github/workflows/codeguard-pr.yml` |
| History | Every analysis is saved and can be reopened, graphed, exported or deleted | `GET /analyses`, `GET /analysis/{id}` |

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Application status (browsers are redirected to the dashboard `/app`) |
| GET | `/health` | Health check |
| POST | `/repository/clone` | Clone a public GitHub repository, or register a local folder (local mode) |
| GET | `/repository/info` | Branches, commits, languages, functions/classes/tests/links, recent commits |
| POST | `/analyze` | `{repository, base?, head?, depth}`: change detection + impact + risk + tests (saved) |
| POST | `/what-if` | `{repository, function, change? \| new_code?, depth}`: hypothetical change (saved) |
| GET | `/analyses` | Analysis history |
| GET | `/analysis/{id}` | One analysis |
| GET | `/analysis/{id}/graph` | Nodes and edges for visualisation |
| POST | `/analysis/{id}/explain` | AI explanation (cached; `?refresh=true` to regenerate) |
| POST | `/analysis/{id}/tests/run` | Run selected tests in the sandbox (local mode) |
| GET | `/analysis/{id}/report.json`, `/report.pdf` | Exports |
| GET | `/settings` | Read-only server configuration (no secrets) |

Interactive documentation: `/docs`. All endpoints except `/` and `/health` require sign-in when `AUTH_REQUIRED=true`.

### Run it locally (Windows)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
ollama pull llama3.2:1b
ollama pull nomic-embed-text
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000/app, choose **Add repository** and paste a GitHub URL or the full path of a local Git folder. Then use **Analyze change** (latest commit, two branches, or *My uncommitted changes*) or **Predict impact**.

Or in **Podman containers** (Podman Desktop + Ollama installed), one command builds, starts and lists them
(`codeguard_api_1`, `codeguard_chromadb_1`, `codeguard_redis_1`) and opens the dashboard:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_containers.ps1
```
Stop them with the same command plus `-Stop`. In containers, add GitHub repositories (local folders and uncommitted
changes need the non-container run above).

Command line, for CI or before pushing:
```powershell
.\.venv\Scripts\python.exe -m analyzer.cli --base origin/main --head HEAD --format markdown --output impact.md --fail-on high
```

### Accuracy (measured)

Ground truth comes from running a repository's own test suite with runtime call tracing (`evaluation/codeguard_eval.py`): which functions really call which, and which tests really execute each function. Static predictions are compared against it. Measured on CodeGuard AI's own code (142 tests, 580 functions executed), before and after the improvements the first measurement pointed to; see [docs/CODEGUARD_EVALUATION.md](docs/CODEGUARD_EVALUATION.md) for the method, the limits and the raw files.

| Metric | Baseline | Now |
|---|---:|---:|
| Call links found (certain / incl. name-matched) | 75.3% / 90.3% | **81.6% / 93.5%** |
| Precision of certain links (both ends executed) | 89.8% | **90.3%** |
| Test selection recall (macro / micro) | 37.5% / 24.6% | **84.5% / 56.3%** |
| Functions with at least one correct recommended test | 58.3% | **91.6%** |
| Impact recall, callers within 3 levels | 84.2% | **87.6%** |

This is one repository: other code bases (heavy dynamic dispatch, dependency injection, other languages) will score differently. Third-party repositories are evaluated only inside the test sandbox.

## Knowledge features (Q&A over code and history)

CodeGuard AI also answers questions such as *"Why was this code changed?"* or *"What caused this bug?"* with **evidence you can click**: file path and line range, commit SHA, PR or issue number. The knowledge base **updates itself** when the repository changes, through GitHub webhooks and a GitHub Actions workflow.

The earlier versions' endpoints, dashboard (`/v1`) and evaluation scripts are kept, and v1's measured results are the "before" baseline (see [docs/V1_BASELINE.md](docs/V1_BASELINE.md)).

### Knowledge features in detail

| Area | v2 |
|---|---|
| RAG framework | **LangChain** retriever, prompt templates and chat models, plus a **LangGraph** workflow |
| Coordinated flow | classify question → run only the retrievers needed (code / commit history / PRs & issues) **in parallel** → rank and pack evidence → generate (streamed) → verify citations |
| Retrieval | ChromaDB (dense) + BM25S (keywords) + weighted Reciprocal Rank Fusion, with source-type filters. The BM25 index is reused between questions instead of rebuilt every time |
| Code intelligence | Function- and class-level chunks with **line ranges**; one commit chunk per changed file (message + diff) |
| History | Git commits with diffs, GitHub PRs (changed files, linked issues), issues and comments |
| Auto-update | `POST /api/webhooks/github` and `/api/webhooks/ci` (HMAC-verified, deduplicated) → **incremental** re-index: only changed files and new commits are embedded |
| Latency | SSE streaming, per-stage timings on every answer, Redis cache (answers + embeddings), model warm-up, hosted or local LLM with fallback, persistent clients |
| Security | JWT login (access + refresh), login rate limit, signed webhooks, secrets only in `.env` |
| Containers | **Podman**: `Containerfile`, `compose.yaml` (+ dev / prod overrides), Caddy HTTPS for the live server |
| CI/CD | GitHub Actions: CI, security scans, image build → GHCR, approval-gated deploy, KB update, Sweep-equivalent issue → draft PR, Qodo test generation and PR review |
| Clients | Web dashboard (`/app`), the v1 dashboard (`/v1`), and a **Kotlin + Jetpack Compose Android app** |
| Multi-repository | **Add repository** in the dashboard: paste `owner/name` or a GitHub URL. It is checked on GitHub, then indexed in the background into its **own** Chroma collection, so answers, cache, commit log and webhooks stay per repository. Private repositories are read with `GITHUB_TOKEN` from `.env`; tokens are never entered in the UI |

## Quick start (Windows, Podman)

Prerequisites: Git, Podman Desktop (WSL 2 machine running), Ollama for Windows, Python 3.12. Optional: a free API key for a fast hosted model, such as Groq or Gemini.

```powershell
git config --global core.autocrlf input
git clone https://github.com/<you>/repository-history-assistant.git
cd repository-history-assistant
Copy-Item .env.example .env          # then edit .env (see comments inside)
ollama pull nomic-embed-text
ollama pull llama3.2:1b              # only if LLM_PROVIDER=ollama

podman compose -f compose.yaml -f compose.dev.yaml up -d --build
podman compose -f compose.yaml -f compose.dev.yaml exec api python -m scripts.index_repo --mode full
```
Then open http://127.0.0.1:8000/app (new dashboard) or http://127.0.0.1:8000/ (v1 dashboard). API docs are at http://127.0.0.1:8000/docs.

### Without containers (verified on Windows 11, Nov 2026)
```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup_local.ps1    # finds Python 3.12 (py, PATH or uv), creates .venv, installs, creates .env
ollama pull nomic-embed-text
.\.venv\Scripts\python.exe -m scripts.index_repo --mode full
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
For fast answers, use a hosted model in `.env`. For example, Gemini: `LLM_PROVIDER=openai_compatible`, `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `OPENAI_MODEL=gemini-3.5-flash-lite`, and your key in `OPENAI_API_KEY`. Keep `LLM_FALLBACK_PROVIDER=ollama` as a safety net.

## Results (measured, Nov 2026)

All numbers come from files in `evaluation/results/`, measured on a Windows 11 laptop (i5-1135G7, 7.7 GB RAM, MX350); see the two reports for the details and caveats.

| | No RAG | v1 RAG | v2 · `llama3.2:1b` | v2 · Gemini |
|---|---:|---:|---:|---:|
| Full answer, P50 | 6.38 s | 9.64 s | 32.16 s | **1.41 s** |
| First token, P50 | no streaming | no streaming | **0.75 s** | 1.16 s |
| Cited answer, cached | – | – | 0.028 s | 0.027 s |
| Expected-source hit (20 v1 questions) | n/a | 90% | 85% | 85% |
| Citation validity | n/a | not measured | 80% | **100%** |
| Expected-source hit (60 verified v2 questions) | – | – | – | **95%** |

- **Incremental update after a real commit:** 2 chunks re-embedded, 5.06 s of indexing time; duplicate webhook deliveries are ignored.
- **Detailed reports:** [Latency analysis](docs/LATENCY_ANALYSIS.md) · [Evaluation report](docs/EVALUATION_REPORT.md).

## Project layout

```
backend/        FastAPI app: config, auth, jobs, routes (auth, chat, webhooks, kb/metrics), v1 endpoints
rag/            v2: evidence, hybrid_v2, lc_retriever (LangChain), graph (LangGraph), pipeline, llm, cache, prompts/
                v1 (kept for the baseline): retriever, hybrid_retriever, answer_generator, chunker, embedder, vector_store
ingestion/      v2: chunkers, indexer (full + incremental), github_v2     v1: code_parser, git_*, github_client, ...
database/       SQLite: users, repo index state, webhook deliveries, jobs, query timings, feedback
frontend/       app.html (v2 dashboard), index.html (v1 dashboard)
android/        Kotlin + Jetpack Compose app
evaluation/     v1 evaluation + v2 latency_benchmark.py and run_eval_v2.py → evaluation/results/
deploy/         Caddyfile, deploy/backup/restore scripts, systemd unit
.github/workflows/  ci, security, build, deploy, kb-update, issue-to-pr, test-gen, ai-review
docs/           architecture, deployment, latency, evaluation, testing, Android, Sweep, company value, checklist
```

## Main API

| Method and path | Purpose |
|---|---|
| `POST /api/chat/stream` | Streamed answer (SSE events: `status`, `evidence`, `token`, `done`) |
| `POST /api/chat` / `POST /api/query` | Full answer as JSON (`/api/query` keeps the v1 response shape) |
| `POST /api/auth/register`, `/login`, `/refresh`, `GET /api/auth/me` | Accounts and JWT |
| `POST /api/webhooks/github`, `POST /api/webhooks/ci` | Signed repository events → incremental indexing |
| `GET /api/kb/status`, `POST /api/kb/reindex`, `GET /api/commits` | Knowledge-base state, jobs, commit timeline (optional `?repository=owner/name`; default: the repository in `.env`) |
| `GET /api/repos`, `POST /api/repos`, `DELETE /api/repos/{owner}/{name}` | List, add (checks GitHub, then starts a full index) and remove repositories. `/api/chat*` take an optional `repository` field |
| `GET /api/metrics/latency` | P50/P95/P99 per stage from recorded questions |
| `GET /api/health`, `GET /api/health/ready` | Liveness and readiness (database, cache, vector store) |

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
python -m pytest -q
```
**What the suite covers** (63 tests, all passing locally and in GitHub Actions):
- retrieval and the LangGraph routing;
- streaming, caching and citations;
- incremental indexing against real git repositories and real ChromaDB;
- webhooks (signature, dedup, routing) and authentication;
- the GitHub, embedding and LLM clients (with mocked network);
- model attribution on fallback;
- the evaluation tooling.

See [docs/TESTING.md](docs/TESTING.md).

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Deployment (Windows + live server)](docs/DEPLOYMENT.md) · [Latency analysis](docs/LATENCY_ANALYSIS.md) · [Evaluation](docs/EVALUATION_REPORT.md) · [Testing and Qodo](docs/TESTING.md) · [Android setup](docs/ANDROID_SETUP.md) · [Sweep evaluation](docs/SWEEP_EVALUATION.md) · [Company value and competitors](docs/COMPANY_VALUE_AND_COMPETITORS.md) · [Professor rubric mapping](docs/PROFESSOR_REQUIREMENTS.md) · [Security notes](docs/SECURITY_NOTES.md) · [Demo script](docs/DEMO_SCRIPT.md) · [Slide outline](docs/SLIDES_OUTLINE.md) · [Checklist](docs/CHECKLIST.md) · [Changelog](CHANGELOG.md)
