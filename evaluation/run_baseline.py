import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

QUESTIONS_FILE = Path("evaluation/questions.json")
RESULTS_FILE = Path("evaluation/baseline_results.json")
METRICS_FILE = Path("evaluation/baseline_metrics.json")

MODEL = "llama3.2:1b"
OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434",
).rstrip("/")

OLLAMA_URL = f"{OLLAMA_BASE_URL}/api/generate"

TIMEOUT = 45


def generate_baseline_answer(question):
    """
    Baseline:
    Ask the local LLM the question directly without
    repository retrieval or repository evidence.
    """

    prompt = f"""
You are a general-purpose AI assistant.

Answer the following developer question.

Important:
- No repository context is provided.
- Do not claim that you inspected repository files.
- Do not invent repository-specific facts.
- If you do not know the answer, say that you are uncertain.

Question:
{question}

Answer in 2-3 concise sentences.
""".strip()

    payload = json.dumps(
        {
            "model": MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.1,
                "num_predict": 60,
                "num_ctx": 1536,
            },
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        OLLAMA_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
        },
        method="POST",
    )

    started = time.perf_counter()

    try:
        with urllib.request.urlopen(
            request,
            timeout=TIMEOUT,
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        answer = result.get(
            "response",
            "",
        ).strip()

        latency = time.perf_counter() - started

        return {
            "answer": answer,
            "latency_seconds": round(latency, 2),
            "success": bool(answer),
            "timed_out": False,
            "error": None,
        }

    except (
        TimeoutError,
        urllib.error.URLError,
        ConnectionError,
    ) as error:

        latency = time.perf_counter() - started

        return {
            "answer": "",
            "latency_seconds": round(latency, 2),
            "success": False,
            "timed_out": True,
            "error": str(error),
        }

    except Exception as error:

        latency = time.perf_counter() - started

        return {
            "answer": "",
            "latency_seconds": round(latency, 2),
            "success": False,
            "timed_out": False,
            "error": str(error),
        }


def keyword_coverage(answer, keywords):
    """
    Simple transparent automated metric.

    Measures the percentage of expected keywords that
    appear in the generated answer.
    """

    if not keywords:
        return 0.0

    answer_lower = answer.lower()

    matched = 0

    for keyword in keywords:
        if keyword.lower() in answer_lower:
            matched += 1

    return round(
        matched / len(keywords),
        3,
    )


def run_baseline():

    with open(
        QUESTIONS_FILE,
        "r",
        encoding="utf-8",
    ) as file:

        questions = json.load(file)

    print("\n=== NON-RAG BASELINE EVALUATION ===\n")
    print(f"Questions: {len(questions)}")
    print(f"Model: {MODEL}")
    print("Retrieval: Disabled")
    print()

    results = []

    for index, item in enumerate(
        questions,
        start=1,
    ):

        question_id = item["id"]
        question = item["question"]
        keywords = item.get(
            "expected_keywords",
            [],
        )

        print(
            f"[{index}/{len(questions)}] "
            f"{question_id}: {question}"
        )

        result = generate_baseline_answer(
            question
        )

        coverage = keyword_coverage(
            result["answer"],
            keywords,
        )

        record = {
            "id": question_id,
            "category": item.get(
                "category",
                "",
            ),
            "question": question,
            "expected_keywords": keywords,
            "answer": result["answer"],
            "latency_seconds": result[
                "latency_seconds"
            ],
            "success": result["success"],
            "timed_out": result["timed_out"],
            "keyword_coverage": coverage,
            "error": result["error"],
        }

        results.append(record)

        print(
            f"  Latency: "
            f"{result['latency_seconds']}s"
        )

        print(
            f"  Keyword coverage: "
            f"{coverage * 100:.1f}%"
        )

        if result["timed_out"]:
            print(
                "  Status: timeout"
            )
        elif result["success"]:
            print(
                "  Status: answered"
            )
        else:
            print(
                "  Status: failed"
            )

        print()

    successful = [
        item
        for item in results
        if item["success"]
    ]

    latencies = [
        item["latency_seconds"]
        for item in results
        if item["latency_seconds"] is not None
    ]

    coverages = [
        item["keyword_coverage"]
        for item in results
    ]

    timeout_count = sum(
        1
        for item in results
        if item["timed_out"]
    )

    metrics = {
        "evaluation_type": "non_rag_baseline",
        "model": MODEL,
        "total_questions": len(results),
        "successful_questions": len(successful),
        "success_rate_percent": round(
            len(successful)
            / len(results)
            * 100,
            2,
        ) if results else 0,
        "average_keyword_coverage_percent": round(
            sum(coverages)
            / len(coverages)
            * 100,
            2,
        ) if coverages else 0,
        "average_latency_seconds": round(
            sum(latencies)
            / len(latencies),
            2,
        ) if latencies else 0,
        "minimum_latency_seconds": round(
            min(latencies),
            2,
        ) if latencies else 0,
        "maximum_latency_seconds": round(
            max(latencies),
            2,
        ) if latencies else 0,
        "timeout_count": timeout_count,
        "timeout_rate_percent": round(
            timeout_count
            / len(results)
            * 100,
            2,
        ) if results else 0,
    }

    with open(
        RESULTS_FILE,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False,
        )

    with open(
        METRICS_FILE,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            metrics,
            file,
            indent=2,
            ensure_ascii=False,
        )

    print("=== BASELINE COMPLETE ===")
    print(
        f"Results saved to: {RESULTS_FILE}"
    )
    print(
        f"Metrics saved to: {METRICS_FILE}"
    )

    print("\n=== BASELINE METRICS ===")

    for key, value in metrics.items():
        print(
            f"{key}: {value}"
        )


if __name__ == "__main__":
    run_baseline()
