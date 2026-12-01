# Productivity pilot (objective 7): with the assistant vs GitHub search only

**What this is:** a small timed **pilot** run by the author (n = 1). It is not a user study. Report it as a pilot with its limits: one participant who already knows the repository a little, 6 tasks, and self-timing.

**Repository:** `Rmehta26/AI-Email-Automation-System`. Reference answers: `evaluation/questions_v2_review.md`. **Don't look at them until you have answered.**

## How to run it (about 20 minutes)
1. **Tasks marked Tool:** use the dashboard (live site, Gemini model). You may open the cited evidence links.
2. **Tasks marked Manual:** use only github.com (code search, file browsing, commits). No AI tools.
3. **Timing:** start a stopwatch when you read the task and stop it when you have written your answer.
4. **Check:** compare your answer with the reference and mark it correct (Y), partly correct (P) or wrong (N).

| # | Task (from the verified set) | Method | Minutes | Correct (Y/P/N) |
|---|---|---|---:|---|
| 1 | C06: How does `/predict` decide whether an email is spam, and what confidence does it return? | Tool | 2 | N |
| 2 | C18: What columns does the `emails` table have? | Manual | 2.5 | Y |
| 3 | C23: How does the processor choose between real IMAP email and mock mode? | Tool | 1 | Y |
| 4 | C12: How does `/extract-actions` find action items without Gemini? | Manual | 3 | N |
| 5 | B02: What happens to an email's status if PATCH sends only a reply? Why? | Tool | 1 | Y |
| 6 | H04: What did the most recent commit change, and why? | Manual | 2 | Y |

## Results (run by the author on 2026-11-30)
- **With the tool:** mean **1.33 min** per task, **2 of 3** correct.
- **Manual:** mean **2.5 min** per task, **2 of 3** correct.
- **Preliminary finding:** tool tasks took about **47% less time** (1 − 1.33/2.5 = 46.7%), with the same number of correct answers.
- **Misses, reported as found:**
  - **C06 (tool):** the assistant gave an irrelevant answer.
  - **C12 (manual):** the answer did not address the question asked.
- **Limits:**
  - n = 1;
  - the tasks differ between the two methods;
  - the author helped build both the repository and the questions;
  - self-timed and self-marked.

  This is not evidence that the tool is definitively better.
- Raw data: `evaluation/results/productivity_pilot_2026-11-30.json`.

## Raw answers (to be added by the author)
Paste the six written answers here, so the marks can be checked:

1. C06 (tool):
2. C18 (manual):
3. C23 (tool):
4. C12 (manual):
5. B02 (tool):
6. H04 (manual):
