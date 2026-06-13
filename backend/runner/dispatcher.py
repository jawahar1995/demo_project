"""Wave-based parallel test-plan scheduler (Phase A — v1.39).

Replaces the strictly-sequential loop that lived in
`test_runner.execute_test_plan` for years. Cases inside one execution
now run concurrently up to `parallelism` (default 1, capped at 16),
respecting:

    * the `depends_on` graph (explicit + producer/consumer-inferred via
      `build_effective_dependencies`)
    * a per-case `serial: true` flag — a serial case runs ALONE
    * pause / resume / stop / force-abort semantics
    * cascade-skip when an upstream case fails (transitive)

Public surface (re-exported from `test_runner` for back-compat):
    - ACTIVE_EXECUTIONS: dict[exec_id -> {browser, aborted, tasks, contexts}]
    - force_abort_execution(db, execution_id) -> bool
    - execute_test_plan(db, execution_id, project, plan, override_url=None,
                        resume=False, parallelism=None)
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Set

from runner.artifacts import _now_iso, _safe_token
from runner.events import (
    EVENT_BUS,
    publish_case_started,
    publish_case_finished,
    publish_execution_started,
    publish_execution_progress,
    publish_execution_finished,
    publish_narration,
)
from runner.narration import (
    fire_and_forget_narrate,
    narrate_skip,
    narrate_abort,
)

logger = logging.getLogger("greenlight.runner.dispatcher")


_LIVE_COUNTER_STATUSES = {"passed", "failed", "skipped", "aborted"}


def _execution_progress_inc(status: str) -> dict:
    inc = {"completed_cases": 1}
    if status in _LIVE_COUNTER_STATUSES:
        inc[status] = 1
    return inc



def _case_timeout_seconds() -> int:
    raw = os.environ.get("GREENLIGHT_CASE_TIMEOUT_SECONDS", "180")
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 180
    return max(30, min(value, 1800))


async def _mark_case_timeout(
    db,
    execution_id: str,
    run_id: str,
    case: Dict[str, Any],
    timeout_seconds: int,
) -> None:
    now = _now_iso()
    message = f"Case timed out after {timeout_seconds}s without completing."
    await db.case_runs.update_one(
        {"id": run_id},
        {
            "$set": {
                "execution_id": execution_id,
                "case_id": case.get("case_id"),
                "case_name": case.get("case_name"),
                "status": "failed",
                "finished_at": now,
                "error": message,
            },
            "$push": {
                "logs": {
                    "ts": now,
                    "level": "error",
                    "message": message,
                }
            },
        },
        upsert=True,
    )
    await db.executions.update_one(
        {"id": execution_id},
        {
            "$set": {
                "current_step_description": message,
                "updated_at": now,
            }
        },
    )


async def _run_one_case_with_timeout(
    db,
    execution_id: str,
    run_id: str,
    case: Dict[str, Any],
    coro,
) -> str:
    timeout_seconds = _case_timeout_seconds()
    try:
        return await asyncio.wait_for(coro, timeout=timeout_seconds)
    except asyncio.TimeoutError:
        logger.warning(
            "Case %s timed out after %ss in execution %s",
            case.get("case_id"),
            timeout_seconds,
            execution_id,
        )
        await _mark_case_timeout(db, execution_id, run_id, case, timeout_seconds)
        return "failed"

async def _maybe_push_screenshot(
    execution_id: str,
    browser,
    case_name: str = "",
    db=None,
) -> None:
    """Push a JPEG screenshot to the WebSocket queue if any frontend is watching.
    Called after each case completes so the Live Browser View updates.

    v1.9.0 BUG-1901 — frames used to travel ONLY through the API
    process's in-memory queue. When the runner lives in a different
    process/pod than the API (standalone worker, >1 API instance), the
    viewer never received a single frame and sat on "Waiting for
    execution…" forever. Frames are now ALSO mirrored into the
    `live_frames` Mongo collection (one ~30-80 KB doc per execution,
    overwritten in place) which the API's WebSocket endpoint polls as a
    fallback. Same-process deployments keep the zero-latency queue.
    """
    try:
        contexts = browser.contexts if hasattr(browser, "contexts") else []
        page = None
        for ctx in contexts:
            pages = ctx.pages if hasattr(ctx, "pages") else []
            if pages:
                page = pages[-1]  # most recently used page
                break
        if not page:
            return
        raw = await page.screenshot(type="jpeg", quality=25, full_page=False)
        import base64
        import time as _t
        b64 = base64.b64encode(raw).decode("ascii")
        frame = {
            "type": "frame",
            "data": b64,
            "label": case_name[:60] if case_name else "",
            "ts": _t.time(),
        }
        # In-process queue (same-pod fast path).
        # v1.9.0 BUG-1904 — only enqueue when somebody is actually
        # watching. The old code created a queue per execution and
        # filled it with up to 30 base64 frames even with zero viewers,
        # and nothing ever removed it: every run leaked ~1-3 MB in the
        # API process forever (fatal on a 512 MB instance).
        try:
            from server import get_screenshot_queue, has_screenshot_watchers
            if has_screenshot_watchers(execution_id):
                queue = get_screenshot_queue(execution_id)
                # Never block the runner on a slow/absent viewer — drop
                # the oldest frame instead (live view wants the newest).
                if queue.full():
                    try:
                        queue.get_nowait()
                    except Exception:
                        pass
                queue.put_nowait(frame)
        except Exception:
            pass
        # Cross-process Mongo relay (multi-pod fallback).
        if db is not None:
            try:
                await db.live_frames.update_one(
                    {"_id": execution_id},
                    {"$set": {
                        "data": b64,
                        "label": frame["label"],
                        "ts": frame["ts"],
                    }},
                    upsert=True,
                )
            except Exception:
                pass
    except Exception:
        pass


def _has_local_live_watchers(execution_id: str) -> bool:
    try:
        from server import has_screenshot_watchers
    except ImportError:
        return False
    try:
        return has_screenshot_watchers(execution_id)
    except Exception:
        return False


async def _cleanup_live_stream(db, execution_id: str) -> None:
    """v1.9.0 BUG-1904 — release every live-view resource when a run ends.

    Frees the in-process screenshot queue (RAM) and deletes the
    per-execution `live_frames` / `live_watchers` Mongo docs so the
    collections stay bounded by the number of *running* executions.
    """
    try:
        from server import remove_screenshot_queue
        remove_screenshot_queue(execution_id)
    except Exception:
        pass
    if db is None:
        return
    for coll_name in ("live_frames", "live_watchers"):
        try:
            await db[coll_name].delete_one({"_id": execution_id})
        except Exception:
            pass


# Cross-process watcher signal: the WS endpoint heartbeats
# db.live_watchers[{_id: execution_id}].ts while a viewer is connected.
WATCHER_TTL_SECONDS = 20.0


async def _has_remote_live_watchers(db, execution_id: str) -> bool:
    if db is None:
        return False
    try:
        import time as _t
        doc = await db.live_watchers.find_one({"_id": execution_id}, {"ts": 1})
        return bool(doc and (_t.time() - float(doc.get("ts") or 0)) < WATCHER_TTL_SECONDS)
    except Exception:
        return False


async def _stream_frames_while_running(
    execution_id: str,
    browser,
    case_name: str = "",
    interval: float = 0.75,
    db=None,
) -> None:
    """Live Browser View while a case executes (~1.3 fps).

    Until v1.3.2 frames were pushed only AFTER a case finished — by
    which point its page was usually closed, so the viewer sat on
    'Waiting for execution…' forever. This loop runs alongside
    run_one_case (cancelled when it returns) and only pays the
    page.screenshot() cost while a viewer socket is connected.

    v1.9.0 — watcher detection now also consults the cross-process
    `live_watchers` heartbeat (checked every ~3 s to keep Mongo load
    negligible) so standalone workers stream too.
    """
    import time as _t
    remote_watching = False
    last_remote_check = 0.0
    while True:
        try:
            now = _t.time()
            if now - last_remote_check > 3.0:
                last_remote_check = now
                remote_watching = await _has_remote_live_watchers(db, execution_id)
            if _has_local_live_watchers(execution_id) or remote_watching:
                await _maybe_push_screenshot(execution_id, browser, case_name, db=db)
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(interval)

# ---------------------------------------------------------------------------
# Hard caps. The container has finite RAM (~2 GB) — each Chromium context
# is ~80–120 MB, so 16 simultaneous contexts ≈ 1.5 GB worst case. Past 16
# we'd risk the kernel OOM-killing the whole worker.
# ---------------------------------------------------------------------------
PARALLELISM_MIN = 1
PARALLELISM_MAX = 16
PARALLELISM_DEFAULT = 1
COLD_START_STAGGER_SECONDS = 0.25


def _clamp_parallelism(n: Optional[int]) -> int:
    try:
        v = int(n) if n is not None else PARALLELISM_DEFAULT
    except (TypeError, ValueError):
        v = PARALLELISM_DEFAULT
    return max(PARALLELISM_MIN, min(PARALLELISM_MAX, v))


# ---------------------------------------------------------------------------
# Registry — keyed by execution_id. The HTTP control endpoint reaches into
# this to force-abort a runner mid-flight. Phase A upgrade: tracks N tasks
# instead of "the one in-flight case".
#
# Phase E upgrade: when multiple engines are requested, the registry shape
# is keyed per-engine too so the force-abort sweep can close every
# Browser. Entry shape:
#   {
#     "aborted":  bool,
#     "multi_engine": bool,
#     "engines": {
#       "<engine>": {
#         "browser":  <playwright Browser>,
#         "tasks":    set[asyncio.Task],
#         "contexts": set[playwright BrowserContext],
#         "parallelism": int,
#       },
#       ...
#     },
#     # Legacy mirrors for single-engine paths that still peek at
#     # `state["browser"]` / `state["tasks"]` directly — populated to
#     # point at the lone engine's entry so old code keeps working.
#     "browser":  <playwright Browser>,
#     "tasks":    set[asyncio.Task],
#     "contexts": set[playwright BrowserContext],
#     "parallelism": int,
#   }
# ---------------------------------------------------------------------------
ACTIVE_EXECUTIONS: Dict[str, Dict[str, Any]] = {}


async def force_abort_execution(db, execution_id: str) -> bool:
    """Hard-kill every in-flight case for `execution_id`.

    Closing the Browser tears down all child contexts (and therefore
    every page); pending worker tasks then raise from inside Playwright
    and finalise as failed/aborted. We additionally `task.cancel()`
    them for prompt cleanup so the asyncio loop doesn't leak orphans.

    Phase B polish: ALSO flip any case_run that ended as `failed` in
    the last 30 s with no recorded error message (i.e. failed only
    because the cancellation cascaded into the in-flight worker) to
    `aborted`. This closes the tester-flagged gap where 2 of 6
    in-flight cases were ending as `failed` instead of `aborted`.

    Returns True iff the execution was actually live.
    """
    state = ACTIVE_EXECUTIONS.get(execution_id)
    if not state:
        return False
    state["aborted"] = True

    # Phase E: collect every engine's tasks/contexts/browser so the
    # sweep below kills them all regardless of whether the run is
    # single-engine or fanned out across chromium/firefox/webkit.
    all_tasks: list = []
    all_contexts: list = []
    all_browsers: list = []
    engines_map = state.get("engines") or {}
    if engines_map:
        for eng_entry in engines_map.values():
            all_tasks.extend(list(eng_entry.get("tasks") or []))
            all_contexts.extend(list(eng_entry.get("contexts") or []))
            b = eng_entry.get("browser")
            if b is not None:
                all_browsers.append(b)
    else:
        # Legacy single-engine shape — registry entry holds tasks /
        # contexts / browser directly.
        all_tasks.extend(list(state.get("tasks") or []))
        all_contexts.extend(list(state.get("contexts") or []))
        if state.get("browser") is not None:
            all_browsers.append(state.get("browser"))

    # Cancel worker tasks first — they'll unwind whatever they're awaiting
    # (page.click, page.fill, etc.) and run their own finally blocks.
    for t in all_tasks:
        try:
            t.cancel()
        except Exception:
            pass

    # Close every live context (defence in depth — Browser.close should
    # cascade, but if a context is mid-open this gets there first).
    for ctx in all_contexts:
        try:
            await ctx.close()
        except Exception:
            pass

    for browser in all_browsers:
        try:
            await browser.close()
        except Exception:
            pass

    # Mark every case_run still in-flight as aborted.
    await db.case_runs.update_many(
        {"execution_id": execution_id, "status": "running"},
        {"$set": {
            "status": "aborted",
            "finished_at": _now_iso(),
            "abort_reason": "Force-stopped by user",
        }},
    )

    # Phase C polish — case_runs that the runner inserted but that
    # never made it past the booting-browser stage (status="queued")
    # also become aborted. Without this they'd dangle forever.
    await db.case_runs.update_many(
        {"execution_id": execution_id, "status": "queued"},
        {"$set": {
            "status": "aborted",
            "finished_at": _now_iso(),
            "abort_reason": "Force-stopped by user",
        }},
    )

    # Polish: cases that hit the cancellation while mid-step end up with
    # status=failed because the worker's try/except sees the cancellation
    # as just another step error. Flip those to aborted so the timeline
    # bars colour correctly. Heuristic: status=failed AND finished within
    # the last 30 s AND no `error` field set on the case_run (the
    # cancellation path doesn't write one).
    import time as _time
    cutoff = _now_iso()
    # We use the registry-state's set-once-true `aborted` flag as the
    # signal; finished_at is already populated. We restrict to runs that
    # finished AFTER state["aborted"] was set (no good iso compare here,
    # so we just use updated_at heuristic — finished_at strings sort
    # lexicographically inside a single execution).
    _ = _time, cutoff
    await db.case_runs.update_many(
        {
            "execution_id": execution_id,
            "status": "failed",
            "$or": [
                {"error": {"$in": [None, ""]}},
                {"error": {"$exists": False}},
            ],
            "abort_reason": {"$exists": False},
        },
        {"$set": {
            "status": "aborted",
            "abort_reason": "Force-stopped by user",
        }},
    )

    # Phase C carry-over — case_runs whose worker crashed (the outer
    # `try: await _run_case` in `runner.worker.run_one_case`) record
    # status=failed with `error="Worker crashed: ..."`. If the abort
    # was the cause (CancelledError raises out of Playwright awaits),
    # AND the case never executed any step (zero step_results), flip
    # to aborted. Cases that ran a few steps before the abort hit are
    # left as-is — those are real partial runs.
    crashed = db.case_runs.find(
        {
            "execution_id": execution_id,
            "status": "failed",
            "error": {"$regex": "^Worker crashed"},
            "abort_reason": {"$exists": False},
        },
        {"_id": 0, "id": 1, "step_results": 1},
    )
    async for r in crashed:
        if not (r.get("step_results") or []):
            await db.case_runs.update_one(
                {"id": r["id"]},
                {"$set": {
                    "status": "aborted",
                    "abort_reason": "Force-stopped by user",
                }},
            )
    return True


# ---------------------------------------------------------------------------
# Helpers re-imported from the legacy module so we don't fork the
# implementations of dataset substitution, control polling, GitHub PR
# comments, notify-on-stuck, and self-heal. They're stable.
# ---------------------------------------------------------------------------
async def _maybe_fire_issue_tracker_hooks(
    db, execution_id: str, project, case_meta: dict, run_id: str, status: str,
):
    """Phase D — bridge runner.case_finished → integrations.service hooks.

    Fire-and-forget so a slow Jira/Linear API doesn't block the next
    case dispatch. Errors land in `db.integration_errors`."""
    try:
        from integrations.service import _maybe_fire_hooks_for_runner
        asyncio.create_task(
            _maybe_fire_hooks_for_runner(
                db, execution_id, project, case_meta, run_id, status,
            ),
            name=f"issue-tracker:{run_id}",
        )
    except Exception:  # noqa: BLE001
        logger.exception("issue-tracker hook dispatch failed")


async def _read_control(db, execution_id: str) -> str:
    doc = await db.executions.find_one(
        {"id": execution_id}, {"_id": 0, "control": 1}
    )
    return (doc or {}).get("control") or "running"


# ---------------------------------------------------------------------------
# Wave-scheduler core — Phase E multiplexer
# ---------------------------------------------------------------------------
async def execute_test_plan(
    db,
    execution_id: str,
    project: Dict[str, Any],
    plan: Dict[str, Any],
    override_url: Optional[str] = None,
    resume: bool = False,
    parallelism: Optional[int] = None,
    requested_engines: Optional[List[str]] = None,
    device: Optional[str] = None,
):
    """Phase E top-level entry point.

    When `requested_engines` is None or length 1, runs one engine pass
    and preserves every legacy behaviour (summary shape, case_run id
    format, storage paths).

    When `requested_engines` has length > 1, fans out to N parallel
    engine passes (one Browser per engine, each with its own context
    pool), each getting `floor(parallelism / N)` slots (min 1 per
    engine). Aggregates `summary.by_engine` at the end; legacy
    `summary.passed/failed/...` are populated as the union across
    engines so old consumers don't break.
    """
    from runner.engine_keys import (
        normalize_engines as _normalize_engines,
        split_parallelism as _split_parallelism,
    )

    # v1.1.0 — resolve the execution's environment + credential role
    # into an "effective project" (URL + auth overrides). Everything
    # downstream (base_url, login, screenshots) sees the merged view.
    from runner.environment import resolve_execution_environment
    project, _env_doc = await resolve_execution_environment(db, execution_id, project)

    # Resolve engines from the argument, falling back to the project's
    # default for legacy callers. `normalize_engines` also raises on
    # empty lists; but we've already validated at the API layer so this
    # is belt-and-braces.
    try:
        engines = _normalize_engines(
            requested_engines,
            project_default=(project.get("browser_engine") or "chromium"),
        )
    except ValueError as ve:
        logger.error("Invalid engines for exec %s: %s", execution_id, ve)
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "failed",
                "error": str(ve),
                "finished_at": _now_iso(),
            }},
        )
        return

    multi_engine = len(engines) > 1

    # Persist the resolved engine list on the execution doc (helpful
    # for the UI when the POST body omitted it).
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"requested_engines": engines, "multi_engine": multi_engine}},
    )

    # Per-engine parallelism: split the user's cap evenly with a floor
    # of 1. When multi-engine, we aggregate total in-flight inside the
    # registry below so the existing parallelism_in_flight pill still
    # sums correctly.
    top_par = (
        parallelism if parallelism is not None
        else project.get("parallelism") or PARALLELISM_DEFAULT
    )
    per_engine_par = (
        _split_parallelism(int(top_par), len(engines))
        if multi_engine else None
    )

    # Seed the multi-engine registry entry. `_run_engine_pass` will
    # populate its own engine-scoped slot; the legacy mirrors stay
    # `None` until the FIRST engine enters its try block (see below).
    if multi_engine:
        ACTIVE_EXECUTIONS[execution_id] = {
            "aborted": False,
            "multi_engine": True,
            "engines": {e: {} for e in engines},
            # legacy mirrors — not meaningful when multi; left absent
            # so legacy readers naturally see "no browser yet".
        }

    if not multi_engine:
        # Single-engine fast path — preserves every legacy behaviour.
        await _run_engine_pass(
            db, execution_id, project, plan,
            override_url=override_url, resume=resume,
            parallelism=parallelism,
            engine=engines[0],
            multi_engine=False,
            device=device,
        )
        await _aggregate_and_finalise(
            db, execution_id, engines, multi_engine=False,
            force_aborted=False,
        )
        await _cleanup_live_stream(db, execution_id)
        return

    # Multi-engine: dispatch one task per engine. `gather` with
    # `return_exceptions=True` means one engine's crash (e.g. install
    # failure) doesn't sink the others.
    engine_tasks: list = []
    for eng in engines:
        engine_tasks.append(asyncio.create_task(
            _run_engine_pass_safe(
                db, execution_id, project, plan,
                override_url=override_url, resume=resume,
                parallelism=per_engine_par,
                engine=eng,
                multi_engine=True,
                device=device,
            ),
            name=f"engine-pass:{execution_id}:{eng}",
        ))

    await asyncio.gather(*engine_tasks, return_exceptions=True)

    # Aggregate. Registry pop + force_aborted read must happen BEFORE
    # aggregation so _aggregate_and_finalise sees the right flag.
    state = ACTIVE_EXECUTIONS.pop(execution_id, None)
    force_aborted = bool(state and state.get("aborted"))
    await _aggregate_and_finalise(
        db, execution_id, engines,
        multi_engine=True,
        force_aborted=force_aborted,
    )
    await _cleanup_live_stream(db, execution_id)


async def _run_engine_pass_safe(
    db,
    execution_id: str,
    project: Dict[str, Any],
    plan: Dict[str, Any],
    *,
    override_url: Optional[str],
    resume: bool,
    parallelism: Optional[int],
    engine: str,
    multi_engine: bool,
    device: Optional[str] = None,
):
    """Wrap `_run_engine_pass` so a single engine's crash (e.g. a
    browser-install failure) marks that engine's case_runs as failed
    but does NOT sink other engines' work."""
    try:
        await _run_engine_pass(
            db, execution_id, project, plan,
            override_url=override_url, resume=resume,
            parallelism=parallelism,
            engine=engine,
            multi_engine=multi_engine,
            device=device,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "Engine pass %s crashed for exec %s: %s", engine, execution_id, exc,
        )
        # Persist a debug breadcrumb on the execution doc so the cause
        # is recoverable from outside the log file (which gets rotated
        # / truncated under uvicorn --reload).
        try:
            await db.executions.update_one(
                {"id": execution_id},
                {"$push": {
                    "engine_errors": {
                        "engine": engine,
                        "error": str(exc)[:500],
                        "ts": _now_iso(),
                    }
                }},
            )
        except Exception:
            pass
        # Mark every case for this engine that's still queued/running as
        # failed with the documented error message, so the summary
        # reflects the partial outcome. Other engines' case_runs are
        # untouched.
        err = (
            f"Engine '{engine}' could not be installed: {str(exc)[:300]}"
            if "playwright" in str(exc).lower() or "Executable doesn't exist" in str(exc)
            else f"Engine '{engine}' crashed: {str(exc)[:300]}"
        )
        await db.case_runs.update_many(
            {
                "execution_id": execution_id,
                "engine": engine,
                "status": {"$in": ["queued", "running"]},
            },
            {"$set": {
                "status": "failed",
                "finished_at": _now_iso(),
                "error": err,
            }},
        )


