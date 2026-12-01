# 10-minute demo script

**Goal:** show every rubric row in `PROFESSOR_REQUIREMENTS.md` working, using only measured numbers. Each number below comes from a file in `evaluation/results/` or from a GitHub Actions run, and each is named.

**Set up before the demo (not timed):**
1. Start the API with the Gemini configuration in a terminal:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
2. Check that `http://127.0.0.1:8000/api/health` returns `ok`, then log in at `http://127.0.0.1:8000/app`.
3. Ask one warm-up question so the embedding model is loaded.
4. Open these browser tabs:
   - the RHA repository's **Actions** page;
   - PR #1 (Qodo);
   - the target repository's issues and PRs;
   - `docs/ARCHITECTURE.md`.
5. **Fallback:** if Wi-Fi or Gemini fails, switch `.env` to `LLM_PROVIDER=ollama` and say so. Answers are slower (P50 32 s, measured).

| Time | Rubric row (weight) | What to show | What to say |
|---|---|---|---|
| 0:00–0:45 | Presentation (5%) | Title slide, then the problem slide | Developers lose time finding *why* code is the way it is. This tool answers from the code **and** its history, and cites every claim. |
| 0:45–1:45 | Multiple tools, coordinated flow (10%) | The LangGraph diagram in `ARCHITECTURE.md` | classify → parallel code / history / PR-issue retrievers → rank → generate → verify citations. No evidence means no LLM call. |
| 1:45–3:15 | RAG Q&A + LangChain (10%), prompt design and code search (5%) | Dashboard **Chat**: ask *"How does `/predict` decide whether an email is spam?"* Click a citation to open GitHub at the exact lines. | Hybrid search (Chroma vectors + BM25S, fused with RRF), function-level chunks with line ranges, an intent-specific prompt, and a streamed answer. |
| 3:15–5:00 | **Differentiator:** history as evidence | Ask *"Why was `update_email_status` changed?"*, then *"What caused the status to be wiped on PATCH?"* The answer cites the fix commit, PR #4 and issue #1. Then ask *"How many commits does the repository have?"* (commit-log evidence). | This is what code search alone can't answer. The reason comes from the commit message, PR and issue, and each one is cited. |
| 5:00–6:30 | Retrieval + automation pipeline (15%) | **Knowledge base** tab: the last incremental job shows changed files and new commits only. Then show `evaluation/results/webhook_incremental_2026-11-28.json`. | A signed GitHub webhook with dedup starts an **incremental** re-index. Only changed files are re-embedded, and the caches are invalidated. `kb-update.yml` does the same from Actions. |
| 6:30–7:45 | GitHub Actions CI/CD + Sweep (10%) | The Actions page shows `ci.yml`, `security.yml` (gitleaks, pip-audit, Trivy), `build.yml` (Podman image + smoke test) and the Android build, all green. | Every action is pinned to a commit SHA. Containers are proven on Linux in CI. Sweep's bot is discontinued: see `SWEEP_EVALUATION.md` for the equivalent and its status. |
| 7:45–8:30 | Test generation, Qodo (5%) | PR #1: coverage table and PR-Agent "PR Reviewer Guide" | Qodo Cover raised `rag/evidence.py` coverage from 92.86% to 98.81% (run 46193818466). A human reviewed the generated tests. |
| 8:30–9:30 | Prompt design and evaluation (5%), functional completeness (5%) | Results slide (numbers below) | All measured on this laptop, 3 runs each. Then limits: a pilot, not a user study. |
| 9:30–10:00 | Integration and documentation (5%), company value | The README doc list, then the competitor slide | Compared with GitHub Copilot, Sourcegraph Cody and others (sources and dates are in `COMPANY_VALUE_AND_COMPETITORS.md`). Self-hosted, and history-first. |

## Numbers you may say (with their source)

| Claim | Value | Source file |
|---|---|---|
| Full-answer latency, v2 + Gemini | P50 1.41 s, P95 2.87 s | `latency_20261128T193928Z.json` |
| First token, v2 + Gemini | P50 1.16 s | same |
| Full-answer latency, v1 (same PC) | P50 9.64 s, P95 15.16 s | `v1_rag_run{1,2,3}_*_results.json` (`LATENCY_ANALYSIS.md` §4) |
| Cached answer | P50 0.027 s | `latency_20261128T193928Z.json` |
| Share of server time spent in generation | 96.9–99.9% | `LATENCY_ANALYSIS.md` §4, from the latency files |
| 60 verified questions: expected source retrieved | Code 96.97%, History 90.91%, Bug 93.75% | `q60_summary_20261128T214039Z.json` |
| 60 verified questions: valid citations | 98.99–100% | same |
| Qodo Cover coverage of `rag/evidence.py` | 92.86% → 98.81% | GitHub run 46193818466, `TESTING.md` |
| Incremental update after merging PRs #4–#6 | 46 chunks embedded, 6 of them PR/issue chunks, in 26.38 s; duplicate delivery ignored; bad signature 401 | `history_demo_20261129T020853Z.json` |
| Live history and bug questions | 5 of 5 with valid citations; each "why" answer cites the fix commit, PR and issue; "how many commits" = 9 | same |

**Be honest about the limits:**
- In the 60-question runs (before the history fixes), History (54.55%) and Bug (62.5%) answers often said "insufficient evidence". The target repository had very little history then. Issues #1–#3 and PRs #4–#6 were added afterwards. The live demo shows the improvement on 5 questions, but the 60-question set has **not** been re-measured.
- For the PATCH bug, the assistant says the commit that *introduced* the bug isn't in its evidence. That is correct (it came with the initial import), and it shows the assistant doesn't claim a cause it can't prove.
- No public server: a GitHub-delivered webhook in production is **not verified**.
- The Android app is built and unit-tested in CI, but **not run on a device**.
- Groundedness ratings and the productivity pilot are reported only if the author has filled in `human_rating_2026-11-29.csv` and `productivity_pilot.md`.

**Do not claim** anything that isn't in this table or in a result file.
