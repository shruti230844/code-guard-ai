"""Latency benchmark against a running v2 API (local Podman stack or the live server).

Runs every evaluation question N times in each configuration and reports P50/P95/P99
for end-to-end time, time-to-first-token and each server stage. Nothing is estimated:
every number comes from real requests and is saved to evaluation/results/latency_*.json.

Examples
  python -m evaluation.latency_benchmark --base-url http://127.0.0.1:8000 --runs 3
  python -m evaluation.latency_benchmark --base-url https://your-domain --user demo --password ... --label groq-8b
Run once per model/provider (change LLM_PROVIDER/OPENAI_MODEL in .env and restart), using
--label to name the configuration; the dashboard shows the latest file.
"""

from __future__ import annotations

import argparse
from collections import defaultdict

import httpx

from evaluation.common_v2 import load_questions, login, pace, stream_question, write_result
from rag.timing import summarize

STAGES = ["client_total_ms", "client_ttft_ms", "total_ms", "ttft_ms", "retrieve_code_ms",
          "retrieve_history_ms", "retrieve_pr_issue_ms", "rank_ms", "generate_ms"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--runs", type=int, default=3, help="repetitions per question for the uncached config")
    parser.add_argument("--user")
    parser.add_argument("--password")
    parser.add_argument("--label", default="", help="name for this model/provider configuration")
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions")
    parser.add_argument("--delay", type=float, default=0.0,
                        help="seconds to wait before each uncached request (not timed), for per-minute rate limits")
    args = parser.parse_args()

    questions = load_questions()
    if args.limit:
        questions = questions[: args.limit]
    samples: dict[str, list[dict]] = defaultdict(list)
    errors = 0
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        login(client, args.user, args.password)
        # warm-up request (excluded) so the first measured question is not a cold start
        try:
            stream_question(client, "warm up: what does this repository do?", use_cache=False)
        except Exception as error:
            print(f"warm-up failed: {error}")
        for run in range(args.runs):
            for q in questions:
                pace(args.delay)  # outside the timed request
                try:
                    samples["uncached"].append(stream_question(client, q["question"], use_cache=False))
                except Exception as error:
                    errors += 1
                    print(f"[{q['id']}] error: {error}")
            print(f"run {run + 1}/{args.runs} done")
        for q in questions:  # answers cached by the previous pass
            try:
                stream_question(client, q["question"], use_cache=True)
                samples["cached"].append(stream_question(client, q["question"], use_cache=True))
            except Exception:
                errors += 1

    label = args.label or (samples["uncached"][0].get("model", "model") if samples["uncached"] else "model")
    configs = {}
    for name, rows in samples.items():
        stats = {}
        for stage in STAGES:
            values = [float(r["timings"].get(stage)) if stage in r.get("timings", {}) else r.get(stage) for r in rows]
            stats[stage] = summarize([float(v) for v in values if v is not None])
        configs[f"{label} · {name}"] = stats
    path = write_result("latency", {
        "base_url": args.base_url, "label": label, "questions": len(questions), "runs": args.runs,
        "delay_seconds": args.delay, "errors": errors, "configs": configs,
        "v1_reference": {"rag_average_latency_seconds": 37.11, "no_rag_average_latency_seconds": 11.32,
                         "source": "evaluation/metrics.json, evaluation/baseline_metrics.json"},
    })
    for name, stats in configs.items():
        t, f = stats["client_total_ms"], stats["client_ttft_ms"]
        print(f"{name:40s} n={t['count']:4d}  total P50={t['p50']} P95={t['p95']}  first-token P50={f['p50']}")
    print(f"saved {path}")


if __name__ == "__main__":
    main()
