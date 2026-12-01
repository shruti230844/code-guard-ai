# LATENCY AND EVALUATION PLAN — Repository History Assistant v2

**Audited path:** `d:\repository-history-assistant-v2-merged final\repository-history-assistant-v2`  
**Audit date:** 2026-11-27  
**Note:** No latency/evaluation measurements have been taken in this environment. All result files are pending (`evaluation/results/` contains only `.gitkeep` and v1 Phase-0 files). This plan defines reproducible experiments; it does **not** fabricate results.

---

## 1. What the project currently measures

| Metric | Implemented? | Where | Notes |
|--------|--------------|-------|-------|
| End-to-end response latency | YES | `evaluation/common_v2.py` (`client_total_ms`), `rag/timing.py` (`total_ms`) | Client-side + server-side |
| Time to first token | YES | `client_ttft_ms`, server `ttft_ms` | Via SSE streaming |
| Query classification time | YES | `classify_ms` (`rag/graph.py`) | Rule-based, tiny |
| Embedding time | PARTIAL | Embedded inside `retrieve_*_ms` / `embedding_cache_hit` | Not broken out as a standalone stage |
| Vector retrieval time | YES | `retrieve_code_ms`, `retrieve_history_ms`, `retrieve_pr_issue_ms` | Per branch |
| BM25 retrieval time | PARTIAL | Inside the branch `retrieve_*_ms` (dense+keyword combined) | Not broken out separately |
| RRF/reranking time | YES | `rank_ms` (`rag/graph.py`) | |
| Context preparation time | PARTIAL | Inside `rank_ms` (pack_evidence + format_context) | Not broken out separately |
| LLM generation time | YES | `generate_ms` (`rag/graph.py`) | |
| Token usage | NO | Not tracked | Gap |
| Inference cost | NO | Not computed from tokens × price | Gap |
| P50, P95, P99 latency | YES | `rag/timing.py` (`percentile`, `summarize`); `/api/metrics/latency` | Nearest-rank percentile |

**Missing:** embedding time as standalone stage, BM25 time standalone, context-prep time standalone, token usage, inference cost.

---

## 2. Evaluation Dataset Requirements (`questions_v2.json`)

To run the v2 evaluation suite (`evaluation/run_eval_v2.py`), a verified dataset file `evaluation/questions_v2.json` must be constructed. Currently, only `questions_v2.example.json` exists as a template.

### Dataset Schema & Target Question Distribution
The evaluation dataset must contain at least 20-30 repository-specific questions structured across the 4 primary intent categories:

1. **Bug Investigation (`bug`) - Min 6 questions:**
   - Example: *"What commit introduced the rate limiter memory leak in auth?"*
   - Verification fields: `expected_files`, `expected_commit_shas`, `expected_keywords`.
2. **Commit History (`history`) - Min 6 questions:**
   - Example: *"How has the database migration logic evolved across recent PRs?"*
   - Verification fields: `expected_files`, `expected_keywords`.
3. **PR & Issue Intelligence (`pr_issue`) - Min 6 questions:**
   - Example: *"Which PR added support for background job retries and exponential backoff?"*
   - Verification fields: `expected_pr_numbers`, `expected_issue_numbers`, `expected_keywords`.
4. **General Code / Architecture (`docs` / `code`) - Min 6 questions:**
   - Example: *"How does the hybrid retriever combine Chroma dense vector search with BM25S scores?"*
   - Verification fields: `expected_files`, `expected_symbols`, `expected_keywords`.

---

## 3. Latency Benchmark Protocol & Metrics

### Harness Implementation
The latency benchmark is driven by `evaluation/latency_benchmark.py`. It executes concurrent or sequential requests against `POST /api/chat/stream` or `POST /api/query`.

### Measurement Categories
1. **Cold-start Latency (Uncached):**
   - Query executed with empty Redis/in-memory answer cache.
   - Measures raw pipeline overhead: Classification → Parallel Branch Retrieval → RRF Reranking → Context Packing → LLM Generation → Citation Verification.
2. **Warm-start Latency (Cached):**
   - Query repeated with identical `question + last_indexed_sha + model`.
   - Measures cache lookup and response assembly overhead (Target: < 50ms).
3. **Stage Breakdown Percentiles:**
   - Measures P50, P95, and P99 for `classify_ms`, `retrieve_ms`, `rank_ms`, `generate_ms`, and `ttft_ms` (Time To First Token).

---

## 4. Quality Benchmark Protocol (Retrieval & Grounding)

Driven by `evaluation/run_eval_v2.py`, the evaluation harness grades each response on 4 automated quality metrics:

1. **Source Hit Rate (`source_hit`):**
   - Percentage of queries where at least one ground-truth file/commit/PR expected by `questions_v2.json` is present in the retrieved evidence list.
2. **Citation Validity (`citation_validity`):**
   - Percentage of generated answers containing strictly valid `[E#]` markers that point to existent evidence items in the context.
3. **Keyword Coverage (`keyword_coverage`):**
   - Overlap percentage between answer text and expected domain keywords.
4. **Answer Groundedness / Faithfulness:**
   - Proportion of facts directly supported by evidence (evaluated via citation integrity checks).

---

## 5. Target SLAs & Baseline Comparison Plan

### Target SLAs (v2 Performance Goals)
| Metric | Target SLA (Ollama Local) | Target SLA (Hosted OpenAI/Anthropic) |
|--------|---------------------------|--------------------------------------|
| **TTFT (Time to First Token)** | < 1,500 ms | < 800 ms |
| **End-to-End Latency (Uncached)** | < 8,000 ms | < 4,000 ms |
| **End-to-End Latency (Cached)** | < 50 ms | < 50 ms |
| **Source Hit Rate** | ≥ 85% | ≥ 90% |
| **Citation Validity** | 100% | 100% |

### v1 Phase-0 Baseline vs. v2 Comparison Strategy
- **v1 Baseline (Recorded in `docs/V1_BASELINE.md`):**
  - Average latency: **11.88 seconds** per query (sequential full-collection search + un-optimized generation).
  - Source Hit Rate: **90%** (on 20 v1 tech questions).
- **v2 Objective:**
  - Demonstrate a **>40% reduction in total latency** for uncached queries via parallel retrieval and intent classification.
  - Demonstrate **<50ms response latency** for cached queries (0s LLM execution time).
  - Maintain or exceed 90% Source Hit Rate with 100% valid citations.

---

## 6. Step-by-Step Execution Instructions

Once the local application stack (Milestone 1) is running:

1. **Generate `questions_v2.json`:**
   ```powershell
   Copy-Item evaluation/questions_v2.example.json evaluation/questions_v2.json
   # Edit evaluation/questions_v2.json with 20+ verified repo questions
   ```
2. **Execute Latency Benchmark:**
   ```powershell
   python -m evaluation.latency_benchmark --endpoint http://127.0.0.1:8000 --questions evaluation/questions_v2.json --output evaluation/results/latency_v2_local.json
   ```
3. **Execute Quality Evaluation:**
   ```powershell
   python -m evaluation.run_eval_v2 --endpoint http://127.0.0.1:8000 --questions evaluation/questions_v2.json --output evaluation/results/eval_v2_local.json
   ```
4. **Generate Comparison Report & Metrics Summary:**
   ```powershell
   python -m evaluation.calculate_metrics --results-dir evaluation/results/
   ```
5. **Populate Documentation Artifacts:**
   - Update `docs/LATENCY_ANALYSIS.md` with measured P50/P95/P99 metrics from `latency_v2_local.json`.
   - Update `docs/EVALUATION_REPORT.md` with hit rate and citation validity numbers from `eval_v2_local.json`.
