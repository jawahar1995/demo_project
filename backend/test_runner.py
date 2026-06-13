"""Playwright-based test runner. Executes structured test cases and captures screenshots per step."""
import os
import re
import uuid
import asyncio
import base64
from copy import deepcopy
from runner.notifications import _notify_stuck_threshold_if_needed, _post_github_comment_if_needed, _notify_agent_thread_if_needed
from runner.self_heal import _read_control, _attempt_semantic_recovery, _self_heal_failed_cases, _find_case, _attempt_ai_selector_heal
from runner.step_executor import _substitute, _substitute_step, _apply_dataset, _safe_token, _split_selector_alternatives, _to_playwright_selector, _resolve_locator, _resolve_step_locator, _page_context_snapshot, _describe_step, _run_capture_step, _auto_dismiss_popups, _run_step
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from redactor import collect_project_secrets, redact, redact_step_result
from browser_bootstrap import launch_chromium, is_headless
from shared_vars_runtime import (
    materialise_shared_vars,
    mask_shared_context_for_ui,
    _flatten_cases_with_meta,
    build_effective_dependencies,
    topo_sort_cases,
    compute_skip_set,
    substitute_with_shared,
    extract_url_query,
    extract_json_path,
    find_response_in_buffer,
    apply_capture_regex,
    coerce_capture_value,
)


# --- Phase A (v1.39) — runner extracted to backend/runner/ ----------------
# `STORAGE`, `ACTIVE_EXECUTIONS`, and `force_abort_execution` are now owned
# by `runner.dispatcher` so the wave-based parallel scheduler shares one
# source of truth with anything that imports the legacy names from this
# module (server.py, tests, etc.). The re-exports below keep every call-site
# unchanged.
from runner.artifacts import STORAGE  # noqa: F401  (legacy import path)
from runner.dispatcher import (  # noqa: F401
    ACTIVE_EXECUTIONS,
    force_abort_execution,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.\-]+)\s*\}\}")


def _is_pure_api_case(case: dict) -> bool:
    steps = case.get("steps") or []
    if not steps:
        return False
    api_actions = {
        "api_call", "httpget", "httppost", "httpput", "httppatch",
        "httpdelete", "assertstatus", "assertjsonpath", "assertheader",
        "assertresponsetime", "assertschema",
    }
    return all(
        (s.get("action") or "").lower() in api_actions
        for s in steps
    )



async def execute_test_plan(
    db,
    execution_id: str,
    project: dict,
    plan: dict,
    override_url: Optional[str] = None,
    resume: bool = False,
    parallelism: Optional[int] = None,
    requested_engines: Optional[List[str]] = None,
    device: Optional[str] = None,
):
    """Run all test cases in plan against project URL. Update DB live.

    Phase A (v1.39): execution is now wave-based parallel. The legacy
    sequential implementation lived here for years; it has been moved to
    `runner.dispatcher.execute_test_plan` so the wave/topo logic and the
    per-step playwright code can evolve independently. Existing call-sites
    (`server.py` start_execution + execution_control resume) keep working
    untouched because we re-export the same name from this module.

    `parallelism` precedence:
        1. explicit kwarg (per-execution override from POST /execute body)
        2. `project.parallelism` (project-level setting, default 1)
        3. PARALLELISM_DEFAULT (1)
    Always clamped to [1, 16].

    Phase E (v1.43): `requested_engines` forwards the user-selected
    browser matrix to the scheduler (e.g. `["chromium", "firefox",
    "webkit"]`). The shim MUST pass it through verbatim — dropping it
    silently regressed the HTTP entry point in the first Phase E
    ship (server.py:execute_project → this shim → scheduler). Keep
    this forwarding contract in sync with `runner.dispatcher.execute_test_plan`'s
    signature; `test_execute_endpoint_forwards_browser_engines_to_scheduler`
    pins it at the API level.
    """
    from runner.dispatcher import execute_test_plan as _scheduler_execute_test_plan
    return await _scheduler_execute_test_plan(
        db,
        execution_id,
        project,
        plan,
        override_url=override_url,
        resume=resume,
        parallelism=parallelism,
        requested_engines=requested_engines,
        device=device,
    )




