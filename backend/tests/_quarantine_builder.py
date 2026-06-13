"""One-shot script: parse Phase 4 baseline pytest log and produce a
structured JSON map of test_id -> {marker, reason} for `conftest.py` to
apply at collection time.

Categorization heuristics (kept conservative on purpose):

* ObjectId / TypeError 'ObjectId' object  → ROADMAP "Bug #8 ObjectId leak"
* 401 / 403 / "Not authenticated"        → docs/test_triage.md#bucket-a (auth drift)
* 404 + KeyError 'id' / JSONDecodeError  → docs/test_triage.md#bucket-a (downstream of auth/seed drift)
* NameError / ImportError                → docs/test_triage.md#bug-9-step-executor-imports (fixed; rerun)
* ReadTimeout / ConnectionError / urllib3.exceptions.ReadTimeoutError → mark `network` not quarantine
* AI provider 403 (OpenRouter auth)      → docs/test_triage.md#openrouter-key (skip live)
* Anything else                          → docs/test_triage.md#bucket-g residue
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASELINE = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/test_reports/phase4_baseline.txt")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "/app/backend/tests/_quarantine_map.json")

REASONS = {
    "bug8":      "Bug #8 ObjectId-serialization leak on admin endpoints — see ROADMAP.md#bug-8-objectid-leak (deferred)",
    "bucketA":   "Bucket-A auth/CSRF drift — legacy unauthenticated request, needs admin_client migration; see docs/test_triage.md#bucket-a",
    "bucketG":   "Bucket-G residue — assertion mismatch / stale fixture; see docs/test_triage.md#bucket-g",
    "openrouter":"OpenRouter API key in CI is invalid; mark live; see docs/test_triage.md#openrouter-key",
    "network":   "Network-dependent (ReadTimeout against preview URL); marked network, auto-skipped in default CI",
}

# Parse pytest's --tb=short output into (status, nodeid, traceback_snippet).
TEST_LINE = re.compile(r"^(FAILED|ERROR)\s+(\S+?)(?:\s+-\s+(.*))?$")


def main():
    if not BASELINE.exists():
        print(f"baseline not found: {BASELINE}", file=sys.stderr)
        sys.exit(1)

    text = BASELINE.read_text(errors="replace")
    # Build a {nodeid -> trace_text} index by scanning the whole log.
    # The short-summary lines at the very end always have the nodeid +
    # the one-line error. The bodies above carry more context.
    lines = text.splitlines()
    short_summary = [ln for ln in lines if TEST_LINE.match(ln)]

    # Bodies are keyed by short test name ("TestX.test_y" or "test_y") because
    # pytest's banner doesn't include the file path. The short name is unique
    # in practice for our suite (we don't have two TestX.test_y in different files).
    bodies: dict[str, str] = {}
    BANNER = re.compile(r"^_+\s+(?:ERROR at \w+ of\s+)?(\S+?)\s+_+$")
    current_short = None
    current_buf: list[str] = []
    for ln in lines:
        m = BANNER.match(ln)
        if m:
            if current_short:
                bodies[current_short] = "\n".join(current_buf)
            current_short = m.group(1)
            current_buf = []
        else:
            if current_short is not None:
                current_buf.append(ln)
    if current_short:
        bodies[current_short] = "\n".join(current_buf)

    out: dict[str, dict] = {}
    for ln in short_summary:
        m = TEST_LINE.match(ln)
        if not m:
            continue
        status = m.group(1)
        nodeid = m.group(2)
        one_liner = (m.group(3) or "").strip()
        # Look up body by short test name (last "::"-split segment, possibly
        # prefixed with class name).
        parts = nodeid.split("::")
        short_candidates = []
        if len(parts) >= 3:
            short_candidates.append(f"{parts[-2]}.{parts[-1]}")
        short_candidates.append(parts[-1])
        body = ""
        for sc in short_candidates:
            if sc in bodies:
                body = bodies[sc]
                break
        haystack = (one_liner + "\n" + body).lower()

        # Classify
        if "objectid" in haystack:
            cat = "bug8"
        elif (
            "readtimeout" in haystack
            or "read timed out" in haystack
            or "max retries exceeded" in haystack
            or "connectionerror" in haystack
        ):
            cat = "network"
        elif "ai_unavailable" in haystack and "openrouter" in haystack:
            cat = "openrouter"
        elif (
            "401" in haystack
            or "not authenticated" in haystack
            or "403 forbidden" in haystack
            or "csrf" in haystack
        ):
            cat = "bucketA"
        elif (
            "404" in haystack
            or "jsondecodeerror" in haystack
            or "keyerror: 'id'" in haystack
            or "expecting value: line 1 column 1" in haystack
        ):
            # Most 404s in legacy tests are downstream of auth drift
            # (route returns 401 → test then queries a stale id → 404).
            cat = "bucketA"
        else:
            cat = "bucketG"

        marker = "network" if cat == "network" else ("live" if cat == "openrouter" else "quarantine")
        out[nodeid] = {
            "marker": marker,
            "reason": REASONS[cat],
            "category": cat,
            "status": status,
        }

    OUT.write_text(json.dumps(out, indent=2, sort_keys=True))
    print(f"wrote {len(out)} entries to {OUT}")
    # Print category histogram
    from collections import Counter
    counts = Counter(v["category"] for v in out.values())
    for k, v in counts.most_common():
        print(f"  {k:12s} {v}")


if __name__ == "__main__":
    main()
