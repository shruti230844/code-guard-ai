"""Per-stage latency recording."""

from __future__ import annotations

import math
import time
from collections.abc import Iterator
from contextlib import contextmanager


class StageTimer:
    """Collects stage durations in milliseconds."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self.stages: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, (time.perf_counter() - started) * 1000)

    def add(self, name: str, milliseconds: float) -> None:
        self.stages[name] = round(self.stages.get(name, 0.0) + milliseconds, 2)

    def mark(self, name: str) -> None:
        """Record elapsed time since the timer started (e.g., time to first token)."""
        if name not in self.stages:
            self.stages[name] = round((time.perf_counter() - self._start) * 1000, 2)

    def finish(self) -> dict[str, float]:
        self.stages["total_ms"] = round((time.perf_counter() - self._start) * 1000, 2)
        return dict(self.stages)


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile; None when there are no samples."""
    if not values:
        return None
    ordered = sorted(values)
    rank = min(len(ordered), max(1, math.ceil(pct / 100 * len(ordered))))
    return round(ordered[rank - 1], 2)


def summarize(values: list[float]) -> dict[str, float | int | None]:
    return {
        "count": len(values),
        "p50": percentile(values, 50),
        "p95": percentile(values, 95),
        "p99": percentile(values, 99) if len(values) >= 100 else None,
        "mean": round(sum(values) / len(values), 2) if values else None,
    }