async def _establish_auth_session(browser, project: dict):
    """Run the configured login ONCE and return (storage_state_dict, bearer_headers_dict, login_failed_bool).

    storage_state captures cookies + localStorage so subsequent contexts open
    already authenticated. For bearer-token projects, returns the headers to
    inject on every new context instead.
    """
    from auth_runner import perform_login_if_configured
    from crypto_service import decrypt_secret

    auth_type = (project.get("auth_type") or "none").lower()
    if auth_type == "bearer":
        token = decrypt_secret(project.get("auth_bearer_token"))
        if not token:
            return None, None, True
        header_name = (project.get("auth_bearer_header") or "Authorization") or "Authorization"
        value = token if token.lower().startswith(("bearer ", "token ")) else f"Bearer {token}"
        return None, {header_name: value}, False

    ctx = await browser.new_context(viewport={"width": 1280, "height": 800}, ignore_https_errors=True)
    page = await ctx.new_page()
    try:
        res = await perform_login_if_configured(ctx, page, project)
        if not res.get("ok"):
            return None, None, True
        state = await ctx.storage_state()
        return state, None, False
    finally:
        try:
            await ctx.close()
        except Exception:
            pass


async def _record_skipped_case_run(
    db,
    execution_id: str,
    case: dict,
    reason: str,
    reason_detail: str = "",
    skip_status: str = "skipped",
    *,
    engine: Optional[str] = None,
    multi_engine: bool = False,
) -> None:
    """Insert (or update) a case_run that never actually executed because
    its upstream producer failed or the plan has a dependency cycle.
    `skip_status` is 'skipped' for the normal upstream-failed path and
    'failed' for cycles (so the cycle surfaces as a plan-level error the
    user can't miss).

    Phase E — when `multi_engine=True` the run_id is segmented per
    engine so the same case_id can be skipped independently on each
    engine. Legacy single-engine callers that don't pass `engine`
    default to chromium for the `engine` field (back-fill) while the
    run_id stays in its legacy format.
    """
    from runner.engine_keys import make_run_id as _mk_run_id
    case_id = case["case_id"]
    run_id = _mk_run_id(execution_id, case_id, engine=engine, multi_engine=multi_engine)
    now = _now_iso()
    doc = {
        "id": run_id,
        "execution_id": execution_id,
        "case_id": case_id,
        "engine": (engine or "chromium"),
        "case_name": case.get("case_name"),
        "module_name": case.get("module_name"),
        "group_name": case.get("group_name"),
        "priority": case.get("priority", "medium"),
        "tags": case.get("tags") or [],
        "semantic_role": case.get("semantic_role"),
        "produces": case.get("produces") or [],
        "consumes": case.get("consumes") or [],
        "depends_on": case.get("depends_on") or [],
        "status": skip_status,
        "started_at": now,
        "finished_at": now,
        "skipped_reason": reason,
        "skipped_reason_detail": reason_detail,
        "step_results": [{
            "index": 0,
            "action": "skipped",
            "status": skip_status,
            "description": reason,
            "error": reason_detail if skip_status == "failed" else None,
        }],
        "logs": [],
    }
    await db.case_runs.update_one(
        {"id": run_id},
        {"$set": doc},
        upsert=True,
    )


def _step_screenshot_url(execution_id: str, case_id: str, step_index: int) -> str:
    return (
        f"/api/executions/{execution_id}/cases/{case_id}"
        f"/screenshot/step_{step_index}.png"
    )


