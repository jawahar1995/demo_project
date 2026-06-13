"""Self-healing — semantic recovery, AI selector repair, full case regeneration."""
from __future__ import annotations

import os
from typing import Dict, Any, List, Optional

from runner.step_executor import _run_step, _SELECTOR_HEAL_SYSTEM
from browser_bootstrap import launch_chromium, is_headless
from utils.helpers import now_iso as _now_iso

async def _read_control(db, execution_id: str) -> str:
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0, "control": 1})
    return (e or {}).get("control", "running")



async def _attempt_semantic_recovery(
    browser,
    base_url: str,
    project: dict,
    case_node: dict,
    failed_step: dict,
    storage_state: Optional[dict] = None,
    bearer_headers: Optional[dict] = None,
) -> Optional[Dict[str, Any]]:
    """Try a deterministic semantic re-resolve for a failed step.

    Strategy:
      1. Open a fresh browser context and walk the case up to (but not
         including) the failed step. This puts the page in the same DOM
         state the original run reached.
      2. Take an a11y snapshot, infer a semantic target from the failed
         step (action + selector + description), and ask
         `semantic_locator` for a confident match.
      3. If a match is found, mutate the case's failed step in place to
         attach a `semantic_target` block. The next self-heal re-run
         picks it up via `_resolve_step_locator` and clicks the right
         element — no LLM tokens spent.

    Returns a dict describing the recovery on success (so the caller can
    log it on the case_run for analytics), or None if recovery wasn't
    possible.
    """
    from semantic_locator import (
        infer_target_from_failed_step,
        resolve_to_locator,
        snapshot_accessibility,
        find_matches,
        pick_best,
    )

    inferred = infer_target_from_failed_step(failed_step)
    if not inferred:
        return None

    failed_idx = int(failed_step.get("index", 0) or 0)
    steps_before = (case_node.get("steps") or [])[:failed_idx]

    context_kwargs: Dict[str, Any] = {}
    if storage_state:
        context_kwargs["storage_state"] = storage_state
    context = None
    page = None
    try:
        context = await browser.new_context(**context_kwargs)
        if bearer_headers:
            await context.set_extra_http_headers(bearer_headers)
        page = await context.new_page()
        # Replay everything that happened before the failure so the page
        # is at the same logical state. We use `_run_step` rather than
        # the higher-level `_run_case` so we don't double-record the
        # case_run; we silently swallow failures during replay because
        # we only need a "best effort" page state.
        for replay_step in steps_before:
            try:
                await _run_step(page, replay_step, base_url)
            except Exception:
                continue

        snap = await snapshot_accessibility(page)
        matches = find_matches(snap, inferred)
        best = pick_best(matches)
        if not best:
            return None

        # Mutate the failed step in place — append `semantic_target` so
        # the next attempt's `_resolve_step_locator` resolves via a11y
        # before falling back to CSS.
        case_steps = case_node.get("steps") or []
        if 0 <= failed_idx < len(case_steps):
            target = {
                "role": best.node.role,
                "name": best.node.name,
            }
            if inferred.get("intent"):
                target["intent"] = inferred["intent"]
            case_steps[failed_idx] = {
                **case_steps[failed_idx],
                "semantic_target": target,
            }
            case_node["steps"] = case_steps

        return {
            "via": "semantic_recovery",
            "target": {
                "role": best.node.role,
                "name": best.node.name,
            },
            "confidence": best.confidence,
            "reasons": best.reasons,
            "step_index": failed_idx,
            "inferred_target": inferred,
        }
    except Exception:
        return None
    finally:
        try:
            if page:
                await page.close()
        except Exception:
            pass
        try:
            if context:
                await context.close()
        except Exception:
            pass



