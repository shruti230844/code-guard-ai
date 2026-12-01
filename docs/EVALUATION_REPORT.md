# Evaluation report

## 1. Research question
Does a RAG system that combines **code and development history** (commits, diffs, PRs, issues), with evidence citations, answer developer questions more reliably than an LLM without retrieval? What does the retrieval and orchestration cost in latency?

## 2. v1 results (measured, mid-term)
| Metric | No-RAG | v1 RAG |
|---|---:|---:|
| Questions | 20 | 20 |
| Success rate | 95% | 100% |
| Expected-source hit rate | n/a | 90% |
| Average keyword coverage | 23.71% | 17.25% |
| Average latency | 11.32 s | 37.11 s |
| Fallback answers (LLM timeout) | – | 30% |

Lessons:
- Keyword coverage under-rates grounded answers, so v2 adds citation validity and a human rating.
- The 1B model with `num_predict=60` truncated many answers.
- Latency was dominated by generation.

## 3. v2 method
* **Dataset:** the 20 v1 questions (`evaluation/questions.json`) plus your verified history, bug and PR questions in `evaluation/questions_v2.json`. Start from `questions_v2.example.json`, and only add questions whose correct answer you have checked in the target repository.
* **Runner:** `python -m evaluation.run_eval_v2 --base-url <url>` writes `evaluation/results/eval_v2_<timestamp>.json`.
* **Metrics per question:**
  - expected-source hit (same rule as v1, plus "git history" matches any commit evidence)
  - citation validity (every `[E#]` exists and the answer cites evidence)
  - evidence count, intent and prompt version
  - insufficient-evidence flag
  - keyword coverage (kept for comparability with v1)
  - client-side total time and time to first token
* **Human rating:** rate a sample of 20 answers yourself on a 1–3 scale for correctness and usefulness, using the 👍/👎 buttons or a spreadsheet. Report it separately.
* **Comparisons to run:**
  1. no-RAG vs v1 configuration vs v2.
  2. Semantic-only vs hybrid: set `KEYWORD_WEIGHT=0` to approximate semantic-only.
  3. Prompt versions: add `answer_v2.md` and change `ACTIVE` in `rag/prompts/__init__.py`.
  4. Models: local 1B vs a hosted model.

## 4. v2 results (measured 28–29 Nov 2026)

**Machine:** Windows 11 Home laptop (i5-1135G7, 7.7 GB RAM, NVIDIA MX350 2 GB), local `.venv`, except the "v1 RAG, Ubuntu VM" column, which is the unchanged baseline. **Questions:** the 20 v1 questions (`evaluation/questions.json`). The 60 verified v2 questions are evaluated separately below. **Runs:** 3 per configuration; values are the mean, with the range across runs in brackets when the runs differ. **Summary file:** `evaluation/results/step6_summary_20261128T204544Z.json`, computed only from the files listed in it.

| Metric | No RAG, this PC | v1 RAG, Ubuntu VM (baseline) | v1 RAG, this PC | v2 · `llama3.2:1b` | v2 · Gemini `gemini-3.5-flash-lite` |
|---|---:|---:|---:|---:|---:|
| Success rate | 100% | 100% | 100% | 100% | 100% |
| Expected-source hit rate | n/a | 90% | 90% | 85% | 85% |
| Citation validity rate | n/a | not measured | not measured | 80% (75–85) | **100%** |
| Insufficient-evidence rate | n/a | not measured | not measured | 28.33% (25–30) | 35% |
| Average keyword coverage | 24.16% (22.71–26.05) | 17.25% | not computed by the v1 script | 54.14% (50.67–59.70) | **68.56%** (63.75–72.92) |
| Answers that fell back after an LLM timeout | – | 30% | 0% | – | – |
| Latency | see `LATENCY_ANALYSIS.md` §4 | | | | |

Result files: no RAG `no_rag_run{1,2,3}_*`, v1 `v1_rag_run{1,2,3}_*`, v2 `llama3.2:1b` `eval_v2_20261128T195205Z.json`, `…200434Z.json`, `…201607Z.json`, v2 Gemini `eval_v2_20261128T192651Z.json`, `…192918Z.json`, `…193140Z.json` (run with `--delay 6`). **Excluded:** `eval_v2_20261128T191840Z.json`, `…191926Z.json`, `…191955Z.json`: Gemini free-tier per-minute limit (HTTP 429 on 23 of 60 requests).

**Split by what each question is about** (all 3 runs pooled, 42 answers for Q01–Q14 and 18 for Q15–Q20 per configuration):

