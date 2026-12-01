"""The AI-judge ratings cover exactly the sampled answers and use only the allowed scales."""

import csv
from pathlib import Path

from evaluation.ai_rating import RATINGS, SOURCE


def test_ai_ratings_match_the_sample_and_scales():
    sample = Path(__file__).resolve().parent.parent / SOURCE
    ids = {row["id"] for row in csv.DictReader(sample.open(encoding="utf-8-sig"))}
    assert ids == set(RATINGS)
    for correct, grounded, useful, reason in RATINGS.values():
        assert correct in (1, 2, 3) and useful in (1, 2, 3)
        assert grounded in ("Y", "P", "N")
        assert len(reason) > 20  # every score has a written reason


def test_human_sheet_is_left_for_the_author():
    sample = Path(__file__).resolve().parent.parent / SOURCE
    rows = list(csv.DictReader(sample.open(encoding="utf-8-sig")))
    assert all(not row["correct_1to3"].strip() for row in rows)  # the AI rating never fills the human columns
