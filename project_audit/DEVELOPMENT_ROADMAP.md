# DEVELOPMENT ROADMAP — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Date:** 2026-11-27  
**Author:** Cline (Senior Software Architect / DevOps / AI-ML)  

---

## 1. Executive Summary & Verification Taxonomy

The **Repository History Assistant v2** codebase is architecturally solid and features extensive source code implementation across backend services, RAG workflows, ingestion engines, web interfaces, and CI/CD pipelines. 

To govern the transition from code-complete status to production deployment, features are strictly classified into five operational tiers:

- **IMPLEMENTED**: Code exists and is structurally complete, but has not been executed end-to-end in this target environment.
- **TESTED**: Unit/integration tests exist covering the logic, and automated CI reports 49/49 passing tests (as of 2026-11-26).
- **VERIFIED**: Executed live end-to-end in the target environment with verified artifacts and logs (currently only v1 Phase-0 baseline is verified).
- **PARTIAL**: Basic structure exists, but functional aspects (e.g. role-based authorization enforcement, non-Python symbol parsing, multi-repo selection UI) are incomplete.
- **MISSING**: Feature or artifact is uncreated (e.g. `questions_v2.json` evaluation dataset, v2 benchmark output JSONs, Prometheus metrics endpoint).

---

## 2. Feature Implementation Status Summary Matrix

| Subsystem | Implemented | Tested | Verified | Partial | Missing |
|-----------|-------------|--------|----------|---------|---------|
| **Backend API Core** | FastAPI lifespan, CORS, error handling, config | 49 unit tests | ❌ | Admin RBAC endpoint checks | Prometheus `/metrics` |
| **Authentication & Security** | JWT access/refresh, scrypt hashing, rate limit | `test_api_v2.py` | ❌ | Role enforcement per route | Token revocation/blacklist |
| **Ingestion Engine** | AST chunker, full/incremental indexer, diff parser | `test_indexing_v2.py` | ❌ | Polyglot symbol parsing (Python only) | PR diff content indexing |
| **RAG & LangGraph** | Routing, parallel retrievers, RRF, citation check | `test_rag_v2.py` | ❌ | Prompt A/B testing | Answer faithfulness check |
| **Retrieval Stack** | Chroma dense, BM25S lexical, weighted RRF | `test_real_chroma.py` | ❌ | Single repo/branch context | Multi-repo index filter |
| **Database & Caching** | SQLite WAL schema, Redis + fallback cache | `test_integrations_v2.py` | ❌ | In-memory BM25 cache single-worker | Token usage cost logging |
| **Evaluation Suite** | Latency benchmark, quality eval runners | `common_v2.py` harness | Phase-0 Baseline | `questions_v2.example.json` template | `questions_v2.json`, v2 result JSONs |
| **Web Dashboard** | SPA dashboard (`/app`), v1 dashboard (`/`) | Static serve test | ❌ | Single-file HTML layout | Framework SPA (React/Vue) |
| **Android Client** | Jetpack Compose, Retrofit SSE, DataStore | `SseParserTest.kt` | ❌ | Gradle wrapper generation | SDK compilation & emulator run |
| **CI/CD & DevOps** | 8 GitHub Actions, Podman dev/prod compose | YAML validated | ❌ | Trivy exit code (report only) | GitHub Secrets configuration |
| **Production Deployment** | Caddyfile, backup/restore scripts, systemd unit | Script syntax | ❌ | Server infrastructure | Live domain + HTTPS verification |

---

## 3. Sequential Development Roadmap & Execution Phases

### Phase 1: Local Stack Initialization & Smoke Test (Milestone 1)
- **Goal:** Validate end-to-end execution of the backend stack on the local Windows PC using Podman and Ollama.
- **Status:** READY FOR EXECUTION (Requires user approval for prerequisite setup).
- **Tasks:**
  1. Create `.env` from `.env.example` with local configuration parameters.
  2. Pull Ollama models (`nomic-embed-text` and `llama3.2:1b`).
  3. Start Podman stack (`podman compose -f compose.yaml -f compose.dev.yaml up -d --build`).
  4. Perform initial repository indexing via `scripts/index_repo.py --mode full`.
  5. Verify readiness via `GET /api/health/ready` and ask 5 test questions with citation verification.
- **Verification Criteria:** Active API responding on port 8000 with valid citation URLs.

---

### Phase 2: CI/CD Pipeline & Security Automation (Milestone 2)
- **Goal:** Establish continuous integration and automated security scanning on GitHub.
- **Status:** IMPLEMENTED (Coded; pending initial repo push).
- **Tasks:**
  1. Push local git history to GitHub repository.
  2. Trigger `.github/workflows/ci.yml` (ruff linting, pytest suite with coverage, Podman build smoke test).
  3. Trigger `.github/workflows/security.yml` (gitleaks secret scan, pip-audit vulnerability check, Trivy container scan).
  4. Configure repository secrets (`KB_API_URL`, `KB_WEBHOOK_SECRET`) for `.github/workflows/kb-update.yml`.
- **Verification Criteria:** Green build badges for CI and Security workflows on GitHub.

---

