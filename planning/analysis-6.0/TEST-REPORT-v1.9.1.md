# TEST REPORT v1.9.1

Date: 2026-06-12
Role: Senior Tester
Scope: hotfix release. Post-release audit of the v1.9.0 commit uncovered a file-level corruption in the runner dispatcher that the v1.9.0 verification gate could not catch. This report documents the defect, its runtime impact, the repair, and the audit of every other file in the v1.9.0 commit.

## Executive Summary

The v1.9.0 commit shipped `backend/runner/dispatcher.py` **truncated mid-identifier**: the file ended at `fire_and_fo` — the first characters of `fire_and_forget_narrate(...)` — cutting off the final 33 lines of `_dispatch_case`. The truncation was caused by an interrupted file synchronization during the v1.9.0 session recovery (the session machine restarted mid-pass), not by an authored code change.

The defect is unusually dangerous because it is **syntactically invisible**: a bare name like `fire_and_fo` is a valid Python expression statement, so the truncated file compiles cleanly and passes every syntax gate. The break only appears at runtime, as a `NameError` on the first non-dataset test case dispatched.

## Fixed in This Pass

| ID | Severity | Area | Finding | Fix |
| --- | --- | --- | --- | --- |
| BUG-1916 | Critical (release-blocking) | Test execution / dispatcher | `_dispatch_case`'s direct-case path lost everything from the narration call onward: `run_one_case` was never invoked for non-dataset cases, `publish_case_finished` never fired, issue-tracker hooks never ran, and `completed_cases` never incremented. Every non-dataset case raised `NameError: name 'fire_and_fo' is not defined` at dispatch — executions would show cases starting but never executing or finishing. Dataset-driven cases were unaffected (their path completes earlier in the function). | Restored the 33 missing lines from the v1.8.0 baseline with the two intended v1.9.0 modifications re-applied (`db=db` wiring into `_stream_frames_while_running` and `_maybe_push_screenshot` for the cross-process live-frame relay, BUG-1901). Verified the resulting file diffs against v1.8.0 with *only* the intended v1.9.0 hunks. |

## Impact Assessment of v1.9.0 (BUG-1916)

- **Functional**: any deployment running the v1.9.0 commit could not execute plain (non-dataset) test cases — the core product flow. Runs would start, emit `case_started` events, then fail/hang per case.
- **Blast radius**: backend runner only; no data corruption (the failure occurs before any case-run writes from the lost block).
- **Detectability**: invisible to `py_compile`/AST checks and to import-time validation; only runtime execution or static name analysis (e.g. pyflakes' undefined-name check) catches it.
- **Exposure window**: single commit (`6bfeaa6`, Release v1.9.0). If v1.9.0 was never deployed, no production impact.

## Audit of the Remaining v1.9.0 Commit

All 13 other files in the v1.9.0 commit were tail-verified against known-good content: `routes/executions.py`, `server.py`, `test_runner.py`, `db/indexes.py`, `__init__.py`, `routes/system.py`, `ExecutionTimelineV2.jsx`, `LiveBrowserViewer.jsx`, `ExecutionDetail.jsx`, `package.json`, `README.md`, `CHANGELOG.md`, `TEST-REPORT-v1.9.0.md`. **No other truncation found.** `package.json` parses as valid JSON; all Python compiles; all JSX parses.

## Process Fix (recommendation)

Syntax compilation is an insufficient release gate for this failure class. Recommended additions to CI:

1. `pyflakes` (undefined-name detection) over the backend — would have flagged `fire_and_fo` immediately.
2. An end-of-file sanity check on changed files (last line must be blank, a complete statement, or a closing brace — never an unterminated token).
3. The existing backend pytest lane (cannot run in the review sandbox) remains the authoritative gate: `test_iter*` suites exercise `_dispatch_case` directly.

## Verification

- Repaired `dispatcher.py` compiles and diffs against the v1.8.0 baseline with only the intended v1.9.0 changes (live-frame relay wiring, watcher gating, queue cleanup) plus the restored tail.
- All local names used by the restored block are defined or imported in scope (`run_one_case` is imported function-locally inside `_dispatch_case`).
- Version pins agree on v1.9.1: `frontend/package.json`, `backend.__version__`, `/api/health` fallback, README badge, changelog index.

## Acceptance Criteria

- A non-dataset test case dispatches, executes, and publishes `case_finished` without `NameError`.
- `completed_cases` increments once per dispatched case.
- Issue-tracker hooks fire for failed cases.
- Dataset-driven cases behave identically to v1.9.0.
