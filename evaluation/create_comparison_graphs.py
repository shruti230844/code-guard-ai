import json
from pathlib import Path

import matplotlib.pyplot as plt

BASELINE_FILE = Path("evaluation/baseline_metrics.json")
RAG_METRICS_FILE = Path("evaluation/metrics.json")
RAG_RESULTS_FILE = Path("evaluation/results.json")
QUESTIONS_FILE = Path("evaluation/questions.json")

OUTPUT_DIR = Path("evaluation/graphs")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


baseline = load_json(BASELINE_FILE)
rag_metrics = load_json(RAG_METRICS_FILE)
rag_results = load_json(RAG_RESULTS_FILE)
questions = load_json(QUESTIONS_FILE)


# Calculate the same lexical keyword-coverage metric for RAG.
question_keywords = {
    item["id"]: item.get("expected_keywords", [])
    for item in questions
}

rag_scores = []

for result in rag_results:
    keywords = question_keywords.get(result["id"], [])
    answer = (result.get("answer") or "").lower()

    if not keywords:
        continue

    matched = sum(
        1
        for keyword in keywords
        if keyword.lower() in answer
    )

    rag_scores.append(
        matched / len(keywords)
    )

rag_keyword_coverage = (
    sum(rag_scores) / len(rag_scores) * 100
    if rag_scores
    else 0
)


# ---------------------------------------------------------
# Graph 1: Success Rate
# ---------------------------------------------------------

systems = ["Baseline", "RAG"]
success_rates = [
    baseline["success_rate_percent"],
    rag_metrics["success_rate_percent"],
]

plt.figure(figsize=(7, 5))
bars = plt.bar(systems, success_rates)

plt.title("Baseline vs RAG: Success Rate")
plt.xlabel("Approach")
plt.ylabel("Success Rate (%)")
plt.ylim(0, 110)
plt.grid(axis="y", alpha=0.25)

for bar, value in zip(bars, success_rates):
    plt.text(
        bar.get_x() + bar.get_width() / 2,
        value + 2,
        f"{value:.1f}%",
        ha="center",
        va="bottom",
    )

plt.tight_layout()
plt.savefig(
    OUTPUT_DIR / "success_rate_comparison.png",
    dpi=200,
)
plt.close()


# ---------------------------------------------------------
# Graph 2: Average Latency
# ---------------------------------------------------------

latencies = [
    baseline["average_latency_seconds"],
    rag_metrics["average_latency_seconds"],
]

plt.figure(figsize=(7, 5))
bars = plt.bar(systems, latencies)

plt.title("Baseline vs RAG: Average Response Latency")
plt.xlabel("Approach")
plt.ylabel("Average Latency (seconds)")
plt.grid(axis="y", alpha=0.25)

for bar, value in zip(bars, latencies):
    plt.text(
        bar.get_x() + bar.get_width() / 2,
        value + 1,
        f"{value:.2f}s",
        ha="center",
        va="bottom",
    )

plt.tight_layout()
plt.savefig(
    OUTPUT_DIR / "latency_comparison.png",
    dpi=200,
)
plt.close()


# ---------------------------------------------------------
# Graph 3: Keyword Coverage
# ---------------------------------------------------------

keyword_coverage = [
    baseline["average_keyword_coverage_percent"],
    rag_keyword_coverage,
]

plt.figure(figsize=(7, 5))
bars = plt.bar(systems, keyword_coverage)

plt.title("Baseline vs RAG: Keyword Coverage")
plt.xlabel("Approach")
plt.ylabel("Keyword Coverage (%)")
plt.ylim(0, 30)
plt.grid(axis="y", alpha=0.25)

for bar, value in zip(bars, keyword_coverage):
    plt.text(
        bar.get_x() + bar.get_width() / 2,
        value + 0.7,
        f"{value:.2f}%",
        ha="center",
        va="bottom",
    )

plt.tight_layout()
plt.savefig(
    OUTPUT_DIR / "keyword_coverage_comparison.png",
    dpi=200,
)
plt.close()


# ---------------------------------------------------------
# Save the exact values used for the presentation
# ---------------------------------------------------------

comparison = {
    "success_rate_percent": {
        "baseline": baseline["success_rate_percent"],
        "rag": rag_metrics["success_rate_percent"],
    },
    "average_latency_seconds": {
        "baseline": baseline["average_latency_seconds"],
        "rag": rag_metrics["average_latency_seconds"],
    },
    "keyword_coverage_percent": {
        "baseline": baseline["average_keyword_coverage_percent"],
        "rag": round(rag_keyword_coverage, 2),
    },
    "rag_expected_source_hit_rate_percent": rag_metrics[
        "expected_source_hit_rate_percent"
    ],
    "rag_average_retrieved_evidence": rag_metrics[
        "average_retrieved_evidence"
    ],
}

with open(
    OUTPUT_DIR / "comparison_values.json",
    "w",
    encoding="utf-8",
) as f:
    json.dump(
        comparison,
        f,
        indent=2,
    )


print("=== COMPARISON GRAPHS CREATED ===")
print(
    f"Success rate: "
    f"Baseline {baseline['success_rate_percent']}% | "
    f"RAG {rag_metrics['success_rate_percent']}%"
)
print(
    f"Average latency: "
    f"Baseline {baseline['average_latency_seconds']}s | "
    f"RAG {rag_metrics['average_latency_seconds']}s"
)
print(
    f"Keyword coverage: "
    f"Baseline {baseline['average_keyword_coverage_percent']}% | "
    f"RAG {rag_keyword_coverage:.2f}%"
)
print(
    f"RAG expected-source hit rate: "
    f"{rag_metrics['expected_source_hit_rate_percent']}%"
)
print(
    f"RAG evidence/question: "
    f"{rag_metrics['average_retrieved_evidence']}"
)

print(f"\nSaved to: {OUTPUT_DIR}")
