"""Single-case execution worker.

A worker takes one already-substituted case + a live Browser + the
ambient auth state, opens a fresh BrowserContext (its own video dir,
its own trace.zip), runs every step, persists screenshots + step
results + logs, closes the context, and returns the terminal status.

The actual per-step execution (Playwright `_run_step`, capture
handling, semantic-locator resolution, redaction) lives in
`test_runner` and is unchanged in Phase A — `run_one_case` is a thin
adapter that wraps `test_runner._run_case` so the scheduler can stay
agnostic about the legacy implementation while we incrementally move
the rest of the runner here in a future phase.

Phase A only adds:
    1. Status-aware return value so the scheduler can compute the
       cascade-skip set without re-reading Mongo.
    2. Per-call exception isolation — a worker NEVER raises out to
       the scheduler; failures are persisted on the case_run.
    3. Optional per-case `serial: true` flag is honoured at the
       SCHEDULER level (this module just runs the case it's given).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger("greenlight.runner.worker")


async def run_one_case(
    db,
    execution_id: str,
    browser,
    base_url: str,
    case: Dict[str, Any],
    *,
    project: Optional[Dict[str, Any]] = None,
    storage_state: Optional[Dict[str, Any]] = None,
    bearer_headers: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
    attempt: int = 0,
    engine: Optional[str] = None,
    multi_engine: bool = False,
    device: Optional[str] = None,
) -> str:
    """Run one case under the given Browser. Returns the persisted
    case_run.status as a string ('passed' / 'failed' / 'aborted' / ...).

    Never raises. Any exception is captured into the case_run as a
    failed status so the scheduler can keep dispatching siblings.

    Phase E — `engine` / `multi_engine` segment the run_id + storage
    path for multi-engine runs so the same `case_id` can execute once
    per engine without clobbering.
    """
    # Late import — `test_runner` imports from this package transitively
    # via `__init__.py`, so we must avoid a top-level cycle.
    from test_runner import _run_case  # type: ignore
    from runner.engine_keys import make_run_id as _mk_run_id

    case_id = case["case_id"]
    run_id = _mk_run_id(execution_id, case_id, engine=engine, multi_engine=multi_engine)
    try:
        await _run_case(
            db,
            execution_id,
            browser,
            base_url,
            case,
            attempt=attempt,
            project=project,
            storage_state=storage_state,
            bearer_headers=bearer_headers,
            shared_context=shared_context,
            engine=engine,
            multi_engine=multi_engine,
            device=device,
        )
    except Exception as exc:
        # _run_case has its own try/except for in-step failures; this
        # outer guard catches catastrophic faults (e.g. browser closed
        # mid-launch). Persist as failed so the scheduler treats it
        # like any other failed case (cascade-skip + counters).
        #
        # Phase C polish (v1.41): if the execution was force-aborted
        # while we were mid-launch, the catastrophic fault we just
        # caught IS the cancellation cascade — not a real bug. Record
        # `aborted` instead of `failed` so the timeline / status colour
        # matches reality. Same heuristic as `force_abort_execution`'s
        # post-hoc sweep (status=failed + step_results=[]) but applied
        # AT WRITE TIME so we don't lose the race against the sweep.
        logger.exception("Worker crashed for case %s: %s", case_id, exc)
        from runner.artifacts import _now_iso
        from runner.dispatcher import ACTIVE_EXECUTIONS

        aborted_now = bool(
            (ACTIVE_EXECUTIONS.get(execution_id) or {}).get("aborted")
        )
        terminal_set = {"finished_at": _now_iso()}
        if aborted_now:
            terminal_set["status"] = "aborted"
            terminal_set["abort_reason"] = "Force-stopped by user"
        else:
            terminal_set["status"] = "failed"
            terminal_set["error"] = f"Worker crashed: {str(exc)[:300]}"
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": terminal_set},
            upsert=True,
        )

    # Re-read the persisted status so the scheduler doesn't have to.
    doc = await db.case_runs.find_one(
        {"id": run_id},
        projection={"_id": 0, "status": 1},
    )
    return (doc or {}).get("status") or "failed"
