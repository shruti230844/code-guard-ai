import json
from pathlib import Path
from statistics import mean, median

RESULTS_FILE = Path("evaluation/results.json")
OUTPUT_FILE = Path("evaluation/metrics.json")


def calculate_metrics():

    with open(
        RESULTS_FILE,
        "r",
        encoding="utf-8"
    ) as file:
        results = json.load(file)

    total = len(results)

    successful = sum(
        1
        for item in results
        if item.get("answer")
    )

    errors = sum(
        1
        for item in results
        if item.get("error")
    )

    latencies = [
        item["latency_seconds"]
        for item in results
        if item.get("latency_seconds") is not None
    ]

    retrieved_counts = [
        item.get("retrieved_count", 0)
        for item in results
    ]

    # ---------------------------------------------------------
    # Expected-source retrieval accuracy
    # ---------------------------------------------------------

    source_hits = 0

    for item in results:

        expected_sources = [
            source.lower()
            for source in item.get(
                "expected_sources",
                []
            )
        ]

        evidence = item.get(
            "evidence",
            []
        )

        matched = False

        for evidence_item in evidence:

            metadata = evidence_item.get(
                "metadata",
                {}
            )

            source_type = metadata.get(
                "source_type",
                ""
            ).lower()

            file_path = metadata.get(
                "file_path",
                ""
            ).lower()

            for expected in expected_sources:

                if expected == file_path:
                    matched = True

                elif (
                    expected == "git history"
                    and source_type in {
                        "commit",
                        "github_commit"
                    }
                ):
                    matched = True

                elif (
                    expected.endswith(".md")
                    and source_type == "github_file"
                    and file_path == expected
                ):
                    matched = True

                elif (
                    expected.endswith(".txt")
                    and source_type == "github_file"
                    and file_path == expected
                ):

                    matched = True

                elif (
                    expected.endswith(".env.example")
                    and source_type == "github_file"
                    and file_path == expected
                ):

                    matched = True

        if matched:
            source_hits += 1

    # ---------------------------------------------------------
    # Fallback detection
    # ---------------------------------------------------------
    #
    # The evaluation runner does not store the internal
    # fallback log message, so detect answers that follow
    # the characteristic fallback structure.
    # ---------------------------------------------------------

    fallback_count = 0

    fallback_phrases = [
        "the most relevant evidence is",
        "the retrieved evidence does not",
        "the recorded change was"
    ]

    for item in results:

        answer = item.get(
            "answer",
            ""
        ).lower()

        if any(
            phrase in answer
            for phrase in fallback_phrases
        ):
            fallback_count += 1

    # ---------------------------------------------------------
    # Metrics
    # ---------------------------------------------------------

    metrics = {

        "total_questions": total,

        "successful_questions": successful,

        "errors": errors,

        "success_rate_percent": round(
            successful / total * 100,
            2
        ) if total else 0,

        "expected_source_hit_rate_percent": round(
            source_hits / total * 100,
            2
        ) if total else 0,

        "average_retrieved_evidence": round(
            mean(retrieved_counts),
            2
        ) if retrieved_counts else 0,

        "average_latency_seconds": round(
            mean(latencies),
            2
        ) if latencies else 0,

        "median_latency_seconds": round(
            median(latencies),
            2
        ) if latencies else 0,

        "minimum_latency_seconds": round(
            min(latencies),
            2
        ) if latencies else 0,

        "maximum_latency_seconds": round(
            max(latencies),
            2
        ) if latencies else 0,

        "fallback_answer_count": fallback_count,

        "fallback_answer_rate_percent": round(
            fallback_count / total * 100,
            2
        ) if total else 0
    }

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            metrics,
            file,
            indent=2
        )

    print("\n=== EVALUATION METRICS ===\n")

    for key, value in metrics.items():

        print(
            f"{key}: {value}"
        )

    print(
        f"\nSaved to: {OUTPUT_FILE}"
    )


if __name__ == "__main__":
    calculate_metrics()