async def _self_heal_failed_cases(db, execution_id: str, project: dict, plan: dict, override_url: Optional[str],
                                  storage_state: Optional[dict] = None, bearer_headers: Optional[dict] = None):
    from test_runner import _run_case
    """If self-healing is enabled, try to AI-rewrite + re-run failed cases (within retry budget).

    Recovery order (each per-case attempt):
      1. **Semantic re-resolve** — deterministic, no AI tokens. Catches
         the canonical "CSS class renamed but visible text + role
         unchanged" failure mode.
      2. **AI regen** — only if semantic recovery missed. Same prompt as
         before, with the failed step's full context.

    Most flakes we see in the wild are layer-1 hits, so this slashes
    self-heal latency + LLM spend without hurting recall.
    """
    from playwright.async_api import async_playwright
    from ai_case_editor import regenerate_case

    if not project.get("self_heal_enabled"):
        return
    budget = int(project.get("self_heal_retry_budget") or 1)
    if budget <= 0:
        return

    failed_runs = await db.case_runs.find(
        {"execution_id": execution_id, "status": "failed"}, {"_id": 0}
    ).to_list(50)
    if not failed_runs:
        return

    base_url = override_url or project.get("url") or ""

    async def _persist_plan():
        if plan.get("id"):
            await db.test_plans.update_one(
                {"id": plan["id"]},
                {"$set": {"modules": plan["modules"], "updated_at": _now_iso()}},
            )
        else:
            await db.test_plans.update_one(
                {"project_id": project["id"]},
                {"$set": {"modules": plan["modules"], "updated_at": _now_iso()}},
            )

    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"self_heal_status": "running", "self_heal_total": len(failed_runs)}},
    )

    healed = 0
    try:
        async with async_playwright() as p:
            browser = None
            try:
                browser = await launch_chromium(
                    p, headless=is_headless(), args=["--no-sandbox", "--disable-dev-shm-usage"]
                )
                for run in failed_runs:
                    case_id = run["case_id"]
                    case_node = _find_case(plan, case_id)
                    if not case_node:
                        continue
                    last_status = "failed"
                    semantic_recovered = False
                    for attempt in range(1, budget + 1):
                        # Build failure context from latest step_results
                        prior = await db.case_runs.find_one({"id": run["id"]}, {"_id": 0}) or run
                        failed_step = next(
                            (s for s in prior.get("step_results", []) if s.get("status") == "failed"),
                            None,
                        )

                        # --- Layer 1: deterministic semantic re-resolve ---
                        # On the first attempt only — once we've tried it
                        # and it didn't fix the run, retrying it is just
                        # waste. AI regen handles attempts 2+.
                        if attempt == 1 and failed_step and not semantic_recovered:
                            failed_idx = int(failed_step.get("index", 0) or 0)
                            old_step = None
                            case_steps = case_node.get("steps") or []
                            if 0 <= failed_idx < len(case_steps):
                                old_step = dict(case_steps[failed_idx])
                            recovery = await _attempt_semantic_recovery(
                                browser, base_url, project, case_node, failed_step,
                                storage_state=storage_state, bearer_headers=bearer_headers,
                            )
                            if recovery:
                                semantic_recovered = True
                                if old_step and 0 <= failed_idx < len(case_node.get("steps") or []):
                                    recovery["similar_steps_updated"] = _propagate_step_patch(
                                        plan,
                                        case_node.get("id"),
                                        old_step,
                                        case_node["steps"][failed_idx],
                                    )
                                # Persist the patched plan so re-runs of this case
                                # and matching sibling cases use the healed target.
                                await _persist_plan()
                                # Annotate the case_run so the UI can
                                # show "self-healed via semantic
                                # recovery" without confusing it with
                                # AI-driven regeneration.
                                await db.case_runs.update_one(
                                    {"id": run["id"]},
                                    {"$set": {"semantic_recovery": recovery}},
                                )
                                runtime_case = {
                                    "case_id": case_node["id"],
                                    "case_name": case_node.get("name", run["case_name"]),
                                    "module_name": run["module_name"],
                                    "group_name": run["group_name"],
                                    "priority": case_node.get("priority", run.get("priority", "medium")),
                                    "steps": case_node.get("steps", []),
                                }
                                await _run_case(
                                    db, execution_id, browser, base_url, runtime_case,
                                    attempt=attempt, project=project,
                                    storage_state=storage_state, bearer_headers=bearer_headers,
                                )
                                new_run = await db.case_runs.find_one({"id": run["id"]}, {"_id": 0})
                                last_status = (new_run or {}).get("status", "failed")
                                if last_status == "passed":
                                    healed += 1
                                    break
                                # Still failing — try AI-powered selector
                                # healing (cheaper than full case regen).
                                # The LLM suggests alternative selectors
                                # based on the visible page text and
                                # step description, and we patch them
                                # into the failed step in-place.
                                if attempt == 1:
                                    ai_selectors = await _attempt_ai_selector_heal(
                                        db, project, failed_step,
                                        execution_id=execution_id,
                                        case_id=case_id,
                                    )
                                    if ai_selectors:
                                        ca_steps = case_node.get("steps") or []
                                        fi = int(failed_step.get("index", 0) or 0)
                                        if 0 <= fi < len(ca_steps):
                                            old_step = dict(ca_steps[fi])
                                            step_to_patch = ca_steps[fi]
                                            for ai_sel in ai_selectors:
                                                step_to_patch = {
                                                    **step_to_patch,
                                                    **{k: v for k, v in step_to_patch.items() if k not in ("selector", "semantic_target")},
                                                }
                                            ca_steps[fi] = {
                                                **step_to_patch,
                                                "selector": ai_selectors[0],
                                                "_ai_heal_selectors": ai_selectors,
                                            }
                                            case_node["steps"] = ca_steps
                                            propagated = _propagate_step_patch(
                                                plan,
                                                case_node.get("id"),
                                                old_step,
                                                ca_steps[fi],
                                            )
                                            await _persist_plan()
                                            await db.case_runs.update_one(
                                                {"id": run["id"]},
                                                {"$set": {"ai_selector_heal": {
                                                    "selectors": ai_selectors,
                                                    "similar_steps_updated": propagated,
                                                }}},
                                            )
                                            runtime_case = {
                                                "case_id": case_node["id"],
                                                "case_name": case_node.get("name", run["case_name"]),
                                                "module_name": run["module_name"],
                                                "group_name": run["group_name"],
                                                "priority": case_node.get("priority", run.get("priority", "medium")),
                                                "steps": ca_steps,
                                            }
                                            await _run_case(
                                                db, execution_id, browser, base_url, runtime_case,
                                                attempt=attempt, project=project,
                                                storage_state=storage_state, bearer_headers=bearer_headers,
                                            )
                                            new_run = await db.case_runs.find_one({"id": run["id"]}, {"_id": 0})
                                            last_status = (new_run or {}).get("status", "failed")
                                            if last_status == "passed":
                                                healed += 1
                                                break
                                            # AI selectors didn't help —
                                            # re-fetch the failed step
                                            # from the fresh case_run for
                                            # the full regen below.
                                            prior2 = await db.case_runs.find_one({"id": run["id"]}, {"_id": 0}) or {}
                                            failed_step = next(
                                                (s for s in prior2.get("step_results", []) if s.get("status") == "failed"),
                                                failed_step,
                                            )

                        instruction = "Previous run FAILED. Rewrite the case so this failure is fixed. Keep intent the same."
                        if failed_step:
                            instruction += (
                                f" Failed at step {failed_step.get('index', 0) + 1} "
                                f"(action: {failed_step.get('action')}). "
                                f"Error: {(failed_step.get('error') or '')[:400]}."
                            )
                            ctx = failed_step.get("context") or {}
                            if ctx.get("url"):
                                instruction += f" Page URL: {ctx['url']}."
                            if ctx.get("visible_text"):
                                vt = ctx["visible_text"][:800]
                                instruction += (
                                    "\nVisible page text when it failed (use this"
                                    " to choose a selector that matches what the"
                                    " user actually sees):\n" + vt
                                )
                            if ctx.get("console"):
                                instruction += (
                                    "\nRecent browser console logs: "
                                    + " | ".join(
                                        str(x)[:120] for x in ctx["console"][-4:]
                                    )
                                )
                            if ctx.get("network"):
                                instruction += (
                                    "\nRecent failed network requests: "
                                    + " | ".join(
                                        str(x)[:120] for x in ctx["network"][-4:]
                                    )
                                )
                            tried = failed_step.get("tried_alternatives") or []
                            if tried:
                                instruction += (
                                    "\nSelectors already attempted (all failed): "
                                    + ", ".join(
                                        str(t.get("alt", ""))[:80] for t in tried[:5]
                                    )
                                )
                        # v1.1.0 — attach the failed step's screenshot so
                        # the regeneration runs on a vision model and sees
                        # the actual page state at failure time.
                        _shot = (
                            await load_failure_screenshot_bytes(
                                db,
                                execution_id,
                                case_id,
                                failed_step,
                                engine=run.get("engine"),
                            )
                            if failed_step else None
                        )
                        try:
                            regen = await regenerate_case(
                                db, project, case_node, instruction,
                                usage_tags={
                                    "project_id": project.get("id"),
                                    "case_id": case_node.get("id"),
                                    "execution_id": execution_id,
                                    "op": "self_heal",
                                },
                                screenshots=[_shot] if _shot else None,
                            )
                        except Exception as _ai_err:
                            # If the AI is unavailable, surface a clear note on
                            # the case_run so the user understands why self-heal
                            # never kicked in (instead of a silent skip).
                            try:
                                from llm_service import AIUnavailable as _AIU
                                if isinstance(_ai_err, _AIU):
                                    await db.case_runs.update_one(
                                        {"execution_id": execution_id, "case_id": case_id},
                                        {"$set": {
                                            "ai_unavailable": {
                                                "provider": _ai_err.provider,
                                                "model": _ai_err.model,
                                                "reason": _ai_err.reason,
                                                "hint": _ai_err.hint,
                                            }
                                        }},
                                    )
                            except Exception:
                                pass
                            break

                        # Persist regenerated steps into the plan (in-memory and DB)
                        old_steps = list(case_node.get("steps") or [])
                        new_steps = regen.get("steps") or case_node.get("steps", [])
                        case_node["steps"] = new_steps
                        if regen.get("name"):
                            case_node["name"] = regen["name"]
                        propagated = _propagate_case_regen(
                            plan,
                            case_node.get("id"),
                            old_steps,
                            new_steps,
                        )
                        await _persist_plan()
                        if propagated:
                            await db.case_runs.update_one(
                                {"id": run["id"]},
                                {"$set": {"ai_regen_similar_steps_updated": propagated}},
                            )

                        # Re-run case with new steps
                        runtime_case = {
                            "case_id": case_node["id"],
                            "case_name": case_node.get("name", run["case_name"]),
                            "module_name": run["module_name"],
                            "group_name": run["group_name"],
                            "priority": case_node.get("priority", run.get("priority", "medium")),
                            "steps": new_steps,
                        }
                        await _run_case(db, execution_id, browser, base_url, runtime_case, attempt=attempt, project=project,
                                        storage_state=storage_state, bearer_headers=bearer_headers)
                        new_run = await db.case_runs.find_one({"id": run["id"]}, {"_id": 0})
                        last_status = (new_run or {}).get("status", "failed")
                        if last_status == "passed":
                            healed += 1
                            break
                    # mark whether self-heal worked
                    await db.case_runs.update_one(
                        {"id": run["id"]},
                        {"$set": {"self_healed": last_status == "passed"}},
                    )
            finally:
                if browser:
                    try:
                        await browser.close()
                    except Exception:
                        pass
    except Exception as e:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {"self_heal_status": "errored", "self_heal_error": str(e)[:300]}},
        )
        return

    # Recompute aggregates
    runs = await db.case_runs.find({"execution_id": execution_id}, {"_id": 0}).to_list(10000)
    passed_n = sum(1 for r in runs if r["status"] == "passed")
    failed_n = sum(1 for r in runs if r["status"] == "failed")
    final = "passed" if failed_n == 0 else "failed"
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "status": final,
            "passed": passed_n,
            "failed": failed_n,
            "self_heal_status": "done",
            "self_heal_healed": healed,
        }},
    )