| | v2 Gemini · Q01–Q14 | v2 Gemini · Q15–Q20 | v2 `llama3.2:1b` · Q01–Q14 | v2 `llama3.2:1b` · Q15–Q20 |
|---|---:|---:|---:|---:|
| Expected-source hit | 100% | 50% | 100% | 50% |
| Citation validity | 100% | 100% | 73.81% | 94.44% |
| Insufficient evidence | 7.14% | 100% | 33.33% | 16.67% |
| Keyword coverage | 81.67% | 37.96% | 64.84% | 29.17% |

### Findings
1. **Grounding:** with Gemini, every answer's citations were valid (100% in all 3 runs), against 80% with the 1B model. A stronger model follows the "cite `[E#]`" instruction far more reliably.
2. **Keyword coverage rose from 24.16% (no RAG, this PC) and 17.25% (v1 baseline) to 68.56% (v2 Gemini).** This partly reflects longer answers: v1 and no-RAG stop at 60 tokens, v2 at 400.
3. **Q15–Q20 ask about the Repository History Assistant's own history**, for example "the live repository timeline", "expandable evidence details" and `answer_generator.py`. They are not about `AI-Email-Automation-System`. v1's knowledge base was built mostly from that project's own repository (46 of its 53 chunks have `repository = /home/user/repository-history-assistant`), while v2 indexes only `AI-Email-Automation-System`. With Gemini, v2 answers "insufficient evidence" to all of them instead of inventing an answer. That is the intended behaviour, but it lowers the headline source-hit rate (85% against v1's 90%). The 1B model answered "insufficient" less often (16.67%) on these questions, so it more often attempted an answer although the indexed evidence does not cover these topics. Those answers have not been checked by hand.
4. **On the questions about the indexed repository (Q01–Q14), v2 found an expected source in 100% of answers** with both models.
5. **Q08 is a real v2 miss:** the README has a metrics table (lines 23–28: accuracy 95%, precision 100%, recall 90%, F1 94.7%), yet v2 with Gemini answered "insufficient" in all 3 runs. The README chunk it retrieved was evidently not the section with the table, a ranking or chunking weakness to fix.

### v2 on the 60 author-verified questions (`questions_v2.json`)

The questions were drafted from the indexed repository (`AI-Email-Automation-System` at `af384b8`), each with a reference answer and file:line evidence, and **verified by the author on 2026-11-29** (all 60 approved; review record: `evaluation/questions_v2_review.md`). Setup: v2 with Gemini `gemini-3.5-flash-lite`, fallback off, 3 complete runs (`--question-set v2 --delay 6 --retries 2 --abort-on-rate-limit`; 0 retries were needed), on this Windows PC. Files: `eval_v2_20261128T212400Z.json`, `eval_v2_20261128T213143Z.json`, `eval_v2_20261128T213913Z.json`; summary `evaluation/results/q60_summary_20261128T214039Z.json`.

| Per run | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Success rate | 100% | 100% | 100% |
| Expected-source hit | 95% | 95% | 95% |
| Citation validity | 100% | 98.33% | 100% |
| Insufficient evidence | 38.33% | 36.67% | 36.67% |
| Keyword coverage | 73.47% | 78.19% | 74.72% |

| By category (3 runs pooled) | Answers | Expected-source hit | Citation validity | Insufficient evidence | Keyword coverage |
|---|---:|---:|---:|---:|---:|
| Code (33 questions) | 99 | 96.97% | 98.99% | 19.19% | 87.21% |
| History (11) | 33 | 90.91% | 100% | 54.55% | 59.09% |
| Bug (16) | 48 | 93.75% | 100% | 62.50% | 62.50% |

**What this shows:**
- **Code questions are answered well:** the expected source is found in 97% of answers, and keyword coverage is 87%.
- **Questions about the whole history fail.** Examples are "how many commits", "time between commits" and "the only file changed after the import" (H03, H05, H06, H08, H09 were "insufficient" in all 3 runs). Retrieval returns the top-k chunks, not the complete `git log`, so v2 says the evidence is insufficient instead of guessing. A future improvement would be a git-log tool node for aggregate history questions.
- **Bug questions are often refused.** The bug prompt forbids claiming a cause without proof, so for code defects the model frequently declines to give a verdict. 9 bug questions were "insufficient" in all 3 runs.
- **The "insufficient" rate overstates failures.** It is a substring check, so an answer that gives the right facts but also says part of the evidence is insufficient still counts (keyword coverage for bug answers is 62.5%).

