# Changelog

## [Unreleased]
### 2026-11-30: productivity pilot (objective 7)
- The author ran the 6-task timed pilot: 3 tasks with the assistant and 3 with GitHub only.
- **Result:** with the assistant, **1.33 min** per task (2 of 3 correct); manually, **2.50 min** (2 of 3 correct). About **47% less time** with the assistant.
- **Reported as preliminary:** n = 1, self-timed. Both misses are recorded: C06 (tool, irrelevant answer) and C12 (manual, answer missed the question).
- Raw data: `evaluation/results/productivity_pilot_2026-11-30.json`. `EVALUATION_REPORT.md` and the checklist (19b) are updated.

### 2026-11-30: better bug answers (objective 5), measured
- **Bug questions** now get 10 evidence chunks and 16,000 characters of context (`BUG_TOP_K`, `BUG_MAX_CONTEXT_CHARS`; other intents keep 6 and 9,000). `LLM_MAX_TOKENS` raised from 400 to 800.
- **Re-measured** on the 60 verified questions (3 complete Gemini runs, same settings): bug answers given with evidence rose from **37.5% to 56.25%**, keyword coverage from 62.5% to 67.71%, and citations stayed 100% valid. History questions improved too (source hit 100%, "insufficient" 54.55% → 39.39%).
- **Regression, explained:** bug source hit fell from 93.75% to 81.25%, entirely on B07/B08 (`frontend/app.py`), where the new `tests/test_database.py` outranks the UI file.
- **Rejected after measurement:** a per-file cap (no gain), and the cap plus a 2× candidate pool (code citation validity fell to 93.94%). Both were reverted; their result files are kept. See `EVALUATION_REPORT.md`, "Improving bug questions".
- Tests: `tests/test_bug_limits.py` (4). 105 pass.
- **Deployed** to the live server on 2026-11-30 (image `2ca28a0`; settings checked inside the container; about 40 s switch).

### 2026-11-29: groundedness rated by an AI judge (objective 8)
- At the author's request, Claude rated the 20 sampled answers against the verified references and the code at `af384b8`, with a written reason for each score.
- `evaluation/ai_rating.py` produces `evaluation/results/ai_rating_2026-11-29.csv` and `ai_rating_summary_2026-11-29.json`.
- **Results:** 80% fully grounded (16 Y / 3 P / 1 N), correct 1.85 of 3, useful 1.95 of 3. Bug answers are weakest (66.7% grounded).
- **Clearly labelled as AI, not human.** The human sheet stays empty for the author.
- Tests: `tests/test_ai_rating.py` (2).

### 2026-11-29: premium dark design and a product landing page
- **`frontend/app.html` redesigned** (one file, no new libraries):
  - dark theme with an animated aurora background, glass panels and a gradient accent;
  - every app feature kept, plus the pipeline tracker, history heatmap, knowledge-base donut, and the chart-based Latency and Evaluation pages from `2d3c6ce`.
- **Landing page** (what visitors see before signing in, and from "Product overview" in the sidebar):
  - a hero with an animated demo card showing a real answer from the live demo;
  - **live measured metrics** loaded from `/api/evaluation` (95% source found, 99.4% citations valid, 1.41 s median answer, 5/5 live history questions);
  - the problem, with sourced statistics: Xia et al. 2018, Stack Overflow 2024 and 2025;
  - how it works;
  - six reasons companies would use it;
  - a competitor table (vendor descriptions and prices checked 2026-11-29, as in `COMPANY_VALUE_AND_COMPETITORS.md`);
  - the industry tech stack.
- On a server with `AUTH_REQUIRED=true`, "Open the app" opens a sign-in dialog. Locally, it opens the app directly.
- **Checked in the browser:**
  - landing sections and metrics;
  - all five app tabs with no JavaScript errors, figures matching the reports;
  - a live question passed all pipeline stages with citations verified;
  - no horizontal overflow at 375 px on either page.