def _find_case(plan: dict, case_id: str):
    for m in plan.get("modules", []):
        for g in m.get("groups", []):
            for c in g.get("cases", []):
                if c.get("id") == case_id:
                    return c
    return None


def _step_match_key(step: dict) -> tuple:
    action = step.get("action")
    selector = step.get("selector")
    text = step.get("text")
    url = step.get("url")
    if selector:
        return (action, "selector", selector)
    if text:
        return (action, "text", text)
    if url:
        return (action, "url", url)
    return (action, "", "")


def _propagate_step_patch(plan: dict, source_case_id: str, before: dict, after: dict) -> int:
    """Apply a healed step to other cases with the same original step signature."""
    key = _step_match_key(before or {})
    if not key[0] or not key[2]:
        return 0
    changed = 0
    for module in plan.get("modules", []):
        for group in module.get("groups", []):
            for case in group.get("cases", []):
                if case.get("id") == source_case_id:
                    continue
                steps = case.get("steps") or []
                for idx, step in enumerate(steps):
                    if _step_match_key(step) == key:
                        steps[idx] = {**step, **after}
                        changed += 1
    return changed


def _propagate_case_regen(plan: dict, source_case_id: str, before_steps: list, after_steps: list) -> int:
    if not isinstance(before_steps, list) or not isinstance(after_steps, list):
        return 0
    changed = 0
    for idx, old_step in enumerate(before_steps):
        if idx >= len(after_steps):
            continue
        new_step = after_steps[idx]
        if old_step == new_step:
            continue
        changed += _propagate_step_patch(plan, source_case_id, old_step, new_step)
    return changed