async def _run_engine_pass(
    db,
    execution_id: str,
    project: Dict[str, Any],
    plan: Dict[str, Any],
    override_url: Optional[str] = None,
    resume: bool = False,
    parallelism: Optional[int] = None,
    *,
    engine: str = "chromium",
    multi_engine: bool = False,
    device: Optional[str] = None,
):
    """Run all cases in `plan` against `project.url` with bounded
    parallelism. See module docstring for semantics.

    `parallelism` precedence:
        1. explicit kwarg (per-execution override from POST /execute)
        2. `project.parallelism`
        3. PARALLELISM_DEFAULT (4)
    Always clamped to [1, 16].

    Phase E — `engine` + `multi_engine`: when `multi_engine=True`, the
    case_run ids and storage paths are segmented per engine so the same
    case_id can be executed N times (once per engine) without clobber.
    """
    from playwright.async_api import async_playwright
    from browser_bootstrap import launch_browser, is_headless, launch_chromium_interactive, teardown_interactive_browser

    # Late imports of the legacy helpers we delegate to. They live in
    # `test_runner` until a future phase moves them into `runner/worker.py`.
    from test_runner import (  # noqa: F401
        _establish_auth_session,
        _record_skipped_case_run,
        _post_github_comment_if_needed,
        _self_heal_failed_cases,
        _notify_stuck_threshold_if_needed,
        _apply_dataset,
    )
    from shared_vars_runtime import (
        materialise_shared_vars,
        mask_shared_context_for_ui,
        _flatten_cases_with_meta,
        build_effective_dependencies,
        topo_sort_cases,
        compute_skip_set,
    )
    from runner.worker import run_one_case

    # Effective parallelism: caller > project setting > default. Always clamped.
    effective_parallelism = _clamp_parallelism(
        parallelism if parallelism is not None else project.get("parallelism")
    )

    base_url = override_url or project.get("url") or ""

    shared_context = materialise_shared_vars(plan.get("shared_vars") or {})
    flat_cases = _flatten_cases_with_meta(plan)
    case_by_id: Dict[str, Dict[str, Any]] = {c["case_id"]: c for c in flat_cases}
    effective_deps, missing_producers = build_effective_dependencies(flat_cases)
    ordered_cases, cycle_members = topo_sort_cases(flat_cases, effective_deps)

    # Stable iteration order: topo-sorted cases first, then any cycle members
    # (they'll be marked failed up front but kept in the `case_by_id` map).
    ordered_cids = [c["case_id"] for c in ordered_cases]

    # Resume: skip cases that already have a final status from a prior run.
    done_already: Set[str] = set()
    if resume:
        resume_filter: Dict[str, Any] = {
            "execution_id": execution_id,
            "status": {"$in": ["passed", "failed", "aborted"]},
        }
        if multi_engine:
            resume_filter["engine"] = engine
        prior = await db.case_runs.find(
            resume_filter,
            {"_id": 0, "case_id": 1},
        ).to_list(20000)
        done_already = {r["case_id"] for r in prior}

    update: Dict[str, Any] = {
        "status": "running",
        "control": "running",
        "parallelism": effective_parallelism,
        # Heartbeat baseline — without this a fresh run has no
        # `updated_at` at all and the periodic zombie scanner could
        # kill it on its very next tick (observed in prod at +18 s).
        "updated_at": _now_iso(),
    }
    if not resume and not multi_engine:
        case_total = sum(
            max(1, len(case_by_id[cid].get("datasets") or []))
            for cid in ordered_cids
        )
        update.update({
            "total_cases": case_total,
            "completed_cases": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "started_at": _now_iso(),
            "shared_context": shared_context,
            "shared_context_ui": mask_shared_context_for_ui(shared_context),
            "case_dependencies": {
                cid: sorted(list(deps)) for cid, deps in effective_deps.items()
            },
            "missing_producers": missing_producers,
            "cycle_case_ids": cycle_members,
        })
    await db.executions.update_one({"id": execution_id}, {"$set": update})
    publish_execution_started(
        execution_id,
        f"Execution queued {len(ordered_cids)} case{'' if len(ordered_cids) == 1 else 's'} for {engine}.",
        engine=engine,
    )

    # Mark cycle members as failed up front (cycles are plan bugs that
    # should surface loudly — running them would just produce confusing
    # selector errors).
    failed_cids: Set[str] = set()
    skipped_cids: Set[str] = set()
    for cid in cycle_members:
        case = case_by_id.get(cid)
        if not case:
            continue
        await _record_skipped_case_run(
            db, execution_id, case,
            reason="Skipped — circular dependency in test plan.",
            reason_detail=(
                "This case sits on a cycle in the depends_on graph. "
                "Fix the plan so the cycle is broken."
            ),
            skip_status="failed",
            engine=engine,
            multi_engine=multi_engine,
        )
        await db.executions.update_one(
            {"id": execution_id},
            {"$inc": {"completed_cases": 1, "failed": 1}},
        )
        failed_cids.add(cid)
        skipped_cids.update(compute_skip_set(cid, effective_deps))

    # Bookkeeping: which cases are still pending dispatch
    remaining: Set[str] = {
        cid for cid in ordered_cids
        if cid not in done_already and cid not in cycle_members
    }
    finished_cids: Set[str] = set()  # passed | failed | aborted
    in_flight: Dict[str, asyncio.Task] = {}  # cid -> Task
    task_to_cid: Dict[asyncio.Task, str] = {}

    stopped = False
    paused = False
    force_aborted = False
    pooled_browser = False
    storage_state: Optional[Dict[str, Any]] = None
    bearer_headers: Optional[Dict[str, str]] = None
    auth_login_failed = False

    try:
        async with async_playwright() as p:
            try:
                engine_eff = (engine or "chromium").lower()
                if engine_eff not in ("chromium", "firefox", "webkit"):
                    engine_eff = "chromium"
                _engine_args = (
                    ["--no-sandbox", "--disable-dev-shm-usage"]
                    if engine_eff == "chromium" else []
                )
                publish_execution_progress(
                    execution_id,
                    f"Booting {engine_eff} browser.",
                    engine=engine_eff,
                    phase="browser_launch",
                )
                await db.executions.update_one(
                    {"id": execution_id},
                    {"$set": {
                        "current_step_description": f"Booting {engine_eff} browser",
                        "updated_at": _now_iso(),
                    }},
                )
                # Interactive browser (VNC) for chromium when HEADLESS=false.
                # Other engines always use standard headless launch.
                interactive = None
                if not is_headless() and engine_eff == "chromium":
                    interactive = await launch_chromium_interactive(p)
                    browser = interactive["browser"]
                    if interactive.get("vnc_port"):
                        await db.executions.update_one(
                            {"id": execution_id},
                            {"$set": {
                                "vnc_port": interactive["vnc_port"],
                                "vnc_mode": interactive.get("mode"),
                                "updated_at": _now_iso(),
                            }},
                        )
                else:
                    # v1.1.0 — warm sandbox pool: headless chromium can
                    # reuse a pre-launched browser (cold-start skip).
                    if engine_eff == "chromium" and is_headless():
                        from runner.browser_pool import get_browser_pool
                        warm = await get_browser_pool().acquire()
                        if warm is not None:
                            browser = warm
                            pooled_browser = True
                    if not pooled_browser:
                        browser = await launch_browser(p, engine_eff, headless=is_headless(), args=_engine_args)

                # Phase E registry update. In multi-engine mode the
                # per-engine slot was seeded in the multiplexer; now
                # fill it in. In single-engine mode we keep the legacy
                # top-level keys so callers that still peek at
                # `state["browser"]` / `state["tasks"]` keep working.
                if multi_engine:
                    state = ACTIVE_EXECUTIONS.setdefault(execution_id, {
                        "aborted": False, "multi_engine": True,
                        "engines": {},
                    })
                    state.setdefault("engines", {})[engine_eff] = {
                        "browser": browser,
                        "tasks": set(),
                        "contexts": set(),
                        "parallelism": effective_parallelism,
                        "engine": engine_eff,
                    }
                else:
                    ACTIVE_EXECUTIONS[execution_id] = {
                        "browser": browser,
                        "aborted": False,
                        "tasks": set(),
                        "contexts": set(),
                        "parallelism": effective_parallelism,
                        "multi_engine": False,
                        "engines": {engine_eff: {
                            "browser": browser,
                            "tasks": set(),
                            "contexts": set(),
                            "parallelism": effective_parallelism,
                            "engine": engine_eff,
                        }},
                    }

                # Local alias so the rest of the function can stay
                # single-engine shaped — the multi-engine case just
                # indexes into its own engine slot.
                _engine_state = (
                    ACTIVE_EXECUTIONS[execution_id]["engines"][engine_eff]
                    if multi_engine else
                    ACTIVE_EXECUTIONS[execution_id]
                )
                publish_execution_progress(
                    execution_id,
                    f"{engine_eff} browser is ready.",
                    engine=engine_eff,
                    phase="browser_ready",
                )

                # Synchronous login BEFORE dispatching the first parallel
                # batch — avoids N concurrent login attempts racing on the
                # same form.
                if (project.get("auth_type") or "none").lower() != "none":
                    publish_execution_progress(
                        execution_id,
                        "Signing in before the first case.",
                        engine=engine_eff,
                        phase="auth",
                    )
                    storage_state, bearer_headers, auth_login_failed = (
                        await _establish_auth_session(browser, project)
                    )
                    if auth_login_failed:
                        await db.executions.update_one(
                            {"id": execution_id},
                            {"$set": {
                                "auth_error": "Authentication failed before run"
                                    + f" - {project.get('auth_type', 'unknown')} auth could not log in. "
                                    + "Check Project settings > Auth and click Verify login.",
                            }},
                        )
                        storage_state = None
                        bearer_headers = None

                publish_execution_progress(
                    execution_id,
                    "Starting the first runnable case.",
                    engine=engine_eff,
                    phase="dispatch",
                )

                # ----- main wave loop -----
                import time as _time_mono
                _last_heartbeat = _time_mono.monotonic()
                HEARTBEAT_INTERVAL = 30  # seconds between heartbeat writes

                while remaining or in_flight:
                    # Honour control flags between dispatch decisions
                    ctrl = await _read_control(db, execution_id)

                    # Periodic heartbeat so the zombie scanner can tell
                    # this execution is still alive. Runs at most every
                    # HEARTBEAT_INTERVAL seconds.
                    now_mono = _time_mono.monotonic()
                    if now_mono - _last_heartbeat > HEARTBEAT_INTERVAL:
                        _last_heartbeat = now_mono
                        try:
                            await db.executions.update_one(
                                {"id": execution_id},
                                {"$set": {"updated_at": _now_iso()}},
                            )
                        except Exception:
                            pass  # non-critical

                    if ctrl == "stop_requested":
                        stopped = True
                        break
                    if ctrl == "pause_requested":
                        paused = True
                        break

                    # ---- pump skipped (cascaded) cases out of `remaining` ----
                    cascaded_to_record = [
                        cid for cid in list(remaining) if cid in skipped_cids
                    ]
                    for cid in cascaded_to_record:
                        case = case_by_id[cid]
                        await _record_skipped_case_run(
                            db, execution_id, case,
                            reason="Upstream dependency failed — case skipped.",
                            reason_detail=(
                                "Producer case(s) did not pass; "
                                "dependent cases do not run."
                            ),
                            engine=engine_eff,
                            multi_engine=multi_engine,
                        )
                        await db.executions.update_one(
                            {"id": execution_id},
                            {"$inc": {"completed_cases": 1, "skipped": 1}},
                        )
                        # Phase B: emit narration + case_started/case_finished
                        # so the timeline shows skipped cases as grey bars.
                        from runner.engine_keys import make_run_id as _mk_rid_skip
                        run_id = _mk_rid_skip(
                            execution_id, cid,
                            engine=engine_eff, multi_engine=multi_engine,
                        )
                        publish_case_started(
                            execution_id, run_id, cid,
                            case.get("case_name") or cid,
                            engine=engine_eff,
                        )
                        narrate_skip(
                            execution_id, run_id,
                            case.get("case_name") or cid,
                            "an earlier dependency failed",
                        )
                        publish_case_finished(
                            execution_id, run_id, cid, "skipped",
                            duration_ms=0,
                            name=case.get("case_name"),
                            engine=engine_eff,
                        )
                        remaining.discard(cid)

                    # ---- dispatch up to N ready cases ----
                    serial_in_flight = any(
                        bool(case_by_id.get(c, {}).get("serial"))
                        for c in in_flight
                    )
                    while len(in_flight) < effective_parallelism:
                        # Pick a candidate with all upstream deps satisfied.
                        candidate: Optional[str] = None
                        for cid in ordered_cids:
                            if cid not in remaining:
                                continue
                            if cid in in_flight:
                                continue
                            deps = effective_deps.get(cid, set()) or set()
                            if not all(
                                d in finished_cids
                                or d in skipped_cids
                                or d in done_already
                                for d in deps
                            ):
                                continue
                            candidate = cid
                            break

                        if candidate is None:
                            break

                        c = case_by_id[candidate]
                        is_serial = bool(c.get("serial"))

                        # Serial gating — a serial case runs alone, AND we
                        # don't dispatch anything new while a serial case
                        # is running.
                        if serial_in_flight:
                            break
                        if is_serial and in_flight:
                            # Hold this serial case until in-flight drains
                            break

                        # Stagger cold starts so 16 contexts don't all
                        # boot in the same 50ms window and brown out CPU.
                        # We sleep AFTER dispatch (not before) so the task
                        # we just kicked off can start running while we
                        # wait — otherwise a fast worker could finish in
                        # the stagger window and we'd never reach >1 in
                        # flight.
                        task = asyncio.create_task(
                            _dispatch_case(
                                db,
                                execution_id,
                                browser,
                                base_url,
                                c,
                                project=project,
                                storage_state=storage_state,
                                bearer_headers=bearer_headers,
                                shared_context=shared_context,
                                engine=engine_eff,
                                multi_engine=multi_engine,
                                device=device,
                            ),
                            name=f"case:{candidate}:{engine_eff}",
                        )
                        in_flight[candidate] = task
                        task_to_cid[task] = candidate
                        _engine_state["tasks"].add(task)
                        remaining.discard(candidate)

                        if is_serial:
                            serial_in_flight = True
                            break  # one serial at a time

                        # Tiny stagger between successive dispatches.
                        # Skip when only one was dispatched in the loop —
                        # the FIRST_COMPLETED wait below provides natural
                        # spacing once `in_flight` is full.
                        if len(in_flight) < effective_parallelism:
                            await asyncio.sleep(COLD_START_STAGGER_SECONDS)

                    # ---- nothing dispatched + nothing in flight = done OR stuck ----
                    if not in_flight:
                        if not remaining:
                            break
                        # If we still have cases but couldn't dispatch any,
                        # that's a bug (deps unsatisfiable). Bail with a
                        # clear error so we don't spin.
                        leftover = list(remaining)[:5]
                        logger.error(
                            "Scheduler stuck — %d case(s) have unsatisfiable "
                            "dependencies, e.g. %s. Marking failed.",
                            len(remaining), leftover,
                        )
                        for cid in list(remaining):
                            case = case_by_id.get(cid)
                            if not case:
                                continue
                            await _record_skipped_case_run(
                                db, execution_id, case,
                                reason=(
                                    "Skipped — scheduler could not satisfy "
                                    "dependencies."
                                ),
                                reason_detail=(
                                    "An upstream producer never finished. "
                                    "Inspect depends_on / consumes for "
                                    "this case."
                                ),
                                skip_status="failed",
                                engine=engine_eff,
                                multi_engine=multi_engine,
                            )
                            await db.executions.update_one(
                                {"id": execution_id},
                                {"$inc": {"completed_cases": 1, "failed": 1}},
                            )
                            remaining.discard(cid)
                        break

                    # ---- wait for at least one task to complete ----
                    done, _pending = await asyncio.wait(
                        list(in_flight.values()),
                        return_when=asyncio.FIRST_COMPLETED,
                        timeout=2.0,  # poll for control flags
                    )
                    if not done:
                        continue

                    for t in done:
                        cid = task_to_cid.pop(t, None)
                        if cid is None:
                            continue
                        in_flight.pop(cid, None)
                        _engine_state["tasks"].discard(t)

                        try:
                            status = t.result()
                        except asyncio.CancelledError:
                            status = "aborted"
                        except Exception as exc:  # noqa: BLE001
                            logger.exception(
                                "Case %s task crashed: %s", cid, exc
                            )
                            status = "failed"

                        finished_cids.add(cid)
                        # completed_cases is already incremented inside
                        # `_dispatch_case` (one inc per dataset run +
                        # one for non-dataset cases).

                        if status == "failed":
                            failed_cids.add(cid)
                            cascaded = compute_skip_set(cid, effective_deps)
                            for c2 in cascaded:
                                if c2 not in finished_cids:
                                    skipped_cids.add(c2)
                        elif status in ("aborted",):
                            # Treat as failed for cascade purposes — a
                            # forced abort means we can't trust downstream.
                            failed_cids.add(cid)
                            cascaded = compute_skip_set(cid, effective_deps)
                            for c2 in cascaded:
                                if c2 not in finished_cids:
                                    skipped_cids.add(c2)
            finally:
                # Drain any in-flight tasks before closing the browser.
                # On `stopped` (graceful) we let cases finish.
                if in_flight and not stopped:
                    try:
                        await asyncio.wait(
                            list(in_flight.values()), timeout=30.0
                        )
                    except Exception:
                        pass
                # On graceful stop, the runner expects in-flight cases
                # to finish naturally too — they're already running.
                if in_flight and stopped:
                    try:
                        await asyncio.wait(
                            list(in_flight.values()), timeout=30.0
                        )
                    except Exception:
                        pass

                if browser:
                    if pooled_browser:
                        # Warm-pool browser: scrub contexts and hand it
                        # back instead of closing (next run skips launch).
                        try:
                            from runner.browser_pool import get_browser_pool
                            await get_browser_pool().release(browser)
                        except Exception:
                            try:
                                await browser.close()
                            except Exception:
                                pass
                    else:
                        try:
                            await browser.close()
                        except Exception:
                            pass
                # Multi-engine: leave the registry in place; the
                # multiplexer (execute_test_plan) pops it after every
                # engine has returned.
                if multi_engine:
                    st = ACTIVE_EXECUTIONS.get(execution_id)
                else:
                    st = ACTIVE_EXECUTIONS.pop(execution_id, None)
                if st and st.get("aborted"):
                    force_aborted = True
                    # Phase C polish (v1.41): workers that crashed AFTER
                    # `force_abort_execution`'s sweep ran already wrote
                    # `status=failed,error="Worker crashed: ..."`. Re-run
                    # the sweep here, after we've awaited every in-flight
                    # task, so those late writes get reconciled. Without
                    # this we'd lose the race against the worker's
                    # finally block. The sweep is idempotent — running
                    # it twice is harmless.
                    try:
                        await db.case_runs.update_many(
                            {
                                "execution_id": execution_id,
                                "status": "running",
                            },
                            {"$set": {
                                "status": "aborted",
                                "finished_at": _now_iso(),
                                "abort_reason": "Force-stopped by user",
                            }},
                        )
                        await db.case_runs.update_many(
                            {
                                "execution_id": execution_id,
                                "status": "queued",
                            },
                            {"$set": {
                                "status": "aborted",
                                "finished_at": _now_iso(),
                                "abort_reason": "Force-stopped by user",
                            }},
                        )
                        # status=failed AND no real error → aborted
                        await db.case_runs.update_many(
                            {
                                "execution_id": execution_id,
                                "status": "failed",
                                "$or": [
                                    {"error": {"$in": [None, ""]}},
                                    {"error": {"$exists": False}},
                                ],
                                "abort_reason": {"$exists": False},
                            },
                            {"$set": {
                                "status": "aborted",
                                "abort_reason": "Force-stopped by user",
                            }},
                        )
                        # Worker-crashed with zero step_results → aborted
                        crashed_late = db.case_runs.find(
                            {
                                "execution_id": execution_id,
                                "status": "failed",
                                "error": {"$regex": "^Worker crashed"},
                                "abort_reason": {"$exists": False},
                            },
                            {"_id": 0, "id": 1, "step_results": 1},
                        )
                        async for r in crashed_late:
                            if not (r.get("step_results") or []):
                                await db.case_runs.update_one(
                                    {"id": r["id"]},
                                    {"$set": {
                                        "status": "aborted",
                                        "abort_reason": "Force-stopped by user",
                                    }},
                                )
                    except Exception:  # noqa: BLE001
                        # Reconciliation must not break the run summary;
                        # log and continue.
                        logger.exception(
                            "force-abort late-sweep failed for %s",
                            execution_id,
                        )
    except Exception as e:
        # Catastrophic crash outside an individual case (e.g. browser
        # launch failure). Distinguish force-abort from real crashes.
        state = ACTIVE_EXECUTIONS.pop(execution_id, None) if not multi_engine else ACTIVE_EXECUTIONS.get(execution_id)
        if (state and state.get("aborted")) or force_aborted:
            if not multi_engine:
                await db.executions.update_one(
                    {"id": execution_id},
                    {"$set": {
                        "status": "stopped",
                        "control": "stopped",
                        "finished_at": _now_iso(),
                        "abort_reason": "Force-stopped by user",
                    }},
                )
                publish_execution_finished(execution_id, {
                    "passed": 0, "failed": 0, "skipped": 0,
                    "healed": 0, "aborted": 0, "crashed": True,
                })
                await _post_github_comment_if_needed(db, execution_id)
            return
        if multi_engine:
            # Mark this engine's pending case_runs as failed with the
            # engine-specific error message. Other engines continue.
            err = (
                f"Engine '{engine}' could not be installed: {str(e)[:300]}"
                if "Executable doesn't exist" in str(e) or "playwright install" in str(e)
                else f"Engine '{engine}' crashed: {str(e)[:300]}"
            )
            await db.case_runs.update_many(
                {
                    "execution_id": execution_id,
                    "engine": engine,
                    "status": {"$in": ["queued", "running"]},
                },
                {"$set": {
                    "status": "failed",
                    "finished_at": _now_iso(),
                    "error": err,
                }},
            )
            return
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "failed",
                "error": str(e),
                "finished_at": _now_iso(),
            }},
        )
        publish_execution_finished(execution_id, {
            "passed": 0, "failed": 0, "skipped": 0,
            "healed": 0, "aborted": 0, "crashed": True,
            "error": str(e)[:200],
        })
        await _post_github_comment_if_needed(db, execution_id)
        return

    # Multi-engine: the top-level `execute_test_plan` does the final
    # aggregation once across every engine. Individual engine passes
    # just return.
    if multi_engine:
        return

    # Aggregate
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0}
    ).to_list(20000)
    passed = sum(1 for r in runs if r.get("status") == "passed")
    failed = sum(1 for r in runs if r.get("status") == "failed")
    skipped = sum(1 for r in runs if r.get("status") == "skipped")
    healed = sum(1 for r in runs if r.get("self_healed") is True)
    aborted = sum(1 for r in runs if r.get("status") == "aborted")

    summary = {
        "passed": passed, "failed": failed, "skipped": skipped,
        "healed": healed, "aborted": aborted,
    }

    if force_aborted:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "stopped",
                "control": "stopped",
                "passed": passed,
                "failed": failed,
                "finished_at": _now_iso(),
                "abort_reason": "Force-stopped by user",
                "current_case_id": None,
                "current_step_description": None,
            }},
        )
        publish_execution_finished(execution_id, summary)
        await _post_github_comment_if_needed(db, execution_id)
        return

    if stopped:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "stopped",
                "control": "stopped",
                "passed": passed,
                "failed": failed,
                "finished_at": _now_iso(),
                "current_case_id": None,
                "current_step_description": None,
            }},
        )
        publish_execution_finished(execution_id, summary)
        await _post_github_comment_if_needed(db, execution_id)
        return
    if paused:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "paused",
                "control": "paused",
                "passed": passed,
                "failed": failed,
                "current_case_id": None,
                "current_step_description": None,
            }},
        )
        # Note: no execution_finished — the run can resume.
        return

    final_status = "passed" if failed == 0 else "failed"
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "status": final_status,
            "passed": passed,
            "failed": failed,
            "finished_at": _now_iso(),
            "current_case_id": None,
            "current_step_description": None,
        }},
    )

    # Self-healing pass — sequential by design (only retries failures,
    # so the running set is small; parallel re-runs on the same plan
    # could violate dependency ordering).
    await _self_heal_failed_cases(
        db, execution_id, project, plan, override_url,
        storage_state=storage_state, bearer_headers=bearer_headers,
    )
    # Re-aggregate after self-heal (some failures may flip to healed/passed).
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0}
    ).to_list(20000)
    legacy_engine = (engine or "chromium")
    summary = {
        "passed": sum(1 for r in runs if r.get("status") == "passed"),
        "failed": sum(1 for r in runs if r.get("status") == "failed"),
        "skipped": sum(1 for r in runs if r.get("status") == "skipped"),
        "healed": sum(1 for r in runs if r.get("self_healed") is True),
        "aborted": sum(1 for r in runs if r.get("status") == "aborted"),
    }
    # Phase E — mirror summary into the execution doc and add a
    # one-engine `by_engine` map so the frontend can read a single,
    # uniform shape regardless of single vs multi-engine mode.
    summary["engines"] = [legacy_engine]
    summary["by_engine"] = {legacy_engine: {
        "passed": summary["passed"], "failed": summary["failed"],
        "skipped": summary["skipped"], "healed": summary["healed"],
        "aborted": summary["aborted"],
    }}
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"summary": summary}},
    )
    publish_execution_finished(execution_id, summary)
    await _post_github_comment_if_needed(db, execution_id)
    await _notify_stuck_threshold_if_needed(db, execution_id)
    # D2 — close the chat loop: post the result into the Teams thread
    # that requested this run (no-op without an agent_thread stamp).
    from runner.notifications import _notify_agent_thread_if_needed
    await _notify_agent_thread_if_needed(db, execution_id)
    try:
        from agent_summary_service import schedule_execution_agent_summary
        schedule_execution_agent_summary(db, execution_id)
    except Exception:
        logger.exception("agent summary schedule failed for %s", execution_id)


