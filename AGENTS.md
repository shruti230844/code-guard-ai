# Agent instructions — Repository History Assistant v2

This repository already contains **v2**, built on top of v1. The professor rated v1 a good implementation.
Your job as the coding agent (Antigravity, Claude Code, etc.) is to **run, verify, fix and finish** it on the user's Windows PC, on GitHub and on the live server. **Do not rewrite it.**

## Read first
- `README.md`, then `docs/ARCHITECTURE.md`
- `docs/CHECKLIST.md`: what is tested and what still needs a real run (items 14–23)
- `docs/PROFESSOR_REQUIREMENTS.md`: the grading rubric. Every change must serve a row.
- `docs/DEPLOYMENT.md`, `docs/LATENCY_ANALYSIS.md`, `docs/EVALUATION_REPORT.md`, `docs/ANDROID_SETUP.md`

## Next tasks, in order
1. On Windows: install the prerequisites (ask first), create `.env`, run `podman compose -f compose.yaml -f compose.dev.yaml up -d --build`, run a full index, and ask 5 real questions. Fix any environment-specific issues.
2. Push to GitHub and get `ci.yml` and `security.yml` green. Fix whatever CI reports.
3. Build the Android app in Android Studio. It has not been compiled yet, so fix any compile errors without changing the API contract. Run it on the emulator.
4. Run `evaluation/latency_benchmark.py` and `run_eval_v2.py` against real models, and fill in `LATENCY_ANALYSIS.md` and `EVALUATION_REPORT.md` **from the result files only**.
5. Demo the Sweep-equivalent (`ai-fix` label) and Qodo workflows, and record the evidence.
6. Deploy to the live server (`docs/DEPLOYMENT.md` §2) after the user approves the purchase.
7. Turn `docs/COMPANY_VALUE_AND_COMPETITORS.md` plus the measured results into slides and a demo script.

## Rules
1. Work one task at a time. Show real command output before you mark anything done, and update `docs/CHECKLIST.md` and `CHANGELOG.md`.
2. **Never fabricate** test results, latency numbers or scores.
3. Keep v1 endpoints and all tests passing (`ruff check .` and `python -m pytest -q`). Add tests for new logic.
4. Podman only: `Containerfile`, `compose*.yaml`. Pin image tags. No `--network host`.
5. Secrets go only in `.env` or GitHub Secrets. Never print or commit them.
6. Answers must cite evidence and never claim a bug's cause without proof. AI-generated code is proposed only as **draft PRs**.
7. Do not add technologies outside the current stack without asking. The "future scale-up" list in ARCHITECTURE.md is deliberately out of scope.
8. **Ask the user before:** installing software, buying servers, creating tokens or webhooks or changing GitHub settings, pushing to `main`, or deploying.