async def _run_case(db, execution_id: str, browser, base_url: str, case: dict, attempt: int = 0,
                    project: Optional[dict] = None,
                    storage_state: Optional[dict] = None,
                    bearer_headers: Optional[dict] = None,
                    shared_context: Optional[Dict[str, Any]] = None,
                    engine: Optional[str] = None,
                    multi_engine: bool = False, **kwargs):
    from runner.engine_keys import make_run_id as _mk_run_id, make_case_dir as _mk_case_dir
    case_id = case["case_id"]
    run_id = _mk_run_id(execution_id, case_id, engine=engine, multi_engine=multi_engine)
    case_dir = _mk_case_dir(STORAGE, execution_id, case_id, engine=engine, multi_engine=multi_engine)
    case_dir.mkdir(parents=True, exist_ok=True)

    # Collect every known secret string tied to this project (project-level
    # creds, environment creds, global API keys) so we can scrub them from
    # step logs + step_results before persisting to Mongo. Logs & step params
    # would otherwise contain the plaintext password a `fill()` step typed.
    secrets: list = []
    if project and project.get("id"):
        try:
            secrets = await collect_project_secrets(db, project["id"])
        except Exception:
            secrets = []

    if attempt == 0:
        # Stamp the case's planned step list onto the case_run row so
        # the UI can render a "what will run / what's running / what
        # ran" view during the live execution. step_results[] grows
        # as steps complete; planned_steps is the static blueprint
        # the UI joins against to highlight the currently-running
        # step and the pending tail.
        planned = []
        for i, s in enumerate(case.get("steps") or []):
            planned.append({
                "index": i,
                "action": str(s.get("action") or "")[:30],
                "description": str(
                    s.get("description") or _describe_step(s) or ""
                )[:160],
            })
        await db.case_runs.insert_one({
            "id": run_id,
            "execution_id": execution_id,
            "case_id": case_id,
            "engine": (engine or "chromium"),
            "case_name": case["case_name"],
            "module_name": case["module_name"],
            "group_name": case["group_name"],
            "priority": case["priority"],
            "tags": case.get("tags", []),
            "status": "running",
            "started_at": _now_iso(),
            "step_results": [],
            "planned_steps": planned,
            "logs": [],
            "auto_fix_attempts": [],
        })
    else:
        # Archive prior attempt and reset for new run
        prev = await db.case_runs.find_one({"id": run_id}, {"_id": 0}) or {}
        attempts = prev.get("auto_fix_attempts", []) + [{
            "attempt": attempt,
            "prior_status": prev.get("status"),
            "prior_step_results": prev.get("step_results", []),
            "started_at": _now_iso(),
        }]
        # Move prior screenshots to attempt-N subfolder so re-run doesn't overwrite
        try:
            attempt_dir = case_dir / f"attempt_{attempt - 1}"
            attempt_dir.mkdir(parents=True, exist_ok=True)
            for f in case_dir.glob("step_*.png"):
                f.rename(attempt_dir / f.name)
        except Exception:
            pass
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {
                "status": "running",
                "started_at": _now_iso(),
                "step_results": [],
                "logs": [],
                "auto_fix_attempts": attempts,
            }},
        )

    ctx_kwargs: Dict[str, Any] = {
        "viewport": {"width": 1280, "height": 800},
        "ignore_https_errors": True,
        # Record video for every case at 1280×800 — Playwright keeps
        # the file open until context.close(), at which point we
        # decide whether to keep it (failed cases) or delete it
        # (passed cases) to save disk. Trace is recorded too —
        # always retained, useful for green runs as well as red.
        "record_video_dir": str(case_dir),
        "record_video_size": {"width": 1280, "height": 800},
    }
    if storage_state:
        ctx_kwargs["storage_state"] = storage_state

    # Device emulation - applies viewport/is_mobile/has_touch from
    # a named preset so mobile-viewport tests work without manual config.
    device_name = (case.get("_device") or kwargs.get("device") or "").strip()
    if device_name and device_name.lower() != "desktop chrome":
        from runner.device_presets import apply_device_overrides
        apply_device_overrides(ctx_kwargs, device_name)

    # Phase H-3b — check the cross-pod force-abort flag BEFORE we pay
    # for an expensive Browser context (Chromium launch is ~1s). If a
    # different pod issued the abort while this case was queued, bail
    # now and persist `aborted` without ever spinning up the engine.
    try:
        from runner.queue import is_force_aborted as _is_force_aborted
        if await _is_force_aborted(db, execution_id):
            await db.case_runs.update_one(
                {"id": run_id},
                {"$set": {
                    "status": "aborted",
                    "finished_at": _now_iso(),
                    "logs": [f"[pre-launch] aborted — force_abort flag set on execution {execution_id}"],
                }},
            )
            return {
                "case_id": case_id, "run_id": run_id,
                "status": "aborted", "step_results": [],
            }
    except Exception:  # noqa: BLE001
        pass

    # Pure-API cases skip browser entirely — no Chromium, no screenshots,
    # no tracing. Run via lightweight httpx executor through api_step_runner.
    #
    # Audit-fix (Opus 2026-05-30) — `env_vars` was constructed at L~515
    # below, but the pure-API branch references it at L354 above the
    # construction site. NameError on every pure-API case. Hoist the
    # build to before any branch can take it. Idempotent; the L~515
    # block is now removed (single source of truth here).
    env_vars: Dict[str, str] = {}
    if project and isinstance(project.get("env_vars"), list):
        from crypto_service import decrypt_secret
        for ev in project["env_vars"]:
            if not isinstance(ev, dict):
                continue
            key = (ev.get("key") or "").strip()
            if not key:
                continue
            # AI-suggested entries that haven't been accepted yet
            # don't get expanded — the user has to explicitly accept
            # them first.
            if (ev.get("status") or "active") not in ("active", "approved", "accepted"):
                continue
            raw_val = ev.get("value") or ""
            if ev.get("secret"):
                try:
                    raw_val = decrypt_secret(raw_val)
                except Exception:
                    raw_val = ""
            env_vars[key] = str(raw_val)

    if _is_pure_api_case(case):
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {"logs": ["[api] pure-API case — skipping browser launch"]}},
        )
        from api_step_runner import run_pure_api_case
        overall_status, api_step_results, timing_summary = await run_pure_api_case(
            case,
            env_vars=env_vars,
            shared_context=shared_context,
        )
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {
                "status": overall_status,
                "step_results": api_step_results,
                "logs": ["[api] pure-API case completed"],
                "finished_at": _now_iso(),
                "timing_summary": timing_summary,
            }},
        )
        await db.executions.update_one(
            {"id": execution_id},
            {"$inc": {overall_status: 1}},
        )
        return {
            "case_id": case_id, "run_id": run_id,
            "status": overall_status, "step_results": api_step_results,
        }

    context = await browser.new_context(**ctx_kwargs)
    # Start tracing — saved to trace.zip on context close. Includes
    # snapshots, sources, screenshots; lets developers replay the
    # whole case in Playwright Inspector after the fact.
    try:
        await context.tracing.start(snapshots=True, screenshots=True, sources=True)
    except Exception:
        pass
    if bearer_headers:
        try:
            await context.set_extra_http_headers(bearer_headers)
        except Exception:
            pass
    page = await context.new_page()

    # If the project has authentication configured BUT we don't have a
    # pre-established session for some reason, fall back to per-case login.
    needs_per_case_login = (
        project
        and (project.get("auth_type") or "none").lower() == "form"
        and not storage_state
    )
    if needs_per_case_login:
        from auth_runner import perform_login_if_configured
        login_res = await perform_login_if_configured(context, page, project)
        if not login_res.get("ok"):
            await db.case_runs.update_one(
                {"id": run_id},
                {"$set": {
                    "status": "failed",
                    "finished_at": _now_iso(),
                    "step_results": [{
                        "index": 0,
                        "action": "auth_login",
                        "status": "failed",
                        "error": f"Authentication failed before case: {login_res.get('message','')}",
                        "description": "Pre-case login",
                    }],
                }},
            )
            await db.executions.update_one(
                {"id": execution_id}, {"$inc": {"failed": 1}}
            )
            try:
                await context.close()
            except Exception:
                pass
            return

    step_results = []
    logs = []
    failed_requests = []
    overall_status = "passed"

    page.on(
        "console",
        lambda msg: logs.append(f"[console.{msg.type}] {msg.text[:300]}"),
    )
    page.on("pageerror", lambda exc: logs.append(f"[pageerror] {str(exc)[:300]}"))

    def _on_requestfailed(req):
        try:
            failed_requests.append(
                f"{req.method} {req.url[:200]} — {req.failure or 'failed'}"
            )
        except Exception:
            pass

    def _on_response(res):
        try:
            if res.status >= 400:
                failed_requests.append(f"{res.status} {res.request.method} {res.url[:200]}")
        except Exception:
            pass

    page.on("requestfailed", _on_requestfailed)
    page.on("response", _on_response)

    # Phase 2 (capture step): keep a small per-case buffer of JSON / text
    # responses so a `capture` step with source=response_json can look up
    # the most recent matching response without forcing the user to wrap
    # the trigger in `expect_response`.
    response_buffer: list = []

    async def _buffer_response_body(res):
        try:
            ct = ""
            try:
                hdrs = res.headers if isinstance(res.headers, dict) else (await res.all_headers())
                ct = (hdrs.get("content-type") or hdrs.get("Content-Type") or "").lower()
            except Exception:
                pass
            entry = {"url": res.url, "status": res.status}
            if "application/json" in ct or res.url.lower().split("?", 1)[0].endswith(".json"):
                try:
                    entry["json"] = await res.json()
                except Exception:
                    try:
                        entry["text"] = await res.text()
                    except Exception:
                        pass
            response_buffer.append(entry)
            # Cap the buffer so a chatty SPA can't OOM us
            if len(response_buffer) > 200:
                del response_buffer[: len(response_buffer) - 200]
        except Exception:
            pass

    def _on_response_buf(res):
        try:
            asyncio.create_task(_buffer_response_body(res))
        except Exception:
            pass

    page.on("response", _on_response_buf)

    try:
        # Always start at base_url unless first step is navigate
        steps = case.get("steps", [])
        if not steps or steps[0].get("action") != "navigate":
            steps = [{"action": "navigate", "url": base_url}] + steps

        # Tier 4: attach pre-captured surface a11y from discovery
        # so _resolve_step_locator can fall back to it
        _surface_a11y = case.get("_surface_a11y")
        _surface_visible_text = case.get("_surface_visible_text")
        if _surface_a11y:
            for _s in steps:
                _s["_surface_a11y"] = _surface_a11y
                if _surface_visible_text:
                    _s["_surface_visible_text"] = _surface_visible_text

        # Phase 2: substitution moved INSIDE the per-step loop so values
        # captured mid-case (e.g. `capture` populates shared.order_id
        # at step 4) are resolved when subsequent steps run.

        # `env_vars` was built above (hoisted out of this block by the
        # Opus audit fix on 2026-05-30 so the pure-API branch sees the
        # same dict). Below we just continue with it.

        # Fetch performance baselines for API steps so we can flag
        # regression on timing. Baseline = avg duration_ms of the last
        # 5 passed runs for each step index.
        api_step_baselines: dict = {}
        try:
            recent = await db.case_runs.find(
                {"case_id": case_id, "status": "passed"},
                {"step_results": 1, "_id": 0},
            ).sort("finished_at", -1).limit(5).to_list(5)
            for run_doc in recent:
                for sr in run_doc.get("step_results") or []:
                    idx_key = sr.get("index", -1)
                    dur = sr.get("duration_ms", 0)
                    if dur and idx_key >= 0:
                        api_step_baselines.setdefault(idx_key, []).append(dur)
            # Average per index
            for idx_key, durs in api_step_baselines.items():
                api_step_baselines[idx_key] = round(sum(durs) / len(durs), 1)
        except Exception:
            api_step_baselines = {}

        for idx, raw_step in enumerate(steps):
            # Phase H-3b — cross-pod force-abort check. The control
            # endpoint sets `force_abort:true` on the executions doc;
            # workers on ANY pod notice it between steps and bail out.
            try:
                from runner.queue import is_force_aborted as _is_force_aborted
                if await _is_force_aborted(db, execution_id):
                    overall_status = "aborted"
                    logs.append(f"[step {idx}] aborted — force_abort flag set on execution {execution_id}")
                    break
            except Exception:  # noqa: BLE001
                pass

            step = _substitute_step(raw_step, shared_context or {}, env_vars=env_vars)
            if project and project.get("id"):
                step["project_id"] = project["id"]
            # Inject performance baseline into API steps so run_one_api_step
            # can compute performance_status (fast/normal/degraded/slow).
            bl_ms = api_step_baselines.get(idx)
            if bl_ms and step.get("action") in (
                "api_call", "httpget", "httppost", "httpput", "httppatch", "httpdelete",
            ):
                step["_baseline_ms"] = bl_ms
            step_start = _now_iso()
            screenshot_path = case_dir / f"step_{idx}.png"
            status = "passed"
            error = None
            alt_used = None
            tried = []
            via = None
            capture_meta = None
            description = step.get("description") or _describe_step(step)

            # publish current step on the execution doc for live UI.
            # `updated_at` doubles as the zombie-scanner heartbeat — the
            # dispatcher's wave-loop heartbeat can starve for minutes
            # while it awaits a long case, but steps tick constantly.
            await db.executions.update_one(
                {"id": execution_id},
                {"$set": {
                    "current_step_index": idx,
                    "current_step_description": description,
                    "current_step_total": len(steps),
                    "updated_at": _now_iso(),
                }},
            )

            # Phase B: stream step_started over SSE.
            try:
                from runner.events import publish_step_started
                publish_step_started(
                    execution_id, run_id, idx,
                    step.get("action") or "",
                    description,
                )
            except Exception:
                pass

            import time as _time_step
            _step_t0 = _time_step.monotonic()
            try:
                if step.get("action") == "capture":
                    capture_meta = await _run_capture_step(
                        page, context, step, response_buffer, shared_context,
                    )
                    # Persist updated shared_context to the execution so
                    # the live UI + downstream cases see it immediately.
                    await db.executions.update_one(
                        {"id": execution_id},
                        {"$set": {
                            "shared_context": shared_context,
                            "shared_context_ui": mask_shared_context_for_ui(shared_context),
                        }},
                    )
                    alt_used, tried, via = None, [], None
                else:
                    if project and project.get("id"):
                        step = {**step, "project_id": project["id"]}
                    alt_used, tried, via = await _run_step(page, step, base_url, response_buffer)
            except Exception as e:
                status = "failed"
                error = str(e)[:500]
                overall_status = "failed"

            try:
                await page.screenshot(path=str(screenshot_path), full_page=False)
            except Exception:
                pass

            # v1.9.0 BUG-1902b — durable screenshot fallback. When the
            # worker and the API tier don't share a disk and no S3-style
            # store is configured, step screenshots were unservable
            # (every report image 404'd). Mirror small step screenshots
            # into Mongo so the API can always serve them. Capped at
            # 300 KB per frame; failures never affect the case run.
            # v1.9.0 memory pass — skipped when a remote artifact store
            # (S3 etc.) is configured: the API serves from the store
            # directly, so double-writing would only burn Mongo
            # storage and I/O.
            try:
                from artifacts.store import get_store as _get_store, LocalDiskStore as _LDS
                _mirror_to_mongo = isinstance(_get_store(), _LDS)
            except Exception:  # noqa: BLE001
                _mirror_to_mongo = True
            try:
                if _mirror_to_mongo and screenshot_path.exists():
                    _shot_bytes = screenshot_path.read_bytes()
                    if 0 < len(_shot_bytes) <= 300_000:
                        await db.artifact_blobs.update_one(
                            {"_id": f"{execution_id}/{case_id}/step_{idx}.png"},
                            {"$set": {
                                "data": _shot_bytes,
                                "content_type": "image/png",
                                "execution_id": execution_id,
                                "case_id": case_id,
                                "ts": _now_iso(),
                            }},
                            upsert=True,
                        )
            except Exception:  # noqa: BLE001
                pass

            step_entry = {
                "index": idx,
                "action": step.get("action"),
                "duration_ms": int((_time_step.monotonic() - _step_t0) * 1000),
                "params": {k: v for k, v in step.items() if k != "action"},
                "description": description,
                "selector": step.get("selector", ""),
                "status": status,
                "error": error,
                "started_at": step_start,
                "screenshot": f"step_{idx}.png" if screenshot_path.exists() else None,
            }
            if alt_used and alt_used != step.get("selector"):
                step_entry["resolved_selector"] = alt_used
            if tried:
                step_entry["tried_alternatives"] = tried
            if via:
                # Persist the resolution strategy so the UI can render the
                # "semantic" / "css→semantic" chip in the step replay
                # panel and analytics can quantify how often the new
                # accessibility-tree path saves a click.
                step_entry["via"] = via
            if capture_meta:
                step_entry["capture"] = capture_meta
            api_result = step.get("_api_result")
            if api_result:
                step_entry["duration_ms"] = api_result.get("duration_ms", step_entry.get("duration_ms"))
                if api_result.get("timing_breakdown"):
                    step_entry["timing_breakdown"] = api_result["timing_breakdown"]
                if api_result.get("response_status"):
                    step_entry["response_status"] = api_result["response_status"]
                if api_result.get("response_body_sample"):
                    step_entry["response_body_sample"] = api_result["response_body_sample"]
                if api_result.get("performance_status"):
                    step_entry["performance_status"] = api_result["performance_status"]
            # Visual-alignment results (set when `_run_step` ran an
            # assert_visual_* step). Surfaces the structured details
            # — list of overlaps, overflow px, etc. — to the UI.
            if step.get("_visual_check"):
                step_entry["visual"] = step.pop("_visual_check")
            if step.get("_visual_diff"):
                step_entry["visual_diff"] = step.pop("_visual_diff")
            if step.get("_accessibility_audit"):
                step_entry["accessibility_audit"] = step.pop("_accessibility_audit")
            if status == "failed":
                # Enrich failure with page context so the report tells the user
                # WHERE we were and WHAT was going on — not just a parser error.
                step_entry["context"] = await _page_context_snapshot(
                    page, 10, logs, failed_requests,
                )
                step_entry["selector_alternatives"] = _split_selector_alternatives(
                    step.get("selector", "")
                )

            step_results.append(step_entry)

            # Phase B: stream step_finished over SSE.
            try:
                from runner.events import publish_step_finished
                _step_dur_ms = int((_time_step.monotonic() - _step_t0) * 1000)
                publish_step_finished(
                    execution_id, run_id, idx, status,
                    duration_ms=_step_dur_ms,
                    timing_breakdown=(step.get("_api_result") or {}).get("timing_breakdown"),
                    screenshot_url=(
                        _step_screenshot_url(execution_id, case_id, idx)
                        if screenshot_path.exists() else None
                    ),
                    error=error,
                    visual=step_entry.get("visual"),
                    visual_diff=step_entry.get("visual_diff"),
                    accessibility_audit=step_entry.get("accessibility_audit"),
                )
            except Exception:
                pass

            # update partial progress — redact secrets from logs + step params
            safe_step_results = [redact_step_result(sr, secrets) for sr in step_results]
            safe_logs = [redact(line, secrets) for line in logs]
            await db.case_runs.update_one(
                {"id": run_id},
                {"$set": {
                    "step_results": safe_step_results,
                    "logs": safe_logs,
                    "latest_screenshot": f"step_{idx}.png",
                }},
            )

            if status == "failed":
                break

    finally:
        # Stop the trace BEFORE closing the context — otherwise the
        # trace file is incomplete. Stored as <case_dir>/trace.zip.
        trace_path = case_dir / "trace.zip"
        try:
            await context.tracing.stop(path=str(trace_path))
        except Exception:
            pass
        await context.close()

        # Video file: Playwright writes it AFTER context.close. Path
        # is auto-generated; we move it to a stable name so the UI
        # can link to it. On passed cases we still keep the video —
        # disk is cheap, and passing cases are useful as
        # 'this is what good looks like' baselines.
        try:
            video_files = list(case_dir.glob("*.webm"))
            if video_files:
                stable = case_dir / "case.webm"
                if stable.exists():
                    stable.unlink()
                video_files[0].rename(stable)
                # Remove any stragglers (Playwright spawns one per
                # page; only the first matters for our flat case
                # structure).
                for extra in video_files[1:]:
                    try:
                        extra.unlink()
                    except Exception:
                        pass
        except Exception:
            pass

    # Compute case-level duration for performance reporting
    case_duration_ms = 0
    try:
        started = await db.case_runs.find_one({"id": run_id}, {"started_at": 1, "_id": 0})
        if started and started.get("started_at"):
            from datetime import datetime, timezone, timedelta
            dt_start = datetime.fromisoformat(started["started_at"].replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            case_duration_ms = int((now - dt_start).total_seconds() * 1000)
    except Exception:
        pass

    # Flag performance anomalies at case level
    perf_flags = []
    for sr in step_results:
        if sr.get("performance_status") == "slow":
            perf_flags.append(f"Step {sr.get('index', '?')} ({sr.get('action','')}) is slow: {sr.get('duration_ms',0)}ms (baseline: {sr.get('_baseline_ms','?')}ms)")
        elif sr.get("performance_status") == "degraded":
            perf_flags.append(f"Step {sr.get('index', '?')} ({sr.get('action','')}) is degraded: {sr.get('duration_ms',0)}ms")

    safe_step_results = [redact_step_result(sr, secrets) for sr in step_results]
    safe_logs = [redact(line, secrets) for line in logs[-200:]]
    set_doc = {
            "status": overall_status,
            "step_results": safe_step_results,
            "logs": safe_logs,
            "finished_at": _now_iso(),
            "case_duration_ms": case_duration_ms,
    }
    if perf_flags:
        set_doc["performance_flags"] = perf_flags
    await db.case_runs.update_one(
        {"id": run_id},
        {"$set": {
            "status": overall_status,
            "step_results": safe_step_results,
            "logs": safe_logs,
            "finished_at": _now_iso(),
        }},
    )

    # Phase H-3a — upload artifacts to the configured ArtifactStore.
    # LocalDisk = no-op early return (artifacts already on disk).
    # S3 = upload trace.zip + video.webm + step_NN.png screenshots so
    # other pods can serve them. Failures here NEVER fail the case —
    # the local copy is kept as defence-in-depth.
    try:
        from artifacts.store import get_store, LocalDiskStore
        store = get_store()
        if not isinstance(store, LocalDiskStore):
            key_prefix = (
                f"executions/{execution_id}/{engine}/{case_id}"
                if engine and multi_engine
                else f"executions/{execution_id}/{case_id}"
            )
            uploads: list[tuple[Path, str]] = []
            tz = case_dir / "trace.zip"
            if tz.exists():
                uploads.append((tz, f"{key_prefix}/trace.zip"))
            vid = case_dir / "case.webm"
            if vid.exists():
                uploads.append((vid, f"{key_prefix}/video.webm"))
            for shot in sorted(case_dir.glob("step_*.png")):
                uploads.append((shot, f"{key_prefix}/screenshots/{shot.name}"))
            uploaded = 0
            for local_path, key in uploads:
                try:
                    await store.put_file(local_path, key)
                    uploaded += 1
                except Exception as e:  # noqa: BLE001
                    try:
                        await db.integration_errors.insert_one({
                            "id": "ierr_" + uuid.uuid4().hex[:10],
                            "execution_id": execution_id,
                            "case_id": case_id,
                            "kind": "artifact_upload",
                            "key": key,
                            "error": str(e),
                            "created_at": _now_iso(),
                        })
                    except Exception:  # noqa: BLE001
                        pass
            if uploaded:
                await db.case_runs.update_one(
                    {"id": run_id},
                    {"$set": {"artifacts_in_store": True, "artifact_store_backend": store.backend}},
                )
    except Exception:  # noqa: BLE001
        # Never let an artifact upload fail the case run.
        pass
