import json
import time
from pathlib import Path
from statistics import mean

from rag.hybrid_retriever import retrieve_hybrid
from rag.retriever import retrieve

ROOT = Path("evaluation")
QUESTIONS_FILE = ROOT / "questions.json"
OUTPUT_FILE = ROOT / "retrieval_comparison.json"

def source_matches(expected, metadata):
    source_type = str(metadata.get("source_type", "")).lower()
    file_path = str(metadata.get("file_path", "")).lower()

    if expected == file_path:
        return True
    if expected == "git history" and source_type in {"commit", "github_commit"}:
        return True
    if expected.endswith(".md") and source_type == "github_file":
        return file_path == expected
    if expected.endswith(".txt") and source_type == "github_file":
        return file_path == expected
    if expected.endswith(".env.example") and source_type == "github_file":
        return file_path == expected
    return False

def evaluate_method(questions, method, top_k=5):
    rows = []

    for item in questions:
        started = time.perf_counter()
        try:
            results = method(item["question"], top_k=top_k)
            latency = time.perf_counter() - started

            expected = [s.lower() for s in item.get("expected_sources", [])]
            hit = any(
                source_matches(source, result.get("metadata", {}))
                for source in expected
                for result in results
            )

            evidence_text = " ".join(
                str(result.get("text", "")) for result in results
            ).lower()
            keywords = item.get("expected_keywords", [])
            keyword_coverage = (
                sum(1 for word in keywords if word.lower() in evidence_text)
                / len(keywords) * 100
                if keywords else 0
            )

            rows.append({
                "id": item["id"],
                "category": item.get("category", ""),
                "expected_source_hit": hit,
                "retrieved_count": len(results),
                "keyword_coverage_percent": round(keyword_coverage, 2),
                "latency_seconds": round(latency, 4),
                "sources": [
                    {
                        "file_path": r.get("metadata", {}).get("file_path", ""),
                        "source_type": r.get("metadata", {}).get("source_type", "")
                    }
                    for r in results
                ],
                "error": None
            })
        except Exception as exc:
            rows.append({
                "id": item["id"],
                "category": item.get("category", ""),
                "expected_source_hit": False,
                "retrieved_count": 0,
                "keyword_coverage_percent": 0,
                "latency_seconds": round(time.perf_counter() - started, 4),
                "sources": [],
                "error": str(exc)
            })

        print(f"{item['id']} {method.__name__}: "
              f"hit={rows[-1]['expected_source_hit']} "
              f"latency={rows[-1]['latency_seconds']}s")

    successful = [r for r in rows if r["error"] is None]
    total = len(rows)

    metrics = {
        "total_questions": total,
        "successful_questions": len(successful),
        "errors": total - len(successful),
        "expected_source_hit_rate_percent": round(
            sum(r["expected_source_hit"] for r in rows) / total * 100, 2
        ) if total else 0,
        "average_keyword_coverage_percent": round(
            mean(r["keyword_coverage_percent"] for r in successful), 2
        ) if successful else 0,
        "average_latency_seconds": round(
            mean(r["latency_seconds"] for r in successful), 4
        ) if successful else 0,
        "average_retrieved_evidence": round(
            mean(r["retrieved_count"] for r in successful), 2
        ) if successful else 0
    }

    return {"metrics": metrics, "questions": rows}

def main():
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))

    # Run both methods on the same questions; do not generate LLM answers.
    output = {
        "experiment": "Semantic-only vs hybrid retrieval",
        "top_k": 5,
        "question_count": len(questions),
        "semantic": evaluate_method(questions, retrieve),
        "hybrid": evaluate_method(questions, retrieve_hybrid)
    }

    OUTPUT_FILE.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("\n=== RETRIEVAL COMPARISON ===")
    print(json.dumps({
        "semantic": output["semantic"]["metrics"],
        "hybrid": output["hybrid"]["metrics"],
        "saved_to": str(OUTPUT_FILE)
    }, indent=2))

if __name__ == "__main__":
    main()