### After the history fixes: live demo on real merged changes (2026-11-29)
Two changes were made in response to the findings above:
1. **New `rag/history_overview.py`:** questions about the whole history now receive a commit-log evidence item.
2. **Real history in the target repository:** three real defects were reported as issues #1–#3 and fixed in PRs #4–#6, which are now merged.

A signed push webhook then indexed the merge incrementally: 46 chunks embedded, including 6 PR/issue chunks, in 26.38 s. Five history and bug questions were asked once each with Gemini. File: `evaluation/results/history_demo_20261129T020853Z.json`.

| Question | Citations valid | Cited evidence | Answered? |
|---|---|---|---|
| Why was `update_email_status` changed? | yes | commit `78ece83`, issue #1, PR #4 | yes: the cause and the fix |
| What caused the status to be wiped on a reply-only PATCH? | yes | `78ece83`, issue #1, PR #4, `main.py` code | yes: the mechanism. It says the commit that *introduced* the bug isn't in the evidence (it came with the initial import) |
| Why does the processor wait `API_TIMEOUT_SECONDS`? | yes | commit `b80c0bf`, PR #5, issue #2 | yes |
| Which issue reported the wrong split comment, and how was it fixed? | yes | issue #3, commit `051857b`, PR #6 | yes |
| How many commits, and what was the most recent change? | yes | commit log, PR #6, issue #3 | yes: **9** (matches GitHub), latest `445c1ae` |

This is **one run of 5 questions**, a demonstration and not a re-run of the 60-question evaluation. The History and Bug percentages above were measured **before** these changes and have not been re-measured.

### Improving bug questions (objective 5), 2026-11-30
**Diagnosis:** in the 60-question runs, bug questions usually retrieved the **right file but the wrong part of it**. Examples: `backend/main.py` without lines 160–173 (B04), and `auto_processor.py` without the processing loop (B05). All intents shared 6 evidence slots and 9,000 characters, and answers were cut at 400 tokens (C10).

**Change shipped:**
- Bug questions get **10 evidence chunks** and **16,000 characters** (`BUG_TOP_K`, `BUG_MAX_CONTEXT_CHARS`). Other intents are unchanged.
- `LLM_MAX_TOKENS` raised from 400 to 800.

