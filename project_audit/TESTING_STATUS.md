# TESTING STATUS — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Audit date:** 2026-11-27  
**Scope:** Automated tests, CI, Qodo/AI-assisted testing, manual/E2E checks.  
**Note:** The test suite was **not executed in this environment**. Statuses rely on the project's own docs (docs/TESTING.md, docs/CHECKLIST.md) and CI result notes (49 passed on 2026-11-26, Python 3.12/3.13).

---

## 1. Automated test suite (pytest)

| Test file | What it proves | Status | Verification result |
|-----------|----------------|--------|---------------------|
| `tests/test_api.py` | `/api/health` returns healthy | IMPLEMENTED + TESTED | Not run here |
| `tests/test_api_v2.py` | Health/readiness; register/login/refresh/me; `AUTH_REQUIRED`; login rate limit; `/api/chat`; v1 `/api/query` shape; SSE streaming; feedback + latency metrics; webhook signature rejection, duplicate delivery ignored, branch/repo filtering, ping, issue/PR routing; CI webhook; missing secret → 503; KB status/reindex/commits; `/app` page | IMPLEMENTED + TESTED | Not run here |
| `tests/test_rag_v2.py` | Intent routing; source-type filtering; BM25 index reused until KB changes; LangChain retriever output; GitHub URLs with line anchors; citation checker; evidence packing (diversity + budget); LangGraph runs only needed retrievers; no LLM call without evidence; answer cache; SSE event order and TTFT ≤ total; percentile maths | IMPLEMENTED + TESTED | Not run here |
| `tests/test_indexing_v2.py` | Python chunks with symbols and line ranges; markdown/config classification; file filters; commit chunks; full → incremental on a real git repo (modify/rename/delete handled, untouched files not re-embedded, only changed function re-embedded); no-op update embeds nothing; full-index fallback | IMPLEMENTED + TESTED | Not run here |
| `tests/test_real_chroma.py` | Indexer + hybrid search against **real ChromaDB**, including `$and`/`$in` delete filter | IMPLEMENTED + TESTED | Not run here |

| `tests/test_integrations_v2.py` | GitHub PR/issue documents with pagination and linked issues; rate-limit wait and retry; embedding batching and query cache; LLM provider switch, missing-key error and fallback; Redis cache round trip (fakeredis) | IMPLEMENTED + TESTED | Not run here |
| `tests/test_code_parser.py` | v1 CodeParser extracts Python structure | IMPLEMENTED + TESTED | Not run here |
| `tests/test_hybrid_retriever.py` | v1 `reciprocal_rank_fusion` weighting and preservation | IMPLEMENTED + TESTED | Not run here |
| `tests/conftest.py`, `tests/fakes.py` | Isolated settings, in-memory DB/cache, fake vector store and LLM, deterministic embedder, sample collection | IMPLEMENTED | Test support, not a test case |

**Reported CI result:** 49 passed (2026-11-26, Python 3.12/3.13, per docs/TESTING.md).  
**This audit's verification:** Not executed. Tests use fakes/mocks; no real LLM, GitHub, or network calls.

**Test doubles used (good practice):**
- `tests/fakes.py`: `FakeCollection` (Chroma-like), `fake_embed` (deterministic bag-of-words), `sample_collection()`.
- fakeredis for Redis cache round-trip.
- `httpx.MockTransport` for GitHub/embedding HTTP.
- `langchain_core.language_models.fake_chat_models.GenericFakeChatModel` for LLM.
- `backend.jobs.indexer_factory` override to inject a fake indexer.

**Coverage configuration:** `--cov=backend --cov=rag --cov=ingestion --cov=database` (CI). No coverage gate enforced.

---

## 2. Test environment and dependencies

| Dependency | Purpose | Version (from requirements-dev.txt) |
|------------|---------|-------------------------------------|
| pytest | Test runner | 9.1.1 |
| pytest-cov | Coverage | >=6,<8 |
| ruff | Lint | >=0.11,<1 |
| fakeredis | Redis test double | >=2.26,<3 |
| matplotlib | Graphs for evaluation | >=3.8,<4 |
| (via requirements.txt) fastapi, pydantic, chromadb, uvicorn, bm25s, langchain-core, langchain-openai, langchain-ollama, langgraph, httpx, redis, PyJWT | Runtime | Pinned |

**CI runs on:** `ubuntu-latest`, Python 3.12, installs `requirements-dev.txt`.  
**Local dev:** `py -3.12 -m venv .venv; .venv\Scripts\activate; pip install -r requirements-dev.txt; python -m pytest -q`.

---