def _failure_screenshot_name(failed_step: dict) -> Optional[str]:
    name = failed_step.get("screenshot")
    if not name and failed_step.get("index") is not None:
        name = f"step_{failed_step['index']}.png"
    if not name or "/" in str(name) or ".." in str(name):
        return None
    return str(name)


def _local_screenshot_candidates(
    execution_id: str,
    case_id: str,
    filename: str,
    engine: Optional[str] = None,
) -> list:
    from runner.artifacts import STORAGE
    candidates = [STORAGE / execution_id / case_id / filename]
    if engine:
        candidates.append(STORAGE / execution_id / engine / case_id / filename)
    else:
        try:
            from runner.engine_keys import VALID_ENGINES
            candidates.extend(
                STORAGE / execution_id / eng / case_id / filename
                for eng in VALID_ENGINES
            )
        except Exception:  # noqa: BLE001
            pass
    return candidates


def load_failure_screenshot(
    execution_id: str,
    case_id: str,
    failed_step: dict,
    *,
    engine: Optional[str] = None,
) -> Optional[bytes]:
    """Best-effort sync loader for local screenshots."""
    try:
        name = _failure_screenshot_name(failed_step)
        if not name:
            return None
        for p in _local_screenshot_candidates(execution_id, case_id, name, engine):
            if p.exists() and p.stat().st_size < 3_000_000:
                return p.read_bytes()
    except Exception:  # noqa: BLE001
        pass
    return None


