"""Greenlight test runner package.

Public surface:
    - artifacts: STORAGE constant, _now_iso, _safe_token
    - worker:    run_one_case (async) — executes a single case end-to-end
    - scheduler: execute_test_plan (async) — wave-based parallel runner
                 ACTIVE_EXECUTIONS, force_abort_execution

This package was extracted from `test_runner.py` in v1.39 (Phase A —
Parallel execution). `test_runner.py` is kept as a thin compatibility
shim that re-exports from here so existing imports (server.py, tests)
keep working without touching their callsites.
"""
from runner.artifacts import STORAGE, _now_iso, _safe_token  # noqa: F401