## 3. CI test job (`.github/workflows/ci.yml`)

| Step | Details |
|------|---------|
| Checkout | `actions/checkout@v4`, `fetch-depth: 0` (indexer tests use real git history) |
| Setup Python | `actions/setup-python@v5`, Python 3.12, pip cache keyed on `requirements-dev.txt` |
| Install | `python -m pip install -r requirements-dev.txt` |
| Ruff | `ruff check . --output-format github` |
| Tests | `python -m pytest -q --cov=backend --cov=rag --cov=ingestion --cov=database --cov-report=term-missing --cov-report=xml:coverage.xml --junitxml=pytest-results.xml` |
| Upload artifacts | `coverage.xml`, `pytest-results.xml` (14-day retention) |
| Container job | `podman build -f Containerfile -t repository-history-assistant:ci`, smoke test (`curl /api/health` for 30s) |
| Android job | `gradle --no-daemon testDebugUnitTest assembleDebug` (Java 17, Gradle 8.9) |


## 4. Qodo / AI-assisted testing integration

| Workflow | Purpose | Status | Verification |
|----------|---------|--------|--------------|
| `.github/workflows/test-gen.yml` | Qodo Cover (`cover-agent`): coverage before/after, generates tests into a draft PR for human review | IMPLEMENTED (coded) | Not run; requires OPENAI_API_KEY; results table in TESTING.md is `pending` |
| `.github/workflows/ai-review.yml` | Qodo PR-Agent (`pr-agent==0.50.0`): PR describe + review comments | IMPLEMENTED (coded) | Not run; requires OPENAI_API_KEY |

**Safety rules documented:** generated tests go to a draft PR; human review required; delete tests that only assert implementation details or have flaky timing; Qodo Cover is unmaintained since 2025-06 (pin a commit SHA).

---

## 5. Manual / end-to-end checks (reported, not verified here)

| Check | Details | Status |
|-------|---------|--------|
| `/app` dashboard via Playwright | Ask → streamed answer → evidence panel → citation click; Latency, KB, Commits, Eval tabs; phone-width layout; no console errors | Reported (build environment) |
| Latency benchmark smoke test | Ran against the server with a fake model; outputs discarded, not reported | Reported |
| Real-model run | Not done | ⬜ Pending (CHECKLIST.md item 17) |
| Latency benchmark v1 vs v2 | Not done | ⬜ Pending (item 18) |
| Evaluation v2 with `questions_v2.json` | Not done; `questions_v2.json` does not exist (only `.example`) | ⬜ Pending (item 19) |
| Sweep-equivalent demo (issue → draft PR) | Not done | ⬜ Pending (item 20) |
| Qodo Cover + PR-Agent results table | Not done | ⬜ Pending (item 21) |
| Live server deploy + backup/restore drill | Not done | ⬜ Pending (item 22) |

---

## 6. Testing gaps

| Gap | Location | Impact | Recommended action |
|-----|----------|--------|--------------------|
| Suite not run in this environment | `tests/` | Cannot confirm 49-pass claim locally | Run `python -m pytest -q` (Milestone 1) |
| No real-LLM tests | All tests use `GenericFakeChatModel` | Cannot validate generation quality | Manual 5-question smoke test (Milestone 1) |
| No `questions_v2.json` | `evaluation/questions_v2.example.json` only | v2 evaluation cannot run | Create verified `questions_v2.json` (Milestone 3) |
| No coverage gate | CI uploads coverage but doesn't enforce a threshold | Coverage could silently drop | Add `--cov-fail-under` if desired |
| Qodo Cover unmaintained | `test-gen.yml` (unmaintained since 2025-06) | May break in future | Pin a commit SHA; monitor |
| Android unit tests limited | Only `SseParserTest.kt` visible | Low Android test coverage | Expand tests before build (Milestone 4) |
| No E2E test against real stack | Playwright run was against fake model | No end-to-end confidence | Run Playwright against real stack after Milestone 1 |

---

## 7. Testing verdict

**Automated unit/integration tests:** Well-structured, comprehensive, and use appropriate fakes/mocks (no real network/LLM). 49 tests reported passing in CI. **Not yet executed in this environment** — treat as IMPLEMENTED + TESTED-per-project-docs, not VERIFIED.

**End-to-end / real-model testing:** Not done. All v2 latency/evaluation result files are pending. This is the largest testing gap and must be closed before any claim of "working" v2 behavior.

**Qodo/AI testing:** Workflows are coded but require API keys and human review; results are pending.

**Recommended next step:** Run `python -m pytest -q` and `ruff check .` locally as part of Milestone 1, then proceed to real-model runs.
