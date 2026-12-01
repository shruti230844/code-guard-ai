# Slide outline (12 slides, about 10 minutes with the demo)

**Rules:**
- Each number comes from `evaluation/results/` or a GitHub Actions run. Use the source table in `DEMO_SCRIPT.md`.
- External facts come from `COMPANY_VALUE_AND_COMPETITORS.md`, checked 2026-11-29. Re-check prices just before presenting.

| # | Title | Content | Visual |
|---|---|---|---|
| 1 | Repository History Assistant v2 | Name, course, date; one line: "Answers *why* code is the way it is, from its history, with citations." | Logo or dashboard screenshot (take a real one) |
| 2 | The problem | Developers spend about 58% of their time understanding programs (Xia et al., IEEE TSE 2018). 61% search 30+ minutes a day, and only 33% trust AI accuracy (Stack Overflow 2024/2025). | Three big numbers with their sources |
| 3 | Objectives | The 8 objectives: understand repositories, history, hybrid retrieval, explain changes, debugging, automatic KB updates, productivity, evaluation. One tick or "partly" per objective, matching the final status table in `CHECKLIST.md`. | Checklist |
| 4 | Architecture | FastAPI + LangGraph (classify → parallel retrievers → rank → generate → verify); Chroma + BM25S + RRF; SQLite, Redis; Ollama or Gemini | Mermaid diagram from `ARCHITECTURE.md` |
| 5 | History as evidence (differentiator) | Code chunks with line ranges, plus commits, diffs, PRs, issues and a commit log. The answer cites the SHA, PR # and issue #. Measured: 5 of 5 live history and bug answers with valid citations, each citing the fix commit, PR and issue; "how many commits" = 9, which matches GitHub (`history_demo_20261129T020853Z.json`). | Screenshot of the "Why was `update_email_status` changed?" answer (take it from the dashboard) |
| 6 | Automatic knowledge-base updates | Signed webhook → dedup → incremental re-index → cache invalidation; `kb-update.yml`. Measured: after a real commit, 2 chunks re-indexed in 5.06 s; after merging 3 PRs, 46 chunks (6 PR/issue chunks) in 26.38 s. A duplicate delivery was ignored, and a bad signature got 401. | Sequence diagram; `webhook_incremental_2026-11-28.json`, `history_demo_20261129T020853Z.json` |
| 7 | **Live demo** | Follow `DEMO_SCRIPT.md` from 1:45 to 6:30 | — |
| 8 | CI/CD and security | `ci.yml`, `security.yml` (gitleaks, pip-audit, Trivy), `build.yml` (Podman image + smoke test), Android build; SHA-pinned actions; Qodo Cover 92.86% → 98.81% on `rag/evidence.py`; PR-Agent review | Screenshot of the green Actions page |
| 9 | Latency (same laptop) | Full answer P50/P95: no-RAG 6.38/7.56 s · v1 9.64/15.16 s · v2 `llama3.2:1b` 32.16/40.98 s · **v2 Gemini 1.41/2.87 s** · cached 0.027 s. Generation is 96.9–99.9% of server time. | Bar chart (P50 and P95) |
| 10 | Retrieval and answer quality | 60 verified questions × 3 runs: expected source retrieved Code 96.97%, History 90.91%, Bug 93.75%; valid citations 98.99–100%. Groundedness from human ratings and the productivity pilot only if filled in. | Table |
| 11 | Company value and competitors | Feature matrix: this project vs Copilot, Cursor, Sourcegraph, Unblocked, Greptile, DeepWiki (prices and dates from the doc). Position: explains history with evidence, self-hostable. | Matrix |
| 12 | Limits and next steps | Not deployed to a public server (Azure for Students plan ready); Android not run on a device; small evaluation; History and Bug questions often said "insufficient" before the new history. Next: deploy, a larger user study, more repositories. | Bullets |

**Speaker notes:**
- Slide 9: say that the v2 Gemini number uses a hosted model and v1 used a local one. Most of the speed comes from the model, not the retrieval (`LATENCY_ANALYSIS.md` §5).
- Slide 10: say that the History and Bug numbers come from **before** issues #1–#3 and PRs #4–#6 were added. If re-measured, report the new run file.
- Slide 12: History and Bug questions often said "insufficient" before the new history. After the fixes, the 5 live questions on slide 5 were answered with citations, but the 60-question set has not been re-measured.