### Phase 3: Benchmarking & Quantitative Evaluation (Milestone 3)
- **Goal:** Measure real v2 system latency and quality metrics against the v1 baseline.
- **Status:** PARTIAL (Harness coded; dataset pending).
- **Tasks:**
  1. Create `evaluation/questions_v2.json` containing 20+ verified target repository questions across `bug`, `history`, `pr_issue`, and `docs` categories.
  2. Execute `python -m evaluation.latency_benchmark` to collect P50/P95/P99 latency breakdown and Time-To-First-Token (TTFT).
  3. Execute `python -m evaluation.run_eval_v2` to measure Source Hit Rate and Citation Validity.
  4. Generate comparison graphs and populate `docs/LATENCY_ANALYSIS.md` and `docs/EVALUATION_REPORT.md` with measured results.
- **Verification Criteria:** Generated result files `evaluation/results/latency_v2_*.json` and `evaluation/results/eval_v2_*.json`.

---

### Phase 4: Android Mobile App Compilation & Testing (Milestone 4)
- **Goal:** Compile and verify the Android mobile app client against the local backend.
- **Status:** IMPLEMENTED (Source complete; JDK/Android SDK execution pending).
- **Tasks:**
  1. Generate Gradle wrapper (`gradle wrapper`) in `android/`.
  2. Build debug APK using Android Studio or `./gradlew assembleDebug`.
  3. Execute Kotlin unit tests (`./gradlew testDebugUnitTest`).
  4. Launch Android Emulator and test SSE streaming responses, evidence rendering, and token storage via OkHttp/Retrofit.
- **Verification Criteria:** Successful APK build and verified SSE chat interaction on emulator.

---

### Phase 5: Autonomous AI Workflows & Test Generation (Milestone 5)
- **Goal:** Execute automated issue-to-PR code generation and AI test coverage expansion.
- **Status:** IMPLEMENTED (Workflows coded; API keys required).
- **Tasks:**
  1. Provide API keys (`ANTHROPIC_API_KEY` for Claude Code, `OPENAI_API_KEY` for Qodo).
  2. Trigger `issue-to-pr.yml` via `ai-fix` label on a sample issue to generate a draft PR.
  3. Trigger `test-gen.yml` via `ai-tests` label to run Qodo Cover and report coverage delta in a draft PR.
  4. Document evidence and fill result tables in `docs/SWEEP_EVALUATION.md` and `docs/TESTING.md`.
- **Verification Criteria:** Active draft PRs generated with automated code/test changes and human-in-the-loop review.

---

### Phase 6: Cloud Production Deployment & Disaster Recovery Drill (Milestone 6)
- **Goal:** Deploy the stack to a production Linux server with HTTPS and verify backup/restore procedures.
- **Status:** IMPLEMENTED (Deployment scripts & Caddyfile complete; server infrastructure pending).
- **Tasks:**
  1. Provision rootless Podman environment on production server.
  2. Configure DNS records and deploy stack via `deploy/deploy.sh` with Caddy HTTPS proxy.
  3. Execute `.github/workflows/deploy.yml` CD pipeline with manual approval step.
  4. Perform data backup using `deploy/backup.sh` and execute a disaster recovery drill with `deploy/restore.sh`.
- **Verification Criteria:** HTTPS endpoint accessible with passing health checks and verified database restoration.

---

### Phase 7: Executive Summary & Competitive Pitch (Milestone 7)
- **Goal:** Compile final project deliverable slides and benchmarked value pitch.
- **Status:** PARTIAL (Market analysis complete in `COMPANY_VALUE_AND_COMPETITORS.md`; measured metrics pending).
- **Tasks:**
  1. Aggregate measured v1 vs. v2 performance numbers (latency reduction %, cache hit speedup, citation accuracy).
  2. Construct slide deck highlighting architectural advantages (incremental indexing, cost efficiency, local model privacy).
  3. Prepare live demonstration script for stakeholder presentation.
- **Verification Criteria:** Completed executive slide deck and verified demonstration script.

---

## 4. Architectural Gap Resolution Backlog (Post-Handover Enhancements)

| Gap / Feature Area | Scope & Impact | Recommended Solution | Priority |
|-------------------|----------------|----------------------|----------|
| **Role-Based Access Control (RBAC)** | Prevent non-admin users from accessing `/api/kb/reindex` | Apply `@requires_role("admin")` dependency on sensitive endpoints in `backend/routes/kb_routes.py`. | Medium |
| **Multi-Repository Selection** | Expand scope beyond single `github_repo` config | Add repo parameter to search routes and filter ChromaDB vectors by `repository` metadata. | Medium |
| **Polyglot Code Parsing** | Symbol extraction for Java/TypeScript/Go | Integrate tree-sitter parsers into `ingestion/chunkers.py`. | Low |
| **Token Usage & Cost Tracking** | Track API expenditure for hosted LLMs | Log prompt/completion token usage in `query_logs` SQLite table. | Low |
| **Answer Faithfulness Checking** | Detect hallucinations uncaught by citation regex | Implement NLI entailment evaluation node in LangGraph before output generation. | Low |

