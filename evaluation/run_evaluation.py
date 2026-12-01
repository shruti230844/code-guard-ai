import json
import time
from pathlib import Path

from rag.answer_generator import generate_answer
from rag.retriever import retrieve

QUESTIONS_FILE = Path("evaluation/questions.json")
RESULTS_FILE = Path("evaluation/results.json")


def run_evaluation():
    with open(QUESTIONS_FILE, "r", encoding="utf-8") as file:
        questions = json.load(file)

    results = []

    print("\n=== RAG EVALUATION ===")
    print(f"Questions: {len(questions)}\n")

    for index, item in enumerate(questions, start=1):

        question_id = item["id"]
        question = item["question"]

        print(
            f"[{index}/{len(questions)}] "
            f"{question_id}: {question}"
        )

        start_time = time.perf_counter()

        try:
            evidence = retrieve(
                question,
                top_k=5
            )

            answer = generate_answer(
                question,
                evidence
            )

            latency = time.perf_counter() - start_time

            result = {
                "id": question_id,
                "question": question,
                "expected_sources": item.get(
                    "expected_sources",
                    []
                ),
                "answer": answer,
                "latency_seconds": round(
                    latency,
                    3
                ),
                "retrieved_count": len(evidence),
                "evidence": evidence
            }

            results.append(result)

            print(
                f"  Retrieved: {len(evidence)}"
            )

            print(
                f"  Latency: {latency:.2f}s"
            )

        except Exception as error:

            print(
                f"  ERROR: {error}"
            )

            results.append(
                {
                    "id": question_id,
                    "question": question,
                    "expected_sources": item.get(
                        "expected_sources",
                        []
                    ),
                    "answer": "",
                    "latency_seconds": None,
                    "retrieved_count": 0,
                    "evidence": [],
                    "error": str(error)
                }
            )

    with open(
        RESULTS_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False
        )

    print("\n=== COMPLETE ===")
    print(
        f"Results saved to: {RESULTS_FILE}"
    )


if __name__ == "__main__":
    run_evaluation()