async def load_failure_screenshot_bytes(
    db,
    execution_id: str,
    case_id: str,
    failed_step: dict,
    *,
    engine: Optional[str] = None,
) -> Optional[bytes]:
    """Load a failed-step screenshot from local disk, Mongo mirror, or store."""
    name = _failure_screenshot_name(failed_step)
    if not name:
        return None

    local = load_failure_screenshot(execution_id, case_id, failed_step, engine=engine)
    if local:
        return local

    try:
        blob = await db.artifact_blobs.find_one(
            {"_id": f"{execution_id}/{case_id}/{name}"},
            {"_id": 0, "data": 1},
        )
        data = (blob or {}).get("data")
        if data and len(data) <= 3_000_000:
            return bytes(data)
    except Exception:  # noqa: BLE001
        pass

    try:
        from artifacts.store import get_store, LocalDiskStore
        store = get_store()
        if isinstance(store, LocalDiskStore):
            return None
        keys = [f"executions/{execution_id}/{case_id}/screenshots/{name}"]
        if engine:
            keys.insert(0, f"executions/{execution_id}/{engine}/{case_id}/screenshots/{name}")
        else:
            from runner.engine_keys import VALID_ENGINES
            keys.extend(
                f"executions/{execution_id}/{eng}/{case_id}/screenshots/{name}"
                for eng in VALID_ENGINES
            )
        for key in keys:
            try:
                if await store.exists(key):
                    data = await store.get(key)
                    if data and len(data) <= 3_000_000:
                        return data
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return None


async def _attempt_ai_selector_heal(
    db,
    project: dict,
    failed_step: dict,
    execution_id: Optional[str] = None,
    case_id: Optional[str] = None,
) -> Optional[list[str]]:
    """Ask the LLM for alternative selectors for a failed step.

    v1.1.0 — when the failed step has a screenshot on local storage,
    it rides along and the call is routed to a vision-capable model
    (Settings → AI → vision model), so the AI picks selectors for what
    is actually rendered, not just the text dump.

    Returns a list of selector strings to try, or None if the LLM is
    unavailable or can't help.
    """
    from llm_service import llm_complete, extract_json

    action = failed_step.get("action") or "click"
    description = failed_step.get("description") or ""
    error = (failed_step.get("error") or "")[:300]
    tried = failed_step.get("tried_alternatives") or []
    tried_str = ", ".join(
        str(t.get("alt", ""))[:80] for t in (tried or [])[:5]
    )
    ctx = failed_step.get("context") or {}
    visible = (ctx.get("visible_text") or "")[:1000]
    url = ctx.get("url") or ""

    screenshot = None
    if execution_id and case_id:
        screenshot = await load_failure_screenshot_bytes(
            db,
            execution_id,
            case_id,
            failed_step,
            engine=failed_step.get("engine"),
        )

    user_prompt = (
        f"Action: {action}\n"
        + (f"Description: {description}\n" if description else "")
        + f"Failed selector(s): {tried_str or 'unknown'}\n"
        + f"Error: {error}\n"
        + (f"Page URL when failed: {url}\n" if url else "")
        + (f"Visible page text near failure:\n{visible}\n" if visible else "")
        + (
            "A screenshot of the page at failure time is attached — "
            "use what is VISUALLY present to pick selectors.\n"
            if screenshot else ""
        )
        + "Suggest up to 5 alternative selectors."
    )
    if len(user_prompt) > 3000:
        user_prompt = user_prompt[:2900] + "\n... (trimmed)"

    try:
        raw = await llm_complete(
            db,
            system_prompt=_SELECTOR_HEAL_SYSTEM,
            user_prompt=user_prompt,
            json_mode=True,
            images=[screenshot] if screenshot else None,
        )
        result = extract_json(raw)
        selectors = result.get("selectors") or []
        return [s for s in selectors[:5] if isinstance(s, str) and s.strip()]
    except Exception:
        return None


