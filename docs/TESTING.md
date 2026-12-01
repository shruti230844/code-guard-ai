# Testing

## Automated tests (pytest)

Run: `python -m pytest -q` (with coverage: `python -m pytest -q --cov=backend --cov=rag --cov=ingestion --cov=database`).

**Results:**
- **2026-11-29, author's Windows 11 PC, Python 3.12.16:** **63 passed, 1 skipped**. The skip is the draft-question check, because the draft was replaced by the verified `questions_v2.json`. `ruff check .` reports no issues.
- **GitHub Actions (`ci.yml`, ubuntu-latest, Python 3.12):** green on commit `9d7dd83` (run 46193242040).
- **Earlier:** 49 passed in the original build environment on 2026-11-26.

**Added since 2026-11-26:**
- `tests/test_rag_v2.py` (+4): the answer reports the model that **actually** answered (fallback on HTTP 429, streaming and JSON, query log), the primary model when it succeeds, and an error when every model fails.
- `tests/test_integrations_v2.py` (+1): fallback candidates are labelled in order.
- `tests/test_env_example.py`: `.env.example` may not contain secret values.
- `tests/test_evaluation_pacing.py`: request pacing, rate-limit retry with growing waits, clean give-up, and question-set selection.
- `tests/test_questions_v2.py`: the question set is well formed, and only verified questions can be in `questions_v2.json`.
- `tests/conftest.py` no longer reads the developer's `.env`, so results are the same locally and in CI.

| File | What it proves |
|---|---|
| `tests/test_rag_v2.py` | Intent routing; source-type filtering; BM25 index reused until the KB changes; LangChain retriever output; GitHub URLs with line anchors; citation checker; evidence packing (diversity + budget); LangGraph runs only the needed retrievers; no LLM call without evidence; answer cache; SSE event order and TTFT ≤ total; percentile maths |
| `tests/test_indexing_v2.py` | Python chunks with symbols and line ranges; markdown/config classification; file filters; commit chunks; **full → incremental on a real git repo**: modify / rename / delete handled, untouched files not re-embedded, only the changed function re-embedded; no-op update embeds nothing; full-index fallback |
| `tests/test_real_chroma.py` | Indexer + hybrid search against **real ChromaDB**, including the `$and`/`$in` delete filter |
| `tests/test_api_v2.py` | Health/readiness; register/login/refresh/me; `AUTH_REQUIRED` enforcement; login rate limit; `/api/chat`; v1 `/api/query` response shape; SSE streaming; feedback + latency metrics; webhook signature rejection, **duplicate delivery ignored**, branch/repo filtering, ping, issue/PR routing; CI webhook; missing secret → 503; KB status/reindex/commits; `/app` page |
| `tests/test_integrations_v2.py` | GitHub PR/issue documents with pagination and linked issues; rate-limit wait and retry; embedding batching and query cache; LLM provider switch, missing-key error and fallback; Redis cache round trip (fakeredis) |
| `tests/test_api.py`, `test_code_parser.py`, `test_hybrid_retriever.py` | v1 tests, still passing |

Tests never call real LLMs or GitHub. They use a fake chat model, a deterministic embedder and mocked HTTP transports, so CI is fast and free.

## Manual / end-to-end checks
- Browser: the `/app` dashboard was driven with Playwright against a running API (real ChromaDB, fake LLM). Ask → streamed answer → evidence panel → citation click; Latency, Knowledge base, Commits and Evaluation tabs; phone-width layout. **No console errors.**
- Benchmark scripts (`evaluation/latency_benchmark.py`, `run_eval_v2.py`) were smoke-tested against that server. Those runs used a fake model, so their outputs were discarded and are not reported.
- **Real runs since then (2026-11-28/29):** see `docs/CHECKLIST.md`.
  - **Local stack on Windows:** real index; `/api/health`, `/api/query` and `/api/chat/stream`; `/app` login and streaming chat.
  - **Signed-webhook incremental update** for a real commit.
  - **Latency and evaluation** with Gemini and `llama3.2:1b` (`docs/LATENCY_ANALYSIS.md`, `docs/EVALUATION_REPORT.md`).
  - **Podman image build + smoke test, and Android build + unit tests,** in GitHub Actions.
  - **Not done:** running the Android app on a device, and a live server deployment.

## AI-assisted test generation (Qodo / CodiumAI)
* `.github/workflows/test-gen.yml` runs **Qodo Cover** (`cover-agent`; CodiumAI is now Qodo; unmaintained since June 2025 but functional) on a chosen source file. It measures coverage before and after, and writes a results table (`scripts/coverage_summary.py`) to the run summary. Generated tests go to an `ai-tests/<run>` branch as a **draft PR**.
* `.github/workflows/ai-review.yml` runs **Qodo PR-Agent** (`pr-agent==0.50.0`), which posts a description and review comments.
* **Human review is required:** read each generated test, delete tests that only assert implementation details or have flaky timing, and keep the ones that check real behaviour.
* **Record your results here:**

| Run | Source file | Tests generated | Passed | Failed | Coverage before → after | Kept after review |
|---|---|---:|---:|---:|---|---:|
| 46193818466 (2026-11-28 21:52 UTC, qodo-cover 0.3.10, `gemini/gemini-3.5-flash-lite`) | `rag/evidence.py` | 4 | 67 of 68 run (1 skipped) | 0 | **`rag/evidence.py` 92.86% → 98.81%** (78 → 83 of 84 lines); whole project 68.6% → 68.8% | pending the author's review in draft PR #1 |

**How these numbers were produced:** from the run's artifact `qodo-cover-results` (`coverage-before.xml`, `coverage-after.xml`, `after.xml`), using `scripts/coverage_summary.py`; per-file rates are from the Cobertura XML.

**The 4 generated tests** (branch `ai-tests/46193818466`):
- `build_url` returns `None` without a path;
- a GitHub URL gets an `#L10-L15` line anchor;
- `Evidence.label` falls back to the source type;
- `_as_int` rejects lists and non-numeric strings.

**Reviewer's note:** the last test exercises a private helper (`_as_int`), which is an implementation detail. That is the kind of test the review guidance says to question.

**Qodo PR-Agent (`ai-review.yml`)** ran on PR #1 (run 46194737093, `gemini/gemini-3.5-flash-lite`). It rewrote the PR description and posted a **"PR Reviewer Guide"** comment as `github-actions[bot]`: estimated review effort 1/5, "PR contains tests", no security concerns.
- **An earlier run exited 0 without posting anything,** because the GitHub provider extra was missing (`No module named 'github'`).
- **Fix:** the workflow now installs `pr-agent[github]==0.50.0` with `PyGithub==2.10.0`, and **fails** if PR-Agent logs "Failed to process the command".

**Note on the workflow:** generation worked, but the workflow's final step failed with *"GitHub Actions is not permitted to create or approve pull requests"*. This is a repository setting that is off by default. The PR was opened by the author from the branch the workflow had pushed. To let the workflow open PRs itself, enable *Settings → Actions → General → Workflow permissions → Allow GitHub Actions to create and approve pull requests*.
