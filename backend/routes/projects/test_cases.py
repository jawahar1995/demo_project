"""Test case routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Optional
import asyncio

from routes.dependencies import get_db
from models.schemas import TestCasePatch, TestCaseRegenerate, TestCaseApply
from utils.helpers import now_iso, new_id, _resolve_plan

router = APIRouter()


async def _require_project(request: Request, db, project_id: str, min_role: str):
    """Phase 9.1.5 — single resolver helper.
    Loads project + caller role, enforces minimum role, returns project."""
    from rbac import resolve_project_for_user, _role_at_least
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")
    return project


@router.patch("/projects/{project_id}/test-cases/{case_id}")
async def patch_test_case(project_id: str, case_id: str, patch: TestCasePatch, request: Request):
    db = get_db()
    await _require_project(request, db, project_id, "editor")
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    for plan in plans:
        modified = False
        for m in plan.get("modules", []):
            for g in m.get("groups", []):
                for c in g.get("cases", []):
                    if c["id"] == case_id:
                        upd = {k: v for k, v in patch.model_dump().items() if v is not None}
                        c.update(upd)
                        modified = True
        if modified:
            await db.test_plans.update_one(
                {"id": plan["id"]},
                {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
            )
            return plan
    raise HTTPException(404, "Case not found")


@router.delete("/projects/{project_id}/test-cases/{case_id}")
async def delete_test_case(project_id: str, case_id: str, request: Request):
    db = get_db()
    await _require_project(request, db, project_id, "editor")
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    for plan in plans:
        before_count = sum(
            len(g.get("cases", []))
            for m in plan.get("modules", [])
            for g in m.get("groups", [])
        )
        for m in plan.get("modules", []):
            for g in m.get("groups", []):
                g["cases"] = [c for c in g.get("cases", []) if c["id"] != case_id]
        after_count = sum(
            len(g.get("cases", []))
            for m in plan.get("modules", [])
            for g in m.get("groups", [])
        )
        if after_count != before_count:
            await db.test_plans.update_one(
                {"id": plan["id"]},
                {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
            )
            return {"ok": True}
    return {"ok": True}


@router.post("/projects/{project_id}/test-cases/{case_id}/run")
async def run_single_case(project_id: str, case_id: str, request: Request):
    from test_runner import execute_test_plan
    db = get_db()
    project = await _require_project(request, db, project_id, "editor")
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    target_module = target_group = target_case = None
    target_plan = None
    for plan in plans:
        for m in plan.get("modules", []):
            for g in m.get("groups", []):
                for c in g.get("cases", []):
                    if c["id"] == case_id:
                        target_plan, target_module, target_group, target_case = plan, m, g, c
                        break
        if target_case:
            break
    if not target_case:
        raise HTTPException(404, "Case not found")

    sub_plan = {
        "modules": [
            {
                "id": target_module["id"],
                "name": target_module["name"],
                "groups": [
                    {
                        "id": target_group["id"],
                        "name": target_group["name"],
                        "cases": [target_case],
                    }
                ],
            }
        ]
    }

    exec_id = new_id("exec_")
    doc = {
        "id": exec_id,
        "project_id": project_id,
        "project_name": project["name"],
        "plan_id": target_plan["id"] if target_plan else None,
        "plan_name": (target_plan or {}).get("name", "Default"),
        "status": "queued",
        "control": "running",
        "total_cases": 1,
        "completed_cases": 0,
        "passed": 0,
        "failed": 0,
        "started_at": now_iso(),
        "finished_at": None,
        "trigger": "single_case",
        "single_case_id": case_id,
    }
    await db.executions.insert_one(doc)
    asyncio.create_task(execute_test_plan(db, exec_id, project, sub_plan))
    doc.pop("_id", None)
    return doc


@router.post("/projects/{project_id}/test-cases/{case_id}/regenerate")
async def regenerate_case_route(project_id: str, case_id: str, body: TestCaseRegenerate, request: Request):
    from llm_service import AIUnavailable
    from ai_case_editor import regenerate_case
    db = get_db()
    project = await _require_project(request, db, project_id, "editor")
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, found_case = None, None
    for p in plans:
        for m in p.get("modules", []):
            for g in m.get("groups", []):
                for c in g.get("cases", []):
                    if c.get("id") == case_id:
                        plan, found_case = p, c
                        break
        if found_case:
            break
    if not plan or not found_case:
        raise HTTPException(404, "Case not found")

    instruction = (body.instruction or "").strip()
    fc = body.failure_context or {}
    if fc:
        ctx_lines = ["", "Previous run FAILED with this context:"]
        if fc.get("failed_step_index") is not None:
            ctx_lines.append(f"- Failed at step #{fc['failed_step_index'] + 1}")
        if fc.get("failed_action"):
            ctx_lines.append(f"- Action: {fc['failed_action']}")
        if fc.get("failed_selector"):
            ctx_lines.append(f"- Selector that was used: {fc['failed_selector']}")
        if fc.get("failed_params"):
            ctx_lines.append(f"- Params: {fc['failed_params']}")
        if fc.get("error_message"):
            ctx_lines.append(f"- Error: {fc['error_message']}")
        if fc.get("tried_alternatives"):
            ctx_lines.append("- Selector alternatives already tried (all failed):")
            for t in (fc["tried_alternatives"] or [])[:6]:
                ctx_lines.append(
                    f"    · {t.get('alt','')} — {(t.get('error') or '')[:120]}"
                )
        if fc.get("page_url"):
            ctx_lines.append(f"- Page URL when failure happened: {fc['page_url']}")
        if fc.get("page_title"):
            ctx_lines.append(f"- Page title: {fc['page_title']}")
        if fc.get("visible_text"):
            vt = str(fc["visible_text"])[:1200]
            ctx_lines.append(
                "- Visible text on the page RIGHT NOW (use this to pick a selector"
                " that actually matches what the user sees):"
            )
            ctx_lines.append("  " + vt.replace("\n", "\n  "))
        if fc.get("console_logs"):
            ctx_lines.append("- Recent browser console logs:")
            for c in (fc["console_logs"] or [])[-6:]:
                ctx_lines.append(f"    · {str(c)[:200]}")
        if fc.get("network_failures"):
            ctx_lines.append("- Recent failed / 4xx-5xx network requests:")
            for n in (fc["network_failures"] or [])[-6:]:
                ctx_lines.append(f"    · {str(n)[:200]}")
        ctx_lines.append(
            "Rewrite the case to fix this failure. Prefer a selector that you"
            " can verify against the Visible text above. If the failure looks"
            " like a backend/network error (4xx/5xx) rather than a UI issue,"
            " do NOT change selectors — instead add the appropriate wait_for"
            " or clarify the assertion. Keep the case intent the same."
        )
        instruction = (instruction + "\n" + "\n".join(ctx_lines)).strip()

    # Vision-grounded fix: attach the failed step screenshot from the
    # exact run the UI is showing when possible. Fall back to the most
    # recent failed run for older clients.
    screenshots = None
    if fc:
        try:
            from runner.self_heal import load_failure_screenshot_bytes
            run_query = {"case_id": case_id, "status": "failed"}
            if fc.get("case_run_id"):
                run_query = {"id": fc["case_run_id"], "case_id": case_id}
            elif fc.get("execution_id"):
                run_query["execution_id"] = fc["execution_id"]
            last_run = await db.case_runs.find_one(
                run_query,
                {"_id": 0, "id": 1, "execution_id": 1, "case_id": 1, "engine": 1, "step_results": 1},
                sort=[("started_at", -1)],
            )
            if last_run:
                wanted_index = fc.get("failed_step_index")
                failed_step = next(
                    (s for s in (last_run.get("step_results") or [])
                     if s.get("status") == "failed"
                     and (wanted_index is None or s.get("index") == wanted_index)),
                    None,
                )
                if not failed_step:
                    failed_step = next(
                        (s for s in (last_run.get("step_results") or [])
                         if s.get("status") == "failed"),
                        None,
                    )
                if failed_step:
                    shot = await load_failure_screenshot_bytes(
                        db,
                        last_run["execution_id"],
                        last_run["case_id"],
                        failed_step,
                        engine=last_run.get("engine") or fc.get("engine"),
                    )
                    if shot:
                        screenshots = [shot]
        except Exception:
            screenshots = None

    try:
        regen = await regenerate_case(
            db, project, found_case, instruction, screenshots=screenshots,
        )
    except AIUnavailable:
        raise
    except Exception as e:
        raise HTTPException(500, f"AI edit failed: {e}")

    if body.dry_run:
        # Surface `root_cause` to the UI when present so the
        # Fix-with-AI panel can render the "Root cause" section
        # (Chunk C1). May be null/missing — UI hides the section.
        rc = regen.get("root_cause")
        if isinstance(rc, str):
            rc = rc.strip()[:240] or None
        else:
            rc = None
        return {
            "dry_run": True,
            "case_id": case_id,
            "proposed": {
                "name": regen.get("name") or found_case.get("name"),
                "description": regen.get("description") or found_case.get("description", ""),
                "priority": regen.get("priority") or found_case.get("priority", "medium"),
                "steps": regen.get("steps") or found_case.get("steps", []),
                "root_cause": rc,
            },
        }

    for m in plan["modules"]:
        for g in m["groups"]:
            for c in g["cases"]:
                if c["id"] == case_id:
                    if regen.get("name"):
                        c["name"] = regen["name"]
                    if regen.get("description") is not None:
                        c["description"] = regen["description"]
                    if regen.get("priority"):
                        c["priority"] = regen["priority"]
                    if regen.get("steps"):
                        c["steps"] = regen["steps"]
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return plan


@router.post("/projects/{project_id}/test-cases/{case_id}/apply")
async def apply_case_changes(project_id: str, case_id: str, body: TestCaseApply, request: Request):
    db = get_db()
    await _require_project(request, db, project_id, "editor")
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, found_case = None, None
    for p in plans:
        for m in p.get("modules", []):
            for g in m.get("groups", []):
                for c in g.get("cases", []):
                    if c.get("id") == case_id:
                        plan, found_case = p, c
                        break
        if found_case:
            break
    if not plan or not found_case:
        raise HTTPException(404, "Case not found")

    for m in plan["modules"]:
        for g in m["groups"]:
            for c in g["cases"]:
                if c["id"] == case_id:
                    if body.name:
                        c["name"] = body.name
                    if body.description is not None:
                        c["description"] = body.description
                    if body.priority:
                        c["priority"] = body.priority
                    if body.steps:
                        c["steps"] = body.steps
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return plan
