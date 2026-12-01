"""AI-judge rating of the 20 sampled answers (NOT a human rating).

Rater: Claude (the coding assistant), 2026-11-29, at the author's request. Each answer in
evaluation/human_rating_2026-11-29.csv was compared with the author-verified reference answer and
with the repository code at the evaluated commit af384b8. The retrieved chunk text was not stored
in the run file, so "grounded" means "every claim is consistent with the cited sources and the code".

Writes evaluation/results/ai_rating_2026-11-29.csv and ai_rating_summary_2026-11-29.json.
The human sheet is left empty for the author.

    python -m evaluation.ai_rating
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

SOURCE = Path("evaluation/human_rating_2026-11-29.csv")
OUT_CSV = Path("evaluation/results/ai_rating_2026-11-29.csv")
OUT_JSON = Path("evaluation/results/ai_rating_summary_2026-11-29.json")

# id: (correct 1-3, grounded Y/P/N, useful 1-3, reason)
RATINGS: dict[str, tuple[int, str, int, str]] = {
    "C01": (2, "P", 3, "Vectorizer and classifier settings all correct, but it also states an 80/20 split (from the code comment) next to test_size=0.25, which is a 75/25 split."),
    "C04": (1, "Y", 1, "Says the evidence is insufficient; the counts are in model_metrics.json, which was not retrieved. Honest abstention, no answer."),
    "C07": (1, "Y", 1, "Correctly says /predict calls extract_indicators but that its body was not retrieved; does not explain how indicators are computed."),
    "C10": (2, "Y", 2, "Prompt construction is correct and matches backend/main.py; the answer is cut off (token limit) before stating the fallback_reply result on failure."),
    "C13": (3, "Y", 3, "Correct model names in the correct order (omits only the repeated gemini-pro final fallback)."),
    "C16": (3, "Y", 3, "Matches the reference: train_and_save, load_ml_models, logging, metrics returned, HTTP 500 on error."),
    "C19": (1, "Y", 1, "Says the storage code was not retrieved; the JSON encode/decode in database.py is missing from the evidence."),
    "C22": (2, "Y", 2, "Database name email_assistant.db is correct; says the location is not in the evidence instead of BASE_DIR (project root)."),
    "C25": (3, "Y", 3, "Correct: up to 5 UNSEEN emails per cycle, text/plain preferred, HTML stripped with a regex."),
    "C28": (3, "Y", 3, "Correct: edit, Approve & Mark Sent, Save Draft Edits, Delete Record."),
    "H01": (3, "Y", 3, "Correct commit bd38f8e, author, date, message and the 12 files."),
    "H04": (1, "P", 1, "Wrong: names bd38f8e as the most recent commit; at the evaluated commit the latest was af384b8. Facts about bd38f8e are right, the 'most recent' claim is unsupported."),
    "H07": (3, "Y", 3, "Correct: SPAM_KEYWORDS came with the initial commit bd38f8e."),
    "H10": (1, "Y", 1, "Says the last training time is not in the evidence; trained_at in model_metrics.json was not used. Supporting details are accurate."),
    "B01": (2, "Y", 2, "Reaches the right facts (test_size=0.25 means 75/25, the comment says 80/20), but the first sentence is garbled ('does not split 75/25')."),
    "B04": (1, "P", 2, "Insufficient: fallback_categorize was not retrieved. Lists a 'Medium' confidence candidate commit without evidence of the rule; the next step (inspect fallback_categorize) is useful."),
    "B07": (1, "Y", 1, "Insufficient: the relevant part of frontend/app.py was not retrieved. Honest abstention."),
    "B10": (2, "Y", 2, "Shows both facts (sidebar says Gemini 1.5/2.0; backend tries gemini-3.6-flash first) but does not draw the conclusion 'No'."),
    "B13": (1, "Y", 1, "Insufficient: the /predict confidence code was not retrieved. Honest abstention."),
    "B16": (1, "N", 1, "Claims the README lists no model metrics, but README.md lines 21-28 contain a metrics table; the claim goes beyond what the retrieved README chunk showed."),
}


def main() -> None:
    rows = list(csv.DictReader(SOURCE.open(encoding="utf-8-sig")))
    if {r["id"] for r in rows} != set(RATINGS):
        raise SystemExit("rating ids do not match the sample")
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "question", "correct_1to3", "grounded_Y_P_N", "useful_1to3", "reason", "rater"])
        for r in rows:
            c, g, u, reason = RATINGS[r["id"]]
            w.writerow([r["id"], r["category"], r["question"], c, g, u, reason, "Claude (AI judge), not human"])

    def summarise(ids: list[str]) -> dict:
        vals = [RATINGS[i] for i in ids]
        grounded = Counter(v[1] for v in vals)
        return {
            "answers": len(vals),
            "correct_mean_1to3": round(sum(v[0] for v in vals) / len(vals), 2),
            "correct_distribution": dict(sorted(Counter(v[0] for v in vals).items())),
            "grounded": {k: grounded.get(k, 0) for k in "YPN"},
            "grounded_Y_percent": round(100 * grounded.get("Y", 0) / len(vals), 1),
            "useful_mean_1to3": round(sum(v[2] for v in vals) / len(vals), 2),
        }

    by_cat: dict[str, list[str]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r["id"])
    summary = {
        "rater": "Claude (AI judge) at the author's request - NOT a human rating; author review pending",
        "date": "2026-11-29",
        "sample": f"{SOURCE} (20 answers from eval_v2_20261128T212400Z.json, Gemini, before issues #1-#3 / PRs #4-#6)",
        "method": "compared with author-verified reference answers and the repository code at af384b8",
        "overall": summarise([r["id"] for r in rows]),
        "by_category": {cat: summarise(ids) for cat, ids in by_cat.items()},
        "insufficient_answers_rated_grounded": "an honest 'insufficient evidence' answer is grounded (Y) even when correct = 1",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["overall"], indent=2))
    for cat, s in summary["by_category"].items():
        print(cat, s)


if __name__ == "__main__":
    main()