**Re-measured** with the same 60 verified questions, model and settings (Gemini, fallback off, `--delay 6 --retries 2 --abort-on-rate-limit`, 3 complete runs) on the current index (`445c1ae`, after issues #1–#3 and PRs #4–#6). Summary: `q60_summary_20261130T153531Z.json`.

| Bug questions (48 answers) | Before (`q60_summary_20261128T214039Z`) | After (`q60_summary_20261130T153531Z`) |
|---|---:|---:|
| Answered with evidence (not "insufficient") | 37.5% | **56.25%** |
| Keyword coverage | 62.50% | **67.71%** |
| Citations valid | 100% | 100% |
| Expected source found | 93.75% | 81.25% |

| All 60 questions (180 answers) | Before | After |
|---|---:|---:|
| "Insufficient" (per run) | 36.67–38.33% | **26.67–30.00%** |
| Keyword coverage (per run) | 73.47–78.19% | **77.64–79.86%** |
| History: expected source / insufficient | 90.91% / 54.55% | **100%** / **39.39%** |
| Code: expected source / citations valid | 96.97% / 98.99% | 96.97% / 98.99% |

**The source-hit drop for bug questions** comes entirely from B07 and B08 (3/3 → 0/3). Both are about `frontend/app.py`, and neither is classified as a bug question, so the change does not touch them. Instead, `tests/test_database.py` (added in PR #4) now outranks `app.py`: for B08 it filled 4 of the 6 slots. B12 still misses `database.py`, as before.

**Two further experiments were measured and rejected** (their result files are kept):
- **Per-file cap** (at most 2 code chunks per file): 3 runs, `q60_summary_20261130T160408Z.json`. Bug "insufficient" 45.83%, keywords 62.50%, source hit 81.25%. No gain: with only 6 candidates, there was no other file to promote.
- **Cap plus 2× candidate pool:** only 2 complete runs, `q60_summary_20261130T162939Z.json`. The third run stopped on Gemini's daily quota (`eval_v2_20261130T162919Z.json`, `complete=false`, not used). Bug "insufficient" fell to 34.38%, but source hit fell to 75.00% and code-question citation validity to 93.94%. Not shipped.

**Caveats:**
- The reference answers were written at `af384b8`. Some (B01, B02, H04) describe code that PRs #4–#6 later changed, so keyword coverage on those questions can understate correct, up-to-date answers.
- **Deployed to the live server on 2026-11-30** (image `2ca28a0`; `bug_top_k` 10, `bug_max_context_chars` 16000 and `llm_max_tokens` 800 checked inside the running container).

### Productivity pilot (objective 7), 2026-11-30
The author did 6 tasks from the verified set: 3 with the assistant (live site, Gemini) and 3 with github.com only. Each task was timed with a stopwatch and self-marked against the reference answers. Raw data: `evaluation/results/productivity_pilot_2026-11-30.json`; protocol: `evaluation/productivity_pilot.md`.

| Method | Tasks | Minutes per task | Mean | Correct |
|---|---|---|---:|---:|
| Assistant | C06, C23, B02 | 2, 1, 1 | **1.33 min** | 2 of 3 |
| GitHub only | C18, C12, H04 | 2.5, 3, 2 | **2.50 min** | 2 of 3 |

**Preliminary finding:** tasks done with the assistant took about **47% less time**, with the same number of correct answers.

**Misses:**
- **C06 (assistant):** an irrelevant answer.
- **C12 (manual):** the answer did not address the question.

**Limits:** one participant who built the repository and the questions; six tasks; different tasks per method; self-timed and self-marked. This is a pilot, not a controlled study, and it does not show that the tool is definitively better. A study with classmates on an unfamiliar repository is the next step.

### Groundedness: AI-judge rating (not human)
At the author's request, the 20 sampled answers were rated by **Claude (an AI judge), not by a human**. This is reported separately from the human rating.
- **Sample:** 10 code, 4 history and 6 bug answers, from `eval_v2_20261128T212400Z.json` (Gemini, before issues #1–#3 and PRs #4–#6).
- **Method:** each answer was compared with the author-verified reference answer and with the repository code at `af384b8`. Each score has a written reason.
- **Files:** `evaluation/results/ai_rating_2026-11-29.csv` and `ai_rating_summary_2026-11-29.json`, produced by `python -m evaluation.ai_rating`.

| | Answers | Grounded Y / P / N | Grounded (Y) | Correct, mean 1–3 | Useful, mean 1–3 |
|---|---:|---|---:|---:|---:|
| **All** | 20 | 16 / 3 / 1 | **80%** | 1.85 | 1.95 |
| Code | 10 | 9 / 1 / 0 | 90% | 2.10 | 2.20 |
| History | 4 | 3 / 1 / 0 | 75% | 2.00 | 2.00 |
| Bug | 6 | 4 / 1 / 1 | 66.7% | 1.33 | 1.50 |

**What this shows:**
- **The assistant rarely makes things up.** 16 of the 20 answers stayed within their evidence. Low correctness comes mostly from honest "insufficient evidence" answers (9 answers scored 1), where retrieval missed the chunk that held the answer (for example `model_metrics.json` and `fallback_categorize`). That is a **retrieval-recall** problem, not hallucination.
- **The ungrounded and partly grounded cases:**
  - **B16 (not grounded):** claims the README has no metrics. It does, at lines 21–28; the retrieved README chunk was a different section.
  - **H04 (partly):** calls `bd38f8e` the most recent commit.
  - **C01 (partly):** repeats the 80/20 code comment.
  - **B04 (partly):** suggests a candidate commit without evidence.
- **One answer (C10) was cut off by the 400-token limit** before it stated what happens on failure. Raising `LLM_MAX_TOKENS` is a simple fix.

**Limits:**
- An AI judge is not a human study, and it may share the generator's blind spots.
- One rater, 20 answers.
- The retrieved chunk text was not stored, so "grounded" means consistent with the cited sources and the code.

### Human rating
**Not done yet:** the author's own ratings go in `evaluation/human_rating_2026-11-29.csv` (left empty on purpose). If they're filled in, report the agreement with the AI judge.

## 5. Threats to validity
- Small question set (20), and a single target repository. A larger verified set (`questions_v2.json`, about 60 questions about the indexed repository) is the next step.
- **v1 and v2 knowledge bases differ:** v1 indexed mostly its own repository, and v2 indexes the target repository. Q15–Q20 therefore cannot be compared like for like.
- The expected-source rule is lenient: `"git history"` matches **any** commit evidence, so a hit does not prove the right commit was found (for example Q16–Q18).
- Expected sources and keywords were written by the author.
- Keyword coverage is a weak proxy for answer quality, and it rises with answer length (60 tokens for v1 and no-RAG, 400 for v2).
- Hosted-model results depend on the provider. Gemini was used on the free tier with a 6 s gap between requests (not timed).
- The bug questions must reflect real bugs in the target repository. When the 60 questions were evaluated, the target repository had only 3 commits, so history and bug questions were limited. It now has 9, including 3 fix PRs.