### 2026-11-29: live deployment (Podman on Azure)
- **Live at https://repo-history-assistant.indiasouthcentral.cloudapp.azure.com.**
- **Server:** Azure for Students credit (no card), Standard_B2s, Ubuntu 24.04.5, region India South Central.
- **Server hardening:** ufw allows only 22/80/443; SSH key-only with no root login; unattended upgrades; 2 GB swap; rootless Podman 4.9.3 allowed to bind 80/443.
- **Deployment:** the code was copied with `git archive` (no secrets), and the image was built on the server with Podman. The production `.env` keeps the API keys from `.env` and sets `AUTH_REQUIRED=true`, `ALLOW_REGISTRATION=false` and a new JWT secret. The full `compose.yaml` + `compose.prod.yaml` stack runs with Caddy and Let's Encrypt HTTPS for the Azure DNS name and for `172-128-32-175.sslip.io`.
- **Verified:**
  - full index (122 chunks, 147.84 s);
  - after a reboot the stack restarts by itself;
  - internal ports are closed to the internet;
  - anonymous API calls get 401;
  - security headers are present.
- Evidence: `evaluation/results/deployment_2026-11-29.json`; CHECKLIST 22; DEPLOYMENT.md §2.
- **GitHub webhook to the live URL** (author's go-ahead): hook 718422254 on `AI-Email-Automation-System`, using the existing HMAC secret.
  - GitHub delivered a ping and a push (both HTTP 202).
  - The server queued and finished incremental job #2 (`github_push`); its delivery id matches GitHub's.
  - Evidence: `evaluation/results/webhook_live_2026-11-29.json`.
- **Not done yet:** CI deploy (`deploy.yml`), backups, a live delivery carrying a brand-new commit.

### 2026-11-29: dashboard design restored
- At the author's request, `frontend/app.html` was restored to the version from commit `66f0843` (repository sidebar, Add-repository dialog, History timeline). The redesign below was reverted for the page only. The API additions (`composition` in `/api/kb/status`, `summaries` in `/api/evaluation`) and their tests stay. The redesign can be brought back from commit `2d3c6ce`.

### 2026-11-29: dashboard visual redesign (every page), reverted, see above
- **Look:** dark branded sidebar with repository avatars and live status dots, a frosted top bar, a dotted background, gradient accents, an icon set (inline SVG), and light and dark themes. No new libraries.
- **Ask:**
  - an animated hero and suggestion cards;
  - a **live pipeline tracker** on every answer (Classify → Retrieve → Rank → Generate → Verify), driven by the real SSE events. It shows "No evidence → no LLM call" when the generate step is skipped;
  - a per-answer timing bar (retrieve, rank, generate);
  - a "source mix" bar and typed evidence cards with icons.
- **History:** KPI cards, a GitHub-style **contribution heatmap**, top authors, **hot files** (click one to filter), and a timeline grouped by day with merge badges.
- **Knowledge base:** a status ring, a **composition donut** (chunks by type), update actions, and jobs with their trigger, stats and duration.
- **Latency:** KPI cards, per-stage P50 bars with P95 shading, and a comparison with v1.
- **Evaluation:** built only from the measured summary files: the 60-question category chart (choice of metric), the live history demo, the latency comparison and the no-RAG vs v1 vs v2 table. Each section names its source file.
- **Login:** a two-panel layout with a feature summary.
- **API:**
  - `/api/kb/status` returns `composition` (chunk counts by source type);
  - `/api/evaluation` also returns `summaries` (the latest `step6_summary`, `q60_summary` and `history_demo` files, each with its file name). Before this, the page showed only the newest raw latency file, which was the `llama3.2:1b` run.
  - 2 tests added.
- **Checked in the browser:**
  - every tab renders with no JavaScript errors;
  - no horizontal overflow at 375 px on any tab;
  - dark theme applies;
  - figures match the reports (for example v1 P50 9.64 s, v2 Gemini 1.41 s);
  - a live question passed through all five pipeline stages with citations verified.

### 2026-11-29: multiple repositories and a redesigned dashboard
- **Add repository** from the dashboard. You enter `owner/name` or a github.com URL, and it is:
  - validated, and checked on GitHub (exists, readable, default branch, private flag);
  - registered in SQLite (`repositories` table);
  - fully indexed in a background job.
- **Each added repository gets its own Chroma collection.** Before this, code and commit chunk ids and deletion by file path were not repository-scoped, so a shared collection would have mixed or deleted another repository's chunks.
- **The `.env` repository stays the primary one**, with its existing collection, so it needs no re-index. Answer cache keys for it are unchanged.
- **Per-repository behaviour:**
  - retrieval and BM25 index;
  - answer cache;
  - commit-log overview;
  - KB status, jobs, re-index and commit timeline (`?repository=`);
  - chat (`repository` field);
  - webhooks (routed by the payload's repository and that repository's branch).
- Removing an added repository drops its collection. The primary repository cannot be removed.
- **Private repositories** are read with `GITHUB_TOKEN` from `.env`. The API never accepts or stores tokens. If a repository can't be read, the error explains how to give access.
- **Dashboard redesign** (`frontend/app.html`, no new libraries):
  - a repository sidebar with live indexing status, which becomes a dropdown on phones;
  - an Add-repository dialog;
  - a separate chat per repository;
  - evidence cards colour-coded by type;
  - a History tab with stat cards, commit-activity chart and timeline;
  - automatic refresh while indexing;
  - light and dark themes.
- **Tests:** `tests/test_multi_repo.py` (29) covers parsing and rejecting bad names, branches and URLs; collection naming; the private-repository message (no token in errors); add, list, duplicate and remove; isolation of evidence, cache and commit log between repositories; 404 for unknown repositories; per-repository KB, commits and webhooks; and the indexer's clone, branch and state. **97 passed, 1 skipped**; ruff clean.
- **Verified live (Windows, Gemini):**
  - added `fe-internship-may-26` through the dialog; full index 50.53 s (26 files, 12 commit chunks, 64 chunks);
  - asked it a history question: citations verified, and all 6 evidence links point to that repository;
  - switched back to the primary repository: 9 commits shown;
  - phone width 375 px: no horizontal scroll.
- **Not verified:** adding a private repository, because `GITHUB_TOKEN` is empty on this PC.

### 2026-11-29: demo script and slide outline (step 10)
- `docs/DEMO_SCRIPT.md`: a 10-minute timed script covering every rubric row in `PROFESSOR_REQUIREMENTS.md`. It has a table of the numbers you may say, each with its source file (each checked against the file), plus the limits to state.
- `docs/SLIDES_OUTLINE.md`: 12 slides with visuals and speaker notes, using the same sourced numbers.

### 2026-11-29: history as evidence, verified live (objectives 2, 4, 5, 6)
- PRs #4–#6 merged into `AI-Email-Automation-System` with merge commits, on the author's go-ahead. Issues #1–#3 closed automatically.
- **Signed push webhook → incremental index:**
  - job succeeded: 46 chunks embedded, 6 PR/issue chunks, chunk count 91 → 122, 26.38 s;
  - a duplicate delivery was ignored;
  - a bad signature got 401.
- **5 live questions (Gemini), all with valid citations:**
  - each "why" or bug answer cites the fix commit, the PR and the issue;
  - "how many commits" answers 9 from the commit-log evidence, which matches GitHub.
- Evidence: `evaluation/results/history_demo_20261129T020853Z.json`. CHECKLIST 11b, EVALUATION_REPORT §4.

### 2026-11-29: closing gaps in the project objectives
- **Objective 2 (whole-history questions):** new `rag/history_overview.py`.
  - For history questions about the repository as a whole ("how many commits", "most recent change", "who authored…", "which files…"), the history retriever adds one commit-log evidence item. It holds the short SHA, date, author, subject and files of each commit, newest first.
  - It is built from the commit chunks already indexed, so no git command runs at question time.
  - Tests: `tests/test_history_overview.py` (5). 68 tests pass.
- **Objectives 2, 4 and 5 (real history to explain):** in the indexed repository `AI-Email-Automation-System`, three real defects were reported and fixed with tests, published with the author's approval:
  - issue #1 → PR #4: a reply-only PATCH wiped the status;
  - issue #2 → PR #5: the processor's 2 s AI timeout made it save default data silently;
  - issue #3 → PR #6: the 80/20 comment did not match `test_size=0.25`.
  - Each commit message explains the cause. The author merges the PRs.
- **Objective 8 (groundedness):** `evaluation/human_rating_2026-11-29.csv` has 20 real Gemini answers (10 code, 4 history, 6 bug, a fixed stratified sample) with their references, for the author to rate for correctness, groundedness and usefulness.
- **Objective 7 (productivity):** `evaluation/productivity_pilot.md` is a 6-task timed pilot (tool vs GitHub search only), for the author to run. It is clearly labelled a pilot (n = 1).
- **Qodo:** PR-Agent verified on PR #1. It updated the description and posted a "PR Reviewer Guide". `ai-review.yml` now installs `pr-agent[github]` and fails on PR-Agent errors, after an earlier run exited 0 without posting anything.

### 2026-11-29: GitHub, CI and security (step 8)
- **Pushed** to the new private repo `shruti230844/code-guard-ai` (commit `b48ce28`, author identity is the GitHub no-reply address).
- **Workflows hardened:**
  - all 22 third-party actions pinned to full commit SHAs;
  - the gitleaks download checksum-verified;
  - `pip-audit==2.10.1` pinned, and qodo-cover pinned to the 0.3.10 commit;
  - the invalid job-level `hashFiles()` in `ci.yml` removed;
  - the missing `trivy-action@0.28.0` tag replaced by the immutable v0.36.0 release;
  - `build.yml` re-pinned to buildah-build v2.13 / push-to-registry v2.8, after the first pin chose an old v2.6.2 that lacks the `containerfiles` input.
- **First CI run (46192619237) green:** Python lint + 63 tests, Podman image build + health smoke test, and the **Android app's first compile** (unit tests + debug APK).
- **Security:**
  - `fastapi` upgraded 0.114.2 → 0.165.0 (starlette 0.38.6 → 1.10.0), fixing 15 starlette advisories. Tests and a live smoke test pass.
  - Four unfixed chromadb 1.5.9 server-side advisories are accepted and documented in `docs/SECURITY_NOTES.md` by the author's decision; only those four IDs are ignored.
  - Chroma is no longer published to the host in `compose.dev.yaml`.
- **Step 7 results:** the 60 verified questions were evaluated 3× with Gemini (source hit 95%) and added to `EVALUATION_REPORT.md` (`q60_summary_20261128T214039Z.json`).

### Verified
- 2026-11-28, step 1 (environment): created `.venv` with CPython 3.12.16 and installed `requirements-dev.txt` on Windows 11 with no pin changes. `pip check` is clean. `.env` was created from `.env.example`; its values are not set yet.
- 2026-11-28, step 2 (tests and lint): `python -m pytest -q` → 49 passed on Windows 11 / Python 3.12.16, with no test changes. `ruff check .` is clean.
- 2026-11-28, step 3 (local run, venv): the full index, `/api/health`, `/api/health/ready`, `/api/query`, `/api/chat/stream`, and `/app` login and streaming chat all work. Answers came from the Ollama `llama3.2:1b` fallback because the OpenAI account has no credits (HTTP 429). Config: `LLM_PROVIDER=openai_compatible`, `OPENAI_MODEL=gpt-4.1-mini`, `LLM_FALLBACK_PROVIDER=ollama`.
- 2026-11-28, step 4 (Podman): **not verified locally**, by decision. The laptop has Windows 11 Home (no Hyper-V), no WSL 2 and 7.7 GB RAM. The image will be proven in CI (`ci.yml`: podman build/run + `/api/health`) and the full compose stack on the live Linux server. Container files were reviewed; nothing changed yet.
- 2026-11-28, step 5 (incremental indexing and webhooks): real commit `af384b8` on `AI-Email-Automation-System` `main`. A signed GitHub-format `push` delivery to the local API triggered an incremental job that re-embedded only 2 chunks (1 README section and 1 commit chunk) in 5.06 s of indexer time, about 11 s for the whole job. The duplicate delivery was ignored, the wrong signature got 401, and the answer cites the new SHA. Record: `evaluation/results/webhook_incremental_2026-11-28.json`. GitHub's own delivery to a public URL is pending (live server). No code changed.
- 2026-11-29, model choice: the primary LLM is now Gemini `gemini-3.5-flash-lite` (`LLM_PROVIDER=openai_compatible`, `OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `LLM_FALLBACK_PROVIDER=ollama`). Config only; no code or dependency change. In a quick comparison on 2 real questions, `gemini-3.5-flash-lite` and `gemini-flash-lite-latest` answered completely with valid citations (warm generation about 1.2–2.1 s), `gemini-3.5-flash` returned 503/429 and `gemini-2.5-flash-lite` returned 404. The pinned name was chosen over the `-latest` alias so evaluations are reproducible.
- 2026-11-28/29, step 6 (latency and evaluation), in progress:
  - **Separate Chroma collections:** v1 and v2 shared the collection name `repository_history`, so a v1 run would have searched v2 chunks. v2 now uses `CHROMA_COLLECTION=repository_history_v2` (`.env`). v1's collection was rebuilt with v1's own `rag/vector_store.py` from the Phase 0 `data/embedded_chunks.json`, giving 53 chunks, an exact match.
  - **v1 and no-RAG re-runs:** 3 runs each on this PC, saved as `evaluation/results/v1_rag_run*` and `no_rag_run*`. The v1 baseline files (`results.json`, `metrics.json`, `baseline_*.json`) were backed up and restored, and are byte-identical to the Ubuntu originals.
  - **Excluded Gemini run:** the first Gemini v2 run hit the free tier's per-minute limit (HTTP 429: 23 of 60 eval requests and 25 of 60 latency requests failed). It is **excluded** from the reports: `eval_v2_20261128T191840Z.json`, `eval_v2_20261128T191926Z.json`, `eval_v2_20261128T191955Z.json`, `latency_20261128T192129Z.json`.
  - **v2 runs:** Gemini (`--delay 6`, fallback off) and `llama3.2:1b` (fallback off), each with `run_eval_v2` 3× and `latency_benchmark --runs 3`, 0 errors. Summary computed only from result files: `evaluation/results/step6_summary_20261128T204544Z.json`. `docs/LATENCY_ANALYSIS.md` §4–5 and `docs/EVALUATION_REPORT.md` §4–5 are filled in from it.
  - **Findings recorded:**
    - v1's knowledge base was mostly the RHA's own repository (46 of 53 chunks), so Q15–Q20 can't be compared like for like.
    - Q08 is a real v2 retrieval miss: the README metrics table wasn't used.
    - In the latency file's "cached" rows, the stage timings are the ones stored with the original answer.
  - **Added `--delay` to `run_eval_v2.py` and `latency_benchmark.py`:** the wait between requests is not timed and defaults to 0, so behaviour is unchanged. The delay is recorded in each result file. Test: `tests/test_evaluation_pacing.py`.
- 2026-11-29, evaluation safeguards in `run_eval_v2.py`, all optional with defaults that keep the old behaviour:
  - `--question-set all|v1|v2`.
  - `--retries N` and `--retry-wait S`: retries an HTTP 429 after S × attempt seconds, outside the measured time. Retries are recorded per row.
  - `--abort-on-rate-limit`: if a question is still rate-limited after the retries (for example a daily quota), the run is saved with `complete: false` and an `aborted_reason`, and exits with code 2, so partial runs can't be mistaken for results.
  - Tests are in `tests/test_evaluation_pacing.py`.
  - The 80-question Gemini run was stopped after 3 minutes (no files written) and restarted on the 60 new questions only. The 20 v1 questions were already evaluated 3 times with the same model and settings.
- 2026-11-29, step 7: **the author verified all 60 questions without changes.** They are now in `evaluation/questions_v2.json` (`"verified": true`, `verified_by: author`), the draft was removed, and `evaluation/questions_v2_review.md` is kept as the review record. The evaluation now loads 80 questions (20 v1 + 60 v2). The draft's details follow:
- 2026-11-29, step 7 (question set), drafted:
  - **Draft:** `evaluation/questions_v2.draft.json` has 60 questions (33 code, 11 history, 16 bug) about `AI-Email-Automation-System` at `af384b8`. Each has a reference answer and file:line evidence.
  - **Review sheet:** `evaluation/questions_v2_review.md`.
  - **Not loaded yet:** the draft isn't picked up by the evaluation scripts. Only verified questions go into `evaluation/questions_v2.json`.
  - **Test:** `tests/test_questions_v2.py` checks unique IDs, no clash with the v1 IDs, required fields, and that `questions_v2.json` contains only questions marked verified.
  - **Limits:** the repository has 3 commits and no PRs or issues. Bug questions are code defects found by reading, not reported issues.
### Known issues (found in step 3, not fixed yet)
- Gemini's OpenAI-compatible endpoint streams in a few large chunks (4 token events for one answer), so the dashboard shows text in jumps rather than word by word.
- With the `llama3.2:1b` fallback, one answer repeated part of the history prompt template ("2. Explain WHY the code changed…"). This is model quality; retrieval and citations were correct.
- `compose.yaml`: the `chromadb` service has no healthcheck, so every container can't be shown as healthy. `ci.yml` checks only the API container, not compose.
- The first full index once failed with `httpx.ReadTimeout` on the first embedding call (30 s client timeout). It was not reproducible: a cold model load took 9.9 s and the re-run passed. Watch for it on cold starts.
- With `llama3.2:1b`, answers sometimes print the literal placeholder `[E#]` instead of `[E1]` (citation check then reports `confidence: low`, as designed) and stop mid-sentence at `LLM_MAX_TOKENS=400`.
- "What changed in the most recent commit?" retrieved only chunks from the initial commit `bd38f8e`, not HEAD `3a67c1c`: there is no recency signal in retrieval. Recorded for the evaluation, not changed.
### Fixed
- **Security:** a real API key had been saved into `.env.example`, which is committed. `.gitignore` only excludes `.env`. It happened twice (an OpenAI key, then a Gemini key). Its `OPENAI_API_KEY=` line is blank again. New test `tests/test_env_example.py` fails if any `*_KEY`, `*_TOKEN`, `*SECRET` or `*PASSWORD` line in `.env.example` has a value, so this is caught locally and in CI before a commit. The key is still in `.env` (git-ignored) and was never committed or pushed, since the folder isn't under git yet.
- **Answers now report the model that actually answered.** Before, when the fallback provider answered, the `model` field (response, `query_logs`, `/api/metrics/latency`) still named the primary model. `generate` now walks `rag.llm.chat_model_candidates()` (primary, then fallback) instead of `with_fallbacks`, logs a warning on each fallback, and stores the label of the model that answered. `get_chat_model()` (used by warm-up) is unchanged. Tests: `test_fallback_answer_reports_the_model_that_answered`, `test_streamed_fallback_answer_reports_the_model_that_answered`, `test_primary_answer_reports_the_primary_model`, `test_error_is_raised_when_every_model_fails`, `test_chat_model_candidates_are_labelled_in_fallback_order`. Verified live: OpenAI 429 → `"model": "ollama/llama3.2:1b"` on `/api/query` and `/api/chat/stream`.
- **Tests no longer read the developer's `.env`.** `tests/conftest.py` disables the env file, so results are the same locally and in CI. Found when `test_llm_provider_switch` failed after `.env` was configured for OpenAI.
- Ruff I001: sorted the imports in `rag/embedder.py`, `rag/retriever.py` and `rag/vector_store.py`. These v1 files had been edited in the Phase 0 merge. Ordering only; no code changes.
- `scripts/setup_local.ps1` no longer requires the `py` launcher. It looks for Python 3.12 via `py -3.12`, then `python3.12` / `python` on PATH (skipping the Microsoft Store stub), then `uv python find --system 3.12`, and checks each candidate's version. It now also stops with an error if venv creation or `pip install` fails, instead of printing "Done". Verified 2026-11-28 by running the script on a fresh `.venv` on a PC without `py` (exit 0, `pip check` clean).

## [2.0.0] - 2026-11-26
### Added
- LangChain retriever, versioned prompt templates and chat-model providers (Ollama / OpenAI-compatible, with fallback).
- LangGraph workflow: intent classification → parallel code, history and PR/issue retrieval → evidence ranking → streamed generation → citation verification.
- v2 hybrid search (cached BM25, filtered dense search, weighted RRF) and evidence objects with GitHub links and line anchors.
- v2 ingestion: function-level code chunks with line ranges, per-file commit diff chunks, GitHub PRs and issues; full and incremental indexing.
- Signed GitHub and CI webhooks with delivery deduplication and background jobs with retries.
- SQLite persistence (users, index state, jobs, timings, feedback); JWT auth; login rate limiting; JSON logging with request IDs.
- Redis answer and embedding cache; SSE streaming; per-stage latency metrics endpoint; model warm-up.
- New dashboard (`/app`); Android app (Kotlin + Jetpack Compose).
- Podman `Containerfile`, `compose.yaml` with dev/prod overrides, Caddy HTTPS, deploy/backup/restore scripts, systemd unit.
- GitHub Actions: CI (Python, Podman image, Android), security scans, GHCR build, approval-gated deploy, KB update, Sweep-equivalent issue → draft PR, Qodo Cover test generation, Qodo PR-Agent review.
- Evaluation scripts: `latency_benchmark.py`, `run_eval_v2.py`.
- Docs: architecture, deployment, latency, evaluation, testing, Android, Sweep, company value, rubric mapping, checklist.

### Changed
- `/api/query` now answers through the v2 pipeline (same response fields, plus intent, citations and timings).
- `Dockerfile` → `Containerfile`; `.dockerignore` → `.containerignore`.

### Phase 0 evidence merged
- Added the Windows v1 re-run results to `evaluation/results/` and `docs/V1_BASELINE.md`.

### Merged from the Phase 0 Windows work
- v1 modules (`rag/embedder.py`, `vector_store.py`, `chunker.py`, `retriever.py`, `ingestion/knowledge_builder.py`, `document_generator.py`) resolve `data/` from the project root, so they run from any working directory (VS Code, tests, scripts). `OLLAMA_BASE_URL` is honoured in the embedder. Nested-quote f-strings (Python 3.12 only) were removed.
- Added `.vscode/` (interpreter, pytest, debug launch, tasks), `scripts/setup_local.ps1` and `docs/RUN_IN_VSCODE.md`.
- `requirements-dev.txt`: relaxed the unverified `fakeredis` pin and added `matplotlib` for the v1 graph script.

### Kept
- v1 modules (`rag/retriever.py`, `rag/hybrid_retriever.py`, `rag/answer_generator.py`, `ingestion/*` v1 files), the v1 dashboard and the v1 evaluation results, as the baseline.
