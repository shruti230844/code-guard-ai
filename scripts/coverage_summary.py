"""Markdown summary for the Qodo Cover workflow: coverage before/after and test pass/fail.

Usage: python scripts/coverage_summary.py coverage-before.xml coverage-after.xml junit.xml
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def line_rate(path: str) -> float | None:
    if not Path(path).exists():
        return None
    return float(ET.parse(path).getroot().get("line-rate", 0)) * 100


def junit(path: str) -> dict[str, int]:
    if not Path(path).exists():
        return {}
    root = ET.parse(path).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        return {}
    return {k: int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")}


def main(before: str, after: str, results: str) -> str:
    b, a, r = line_rate(before), line_rate(after), junit(results)
    fmt = lambda v: "n/a" if v is None else f"{v:.1f}%"  # noqa: E731
    passed = r.get("tests", 0) - r.get("failures", 0) - r.get("errors", 0) - r.get("skipped", 0)
    return "\n".join(
        [
            "## Qodo Cover results",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Line coverage before | {fmt(b)} |",
            f"| Line coverage after | {fmt(a)} |",
            f"| Tests run | {r.get('tests', 'n/a')} |",
            f"| Passed | {passed if r else 'n/a'} |",
            f"| Failed + errors | {r.get('failures', 0) + r.get('errors', 0) if r else 'n/a'} |",
            "",
            "Generated tests are proposed in a draft PR and must be reviewed by a human before merging.",
        ]
    )


if __name__ == "__main__":
    print(main(*sys.argv[1:4]))
