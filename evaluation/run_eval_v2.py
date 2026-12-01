"""Answer-quality evaluation for v2 (same questions as v1, plus questions_v2.json if present).

Measures per question: expected-source hit (v1 metric), citation validity, number of evidence
items, intent, and latency. Writes evaluation/results/eval_v2_*.json.

  python -m evaluation.run_eval_v2 --base-url http://127.0.0.1:8000
  # hosted model on a free tier: pace, retry 429s, and stop cleanly on a daily quota
  python -m evaluation.run_eval_v2 --question-set v2 --delay 6 --retries 2 --abort-on-rate-limit
"""

from __future__ import annotations

import argparse
import sys

import httpx

from evaluation.common_v2 import (
    RateLimitExhausted,
    call_with_rate_limit_retry,
    load_questions,
    login,
    pace,
    source_hit,
    stream_question,
    write_result,
)
from rag.timing import summarize


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--delay", type=float, default=0.0,
                        help="seconds to wait between questions (not timed), for per-minute rate limits")
    parser.add_argument("--question-set", choices=["all", "v1", "v2"], default="all",
                        help="all = questions.json + questions_v2.json (default); v1 or v2 = only that file")
    parser.add_argument("--retries", type=int, default=0,
                        help="retries per question after a rate-limit error (HTTP 429); waits are not timed")
    parser.add_argument("--retry-wait", type=float, default=60.0, help="seconds × attempt to wait before a retry")
    parser.add_argument("--abort-on-rate-limit", action="store_true",
                        help="stop the whole run (saved with complete=false, exit code 2) if a question is still "
                             "rate-limited after the retries, e.g. a daily quota, instead of recording an error")
    args = parser.parse_args()

    rows = []
    aborted = None
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        login(client, args.user, args.password)
        for index, q in enumerate(load_questions(args.question_set)):
            if index:
                pace(args.delay)
            try:
                done, retries_used = call_with_rate_limit_retry(
                    lambda: stream_question(client, q["question"], use_cache=False), args.retries, args.retry_wait
                )
            except RateLimitExhausted as error:
                if args.abort_on_rate_limit:
                    aborted = f"{q['id']}: still rate-limited after {args.retries} retries ({error})"
                    break
                rows.append({"id": q["id"], "error": str(error)})
                continue
            except Exception as error:
                rows.append({"id": q["id"], "error": str(error)})
                continue
            done["retries"] = retries_used
            answer = done.get("answer", "")
            keywords = q.get("expected_keywords", [])
            rows.append({
                "id": q["id"],
                "category": q.get("category"),
                "question": q["question"],
                "intent": done.get("intent"),
                "expected_source_hit": source_hit(q.get("expected_sources", []), done.get("evidence", [])),
                "citations_valid": (done.get("citations") or {}).get("valid"),
                "evidence_count": len(done.get("evidence", [])),
                "keyword_coverage_percent": round(100 * sum(k.lower() in answer.lower() for k in keywords) / len(keywords), 2) if keywords else None,
                "insufficient": "insufficient" in answer.lower(),
                "total_ms": done.get("client_total_ms"),
                "ttft_ms": done.get("client_ttft_ms"),
                "model": done.get("model"),
                "prompt_version": done.get("prompt_version"),
                "retries": done.get("retries", 0),
                "answer": answer,
                "sources": [{k: e.get(k) for k in ("id", "source_type", "file_path", "commit_sha", "number")} for e in done.get("evidence", [])],
            })
    ok = [r for r in rows if "error" not in r]
    pct = lambda xs: round(100 * sum(1 for x in xs if x) / len(xs), 2) if xs else None  # noqa: E731
    metrics = {
        "total_questions": len(rows),
        "successful_questions": len(ok),
        "success_rate_percent": pct([1] * len(ok) + [0] * (len(rows) - len(ok))),
        "expected_source_hit_rate_percent": pct([r["expected_source_hit"] for r in ok]),
        "citation_validity_rate_percent": pct([r["citations_valid"] for r in ok if r["citations_valid"] is not None]),
        "insufficient_evidence_rate_percent": pct([r["insufficient"] for r in ok]),
        "average_keyword_coverage_percent": round(sum(r["keyword_coverage_percent"] for r in ok if r["keyword_coverage_percent"] is not None) / max(1, sum(1 for r in ok if r["keyword_coverage_percent"] is not None)), 2) if ok else None,
        "latency_total_ms": summarize([r["total_ms"] for r in ok if r["total_ms"] is not None]),
        "latency_ttft_ms": summarize([r["ttft_ms"] for r in ok if r["ttft_ms"] is not None]),
        "model": ok[0]["model"] if ok else None,
    }
    path = write_result("eval_v2", {
        "base_url": args.base_url, "question_set": args.question_set, "delay_seconds": args.delay,
        "retries": args.retries, "retry_wait_seconds": args.retry_wait,
        "complete": aborted is None, "aborted_reason": aborted,
        "metrics": metrics, "questions": rows,
    })
    for key, value in metrics.items():
        print(f"{key}: {value}")
    print(f"saved {path}")
    if aborted:
        print(f"ABORTED (complete=false, do not use these metrics): {aborted}")
        sys.exit(2)


if __name__ == "__main__":
    main()
