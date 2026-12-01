# Latency analysis

> Rule: every number in this file must come from a file in `evaluation/results/`. The v2 rows below stay
> "pending" until you run the benchmark on your machine or server. Paste the numbers it prints and commit the JSON.

## 1. Baseline (v1, measured)

From `evaluation/metrics.json` and `evaluation/baseline_metrics.json` (unchanged; byte-identical to the author's v1 project): 20 questions, Llama 3.2 1B on the author's **Ubuntu VM** (October 2026), `num_predict=60`, `num_ctx=1536`, top-5, timeout 45 s.

| Configuration | Average | Median | Min | Max | Notes |
|---|---:|---:|---:|---:|---|
| No RAG (LLM only) | 11.32 s | – | 7.20 s | 45.09 s | 1 timeout (5%) |
| v1 RAG (semantic) | **37.11 s** | 36.33 s | 8.33 s | 67.63 s | 6 of 20 answers (30%) were fallbacks after the LLM timed out |
| v1 retrieval only (semantic) | 0.183 s | | | | from `retrieval_comparison.json` |
| v1 retrieval only (hybrid) | 0.154 s | | | | |

**Diagnosis:** retrieval was about 0.5% of the time. The local 1B model's generation dominated, and the user saw nothing until the full answer was ready, because there was no streaming.

## 2. What v2 changes, and why

| # | Change | Where | Expected effect (to be measured) |
|---|---|---|---|
| 1 | **Streaming** (SSE) and time-to-first-token (`ttft_ms`) recorded | `rag/pipeline.py`, `/api/chat/stream` | Perceived wait ≈ TTFT, not full generation time |
| 2 | **Hosted fast model** via an OpenAI-compatible API, with Ollama as fallback | `rag/llm.py` | Removes the CPU-bound local generation bottleneck |
| 3 | **Answer cache** (Redis), keyed by question + `last_indexed_sha` + model | `rag/pipeline.py`, `rag/cache.py` | Repeat questions skip retrieval and the LLM; a new commit invalidates the cache automatically |
| 4 | **Query-embedding cache** | `rag/embeddings.py` | Skips the embedding call for repeated or rephrased-identical queries |
| 5 | **Warm-up** at startup + Ollama `keep_alive` | `backend/main.py`, `.env` | No cold model load on the first question |
| 6 | **Parallel retrieval branches** (LangGraph fan-out) | `rag/graph.py` | Retrieval time ≈ slowest branch, not the sum |
| 7 | **BM25 index reused** (v1 rebuilt it per query); dense query asks for `4×k`, not the whole collection | `rag/hybrid_v2.py` | Lower retrieval time as the knowledge base grows |
| 8 | **Rule-based intent routing** (no LLM router) | `rag/graph.py` | Avoids one extra LLM round trip |
| 9 | **Context budget** (`MAX_CONTEXT_CHARS`) and top-K | `rag/graph.py` | Fewer prompt tokens → lower TTFT |
| 10 | Persistent HTTP / Chroma clients, timeouts and fallback | `rag/embeddings.py`, `rag/store.py`, `rag/llm.py` | Lower overhead; bounded worst case |

## 3. How to measure

```bash
# stack running (local or live); log in if AUTH_REQUIRED=true
python -m evaluation.latency_benchmark --base-url http://127.0.0.1:8000 --runs 3 --label "groq llama-3.1-8b"
# change LLM_PROVIDER=ollama in .env, restart the api container, then:
python -m evaluation.latency_benchmark --base-url http://127.0.0.1:8000 --runs 3 --label "ollama llama3.2:1b"
```
For a provider with a per-minute limit (for example Gemini's free tier), add `--delay 6`. The wait is between requests and is **not** timed, and it is recorded in the result file. Without it, the first Gemini run here got HTTP 429 on many requests and was excluded (see §4).

Each run sends the 20 v1 questions (plus `questions_v2.json` if present) `--runs` times uncached, then once more cached. Results go to `evaluation/results/latency_<timestamp>.json`. P99 is reported only when there are at least 100 samples. The dashboard **Latency** tab shows live per-stage P50/P95/P99 from every recorded question.

For a clean **before/after on the same hardware**, also run v1's `evaluation/run_evaluation.py` on the same machine. Your PC is not the original VM.

## 4. Results (measured 28–29 Nov 2026)

**Machine for every row except the first:** Windows 11 Home laptop, Intel i5-1135G7 (4 cores / 8 threads), 7.7 GB RAM, NVIDIA MX350 2 GB (Ollama 0.40.19 runs `llama3.2:1b` about 31% on the GPU and 69% on the CPU), local `.venv`, Python 3.12.16, no containers. Gemini rows go over the internet to Google's OpenAI-compatible endpoint.
**Summary file:** `evaluation/results/step6_summary_20261128T204544Z.json`. It is computed only from the files named in each row.

| Configuration | n | Total P50 | Total P95 | Mean | First token P50 | First token P95 | Result files |
|---|---:|---:|---:|---:|---:|---:|---|
| v1 RAG, Ubuntu VM (baseline, unchanged) | 20 | 36.33 s (median) | – | 37.11 s | n/a (no streaming) | – | `evaluation/metrics.json` |
| No RAG, this PC (3 runs) | 60 | 6.38 s | 7.56 s | 6.42 s | n/a (no streaming) | – | `no_rag_run{1,2,3}_*_results.json` |
| v1 RAG, this PC (3 runs) | 60 | 9.64 s | 15.16 s | 10.63 s | n/a (no streaming) | – | `v1_rag_run{1,2,3}_*_results.json` |
| v2 · `llama3.2:1b` (same model as v1) · uncached | 60 | 32.16 s | 40.98 s | 27.69 s | **0.75 s** | 1.43 s | `latency_20261128T204424Z.json` |
| v2 · Gemini `gemini-3.5-flash-lite` · uncached | 60 | **1.41 s** | 2.87 s | 1.71 s | **1.16 s** | 2.41 s | `latency_20261128T193928Z.json` |
| v2 · cached (Gemini config) | 20 | 0.027 s | 0.028 s | 0.025 s | 0.005 s | 0.006 s | `latency_20261128T193928Z.json` |
| v2 · cached (`llama3.2:1b` config) | 20 | 0.028 s | 0.047 s | 0.031 s | 0.005 s | 0.006 s | `latency_20261128T204424Z.json` |

v1 and no-RAG percentiles are pooled from the per-question `latency_seconds` of the 3 runs, using the same `summarize()` as v2. v1 runs in-process (no HTTP); v2 is measured by the client over HTTP with streaming. Errors: 0 in every row. **Excluded:** the first Gemini run (`latency_20261128T192129Z.json` and `eval_v2_20261128T1918…/1919…/1919…Z.json`), where the free tier's per-minute limit returned HTTP 429 for 25 of 60 latency requests. It was re-run with `--delay 6`.

**Per-stage breakdown (server side, uncached, P50 / P95 in ms):**

| Stage | v2 · Gemini | v2 · `llama3.2:1b` |
|---|---:|---:|
| retrieve_code (n=60) | 6.0 / 9.0 | 8.3 / 58.5 |
| retrieve_history (n=15, only history/bug questions) | 10.8 / 146.1 | 24.6 / 368.3 |
| retrieve_pr_issue (n=15) | 9.3 / 17.0 | 17.2 / 345.5 |
| rank | 0.26 / 0.47 | 0.36 / 1.34 |
| **generate** | **1261 / 2792** | **31884 / 40521** |
| server total | 1302 / 2818 | 31930 / 40580 |

(In the "cached" rows, the result file repeats the stage timings stored with the original answer, so only total and first-token times are meaningful for cached answers.)

## 5. Interpretation

1. **Generation is the bottleneck, and retrieval is not.** Retrieval branches take milliseconds (P50 6–25 ms) and ranking under 1.5 ms, while generation is 96.9% of server time with Gemini (1261 of 1302 ms) and 99.9% with `llama3.2:1b` (31884 of 31930 ms). This confirms the v1 diagnosis on the same machine.
2. **With the same model, v2's full answer is slower than v1's, but the first words arrive much sooner.** With `llama3.2:1b` on this PC, v1's full answer takes P50 9.64 s, while v2's takes P50 32.16 s. v2 lets the model write up to 400 tokens (v1 stopped at 60, which cut many answers short) and sends a larger evidence context (up to 9,000 characters). Because v2 streams, the first text appears after **0.75 s (P50)**, against roughly the whole 9.6 s wait in v1. Architecture alone improves *perceived* latency, not the time to the full answer.
3. **The model and provider give the biggest end-to-end gain.** Switching v2 to Gemini `gemini-3.5-flash-lite` brings the full answer to **1.41 s P50 / 2.87 s P95**, about 6.8× faster than v1's P50 on the same PC (9.64 s) and about 26× faster than the v1 baseline median on the Ubuntu VM (36.33 s, different hardware). First token: 1.16 s P50.
4. **The cache removes almost all the work for repeated questions:** about 27–28 ms end to end with either model, and keys include `last_indexed_sha`, so a new commit never serves a stale answer.
5. **Gemini streams in a few large chunks** (4 token events in a test request on 29 Nov), so its first-token time is close to its total time. The local model streams token by token, which is why its first token arrives earlier than Gemini's even though its total is about 23× longer.
6. **Cost and limits:** Gemini was used on the free tier. It needed a 6 s spacing between requests to stay under the per-minute limit, which is fine for a demo but not for heavy multi-user load. A local model avoids per-query cost but needs a much stronger GPU than the 2 GB MX350 to be fast.

**Limitations:** 20 questions; one repository; one laptop; Gemini times include internet latency and provider load; the first Gemini call of a session was excluded by the benchmark's warm-up request; the v1 Ubuntu numbers come from different hardware and are kept only as the historical baseline.