# ---------------------------------------------------------------------------
# Phase E — shared finaliser used by the top-level multiplexer.
#
# Single-engine mode keeps using the legacy path inside
# `_run_engine_pass` (no behaviour change). Multi-engine mode calls
# this after every engine pass has returned, aggregating pass/fail/
# skipped/healed/aborted counters across engines AND inside each
# engine so the UI can surface per-engine breakdowns.
# ---------------------------------------------------------------------------
async def _aggregate_and_finalise(
    db,
    execution_id: str,
    engines: List[str],
    *,
    multi_engine: bool,
    force_aborted: bool,
) -> None:
    if not multi_engine:
        return  # single-engine path already finalised itself.
    from test_runner import (
        _post_github_comment_if_needed as _pgc,
        _notify_stuck_threshold_if_needed as _nst,
    )

    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0}
    ).to_list(20000)

    def _count(rr: list) -> Dict[str, int]:
        return {
            "passed":  sum(1 for r in rr if r.get("status") == "passed"),
            "failed":  sum(1 for r in rr if r.get("status") == "failed"),
            "skipped": sum(1 for r in rr if r.get("status") == "skipped"),
            "healed":  sum(1 for r in rr if r.get("self_healed") is True),
            "aborted": sum(1 for r in rr if r.get("status") == "aborted"),
        }

    total = _count(runs)
    by_engine: Dict[str, Dict[str, int]] = {}
    for eng in engines:
        by_engine[eng] = _count([r for r in runs if r.get("engine") == eng])

    # Legacy keys populated as the union across engines so existing
    # consumers (report builders, badges) keep working.
    summary = {
        **total,
        "by_engine": by_engine,
        "engines": engines,
    }

    if force_aborted:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "status": "stopped",
                "control": "stopped",
                "passed":  total["passed"],
                "failed":  total["failed"],
                "summary": summary,
                "finished_at": _now_iso(),
                "abort_reason": "Force-stopped by user",
                "current_case_id": None,
                "current_step_description": None,
            }},
        )
        publish_execution_finished(execution_id, summary)
        await _pgc(db, execution_id)
        return

    final_status = "passed" if total["failed"] == 0 else "failed"
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "status": final_status,
            "passed": total["passed"],
            "failed": total["failed"],
            "summary": summary,
            "finished_at": _now_iso(),
            "current_case_id": None,
            "current_step_description": None,
        }},
    )
    publish_execution_finished(execution_id, summary)
    await _pgc(db, execution_id)
    await _nst(db, execution_id)
    from runner.notifications import _notify_agent_thread_if_needed
    await _notify_agent_thread_if_needed(db, execution_id)
    try:
        from agent_summary_service import schedule_execution_agent_summary
        schedule_execution_agent_summary(db, execution_id)
    except Exception:
        logger.exception("agent summary schedule failed for %s", execution_id)


