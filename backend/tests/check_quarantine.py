#!/usr/bin/env python3
"""Quarantine burn-down guard (audit B6 / test-priority c-5).

The quarantine map (`_quarantine_map.json`) is a ledger of parked test
failures. The ledger is allowed to SHRINK (tests graduating back into the
suite) but must never silently GROW — every new entry is a real regression
being swept under the rug.

CI calls this script on every run:

  * exit 1 if the map has more entries than the committed baseline
    (`_quarantine_baseline.txt`)
  * exit 0 otherwise — and if the count went DOWN, prints a reminder to
    ratchet the baseline so the win is locked in
  * always prints a per-bucket breakdown; when $GITHUB_STEP_SUMMARY is
    set (GitHub Actions), the same table lands in the job summary

Run locally:  python tests/check_quarantine.py   (from backend/)
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAP_PATH = HERE / "_quarantine_map.json"
BASELINE_PATH = HERE / "_quarantine_baseline.txt"


def main() -> int:
    entries = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    count = len(entries)
    baseline = int(BASELINE_PATH.read_text(encoding="utf-8").strip())
    buckets = Counter(v.get("category", "?") for v in entries.values())

    lines = [
        "## Quarantined backend tests",
        "",
        f"- **Current:** {count}",
        f"- **Baseline:** {baseline}",
        "",
        "| Bucket | Count |",
        "|--------|-------|",
    ]
    lines += [f"| {b} | {n} |" for b, n in sorted(buckets.items())]
    report = "\n".join(lines)
    print(report)

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")

    if count > baseline:
        print(
            f"\nFAIL: quarantine map grew ({baseline} -> {count}). "
            "Fix the test instead of quarantining it — or, if quarantining "
            "is truly unavoidable, justify it in the PR and bump "
            "tests/_quarantine_baseline.txt in the same commit.",
            file=sys.stderr,
        )
        return 1
    if count < baseline:
        print(
            f"\nNice — quarantine shrank ({baseline} -> {count}). "
            "Lower tests/_quarantine_baseline.txt to lock in the win."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