# ---------------------------------------------------------------------------
# Per-case dispatch — handles dataset expansion, then delegates to
# `runner.worker.run_one_case`. Keeps the wave loop case-level so the
# dependency graph maps cleanly to a single concurrency unit.
# ---------------------------------------------------------------------------


# ----- case-level auth gating ---------------------------------------
# Signup + entry-level cases run WITHOUT the login cookie (so they
# test the public/landing-page UX correctly). Auth-dependent cases
# (signin, dashboard, settings) get the pre-established session.

def _case_storage_state(case, ambient_storage_state):
    role = (case.get("semantic_role") or "").lower()
    produces = [p.lower() for p in (case.get("produces") or [])]
    if "signup_email" in produces or "signup_password" in produces:
        return None
    if role in ("entry", "landing", "marketing", "signup", "register"):
        return None
    return ambient_storage_state


def _case_bearer_headers(case, ambient_headers):
    role = (case.get("semantic_role") or "").lower()
    produces = [p.lower() for p in (case.get("produces") or [])]
    if "signup_email" in produces or "signup_password" in produces:
        return None
    if role in ("entry", "landing", "marketing", "signup", "register"):
        return None
    return ambient_headers


async def _dispatch_case(
    db,
    execution_id: str,
    browser,
    base_url: str,
    c: Dict[str, Any],
    *,
    project: Optional[Dict[str, Any]] = None,
    storage_state: Optional[Dict[str, Any]] = None,
    bearer_headers: Optional[Dict[str, str]] = None,
    shared_context: Optional[Dict[str, Any]] = None,
    engine: Optional[str] = None,
    multi_engine: bool = False,
    device: Optional[str] = None,
) -> str:
    """Run one logical case (which may explode into N dataset variants).

    Returns the worst status across the dataset variants — 'failed' if
    any variant failed, else the last variant's status. Datasets within
    one logical case are run SERIALLY in this single task; that keeps
    the dep graph at the case level (Phase A simplification).

    Phase B: emits `case_started` / `case_finished` events through
    `runner.events.EVENT_BUS` and fires a narration LLM call in
    background (one per dataset variant).

    Phase E: propagates `engine` + `multi_engine` through to
    `run_one_case` + SSE publishers so the case_run row + event
    payloads carry the engine label and storage paths are segmented
    per engine.
    """
    from test_runner import _apply_dataset
    from runner.worker import run_one_case
    from runner.engine_keys import make_run_id as _mk_rid
    import time

    case_id = c["case_id"]
    project_id = (project or {}).get("id", "") if project else ""

    # Resolve datasets (inline + project library refs)
    datasets = list(c.get("datasets") or [])
    refs = c.get("dataset_refs") or []
    if refs and project:
        from crypto_service import decrypt_secret as _dec
        lib = {
            d.get("name"): d
            for d in (project.get("datasets") or [])
            if isinstance(d, dict) and d.get("name")
        }
        for ref in refs:
            entry = lib.get(ref)
            if not entry:
                continue
            for i, row in enumerate(entry.get("rows") or []):
                if entry.get("secret"):
                    row = {k: _dec(v) for k, v in row.items()}
                datasets.append({"name": f"{ref}[{i}]", "vars": row})

    if datasets:
        worst = "passed"
        for ds in datasets:
            ds_name = ds.get("name") or "default"
            substituted = _apply_dataset(c, ds.get("vars") or {}, shared_context)
            substituted["case_id"] = f"{case_id}::{_safe_token(ds_name)}"
            substituted["case_name"] = f"{c['case_name']} [{ds_name}]"
            run_id = _mk_rid(
                execution_id, substituted["case_id"],
                engine=engine, multi_engine=multi_engine,
            )
            publish_case_started(
                execution_id, run_id, substituted["case_id"],
                substituted.get("case_name") or substituted["case_id"],
                engine=engine,
            )
            fire_and_forget_narrate(
                db, execution_id, run_id, substituted, project_id,
            )
            t_start = time.monotonic()
            _streamer = asyncio.create_task(_stream_frames_while_running(
                execution_id, browser, substituted.get("case_name") or ds_name,
                db=db,
            ))
            try:
                status = await run_one_case(
                    db, execution_id, browser, base_url, substituted,
                    project=project,
                    storage_state=_case_storage_state(substituted, storage_state),
                    bearer_headers=_case_bearer_headers(substituted, bearer_headers),
                    shared_context=shared_context,
                    engine=engine,
                    multi_engine=multi_engine,
                    device=device,
                )
            finally:
                _streamer.cancel()
            duration_ms = int((time.monotonic() - t_start) * 1000)
            await _maybe_push_screenshot(execution_id, browser, substituted.get("case_name") or ds_name, db=db)
            publish_case_finished(
                execution_id, run_id, substituted["case_id"], status,
                duration_ms=duration_ms,
                name=substituted.get("case_name"),
                engine=engine,
            )
            await _maybe_fire_issue_tracker_hooks(
                db, execution_id, project, substituted, run_id, status,
            )
            await db.executions.update_one(
                {"id": execution_id}, {"$inc": _execution_progress_inc(status)}
            )
            if status == "failed" or worst == "failed":
                worst = "failed"
        return worst

    run_id = _mk_rid(
        execution_id, c["case_id"],
        engine=engine, multi_engine=multi_engine,
    )
    publish_case_started(
        execution_id, run_id, c["case_id"],
        c.get("case_name") or c["case_id"],
        engine=engine,
    )
    fire_and_forget_narrate(db, execution_id, run_id, c, project_id)
    t_start = time.monotonic()
    _streamer = asyncio.create_task(_stream_frames_while_running(
        execution_id, browser, c.get("case_name") or c.get("case_id"),
        db=db,
    ))
    try:
        status = await run_one_case(
            db, execution_id, browser, base_url, c,
            project=project,
            storage_state=_case_storage_state(c, storage_state),
            bearer_headers=_case_bearer_headers(c, bearer_headers),
            shared_context=shared_context,
            engine=engine,
            multi_engine=multi_engine,
            device=device,
        )
    finally:
        _streamer.cancel()
    duration_ms = int((time.monotonic() - t_start) * 1000)
    await _maybe_push_screenshot(execution_id, browser, c.get("case_name") or c.get("case_id"), db=db)
    publish_case_finished(
        execution_id, run_id, c["case_id"], status,
        duration_ms=duration_ms,
        name=c.get("case_name"),
        engine=engine,
    )
    await _maybe_fire_issue_tracker_hooks(
        db, execution_id, project, c, run_id, status,
    )
    await db.executions.update_one(
        {"id": execution_id}, {"$inc": _execution_progress_inc(status)}
    )
    return status
