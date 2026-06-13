"""Execution start route."""
from fastapi import APIRouter, HTTPException, Request, Header, BackgroundTasks
from typing import Optional
import asyncio

from routes.dependencies import get_db
from models.schemas import ExecutionStart
from utils.helpers import now_iso, new_id, _resolve_plan

router = APIRouter()

@router.post("/projects/{project_id}/execute")
async def start_execution(
    project_id: str,
    request: Request,
    background: BackgroundTasks,
    body: Optional[ExecutionStart] = None,
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    from audit import audit
    from test_runner import execute_test_plan
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines
    db = get_db()
    require_csrf_if_cookie_auth(request)
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role to run executions (you are {role})")
    plan_id = body.plan_id if body else None
    plan = await _resolve_plan(project_id, plan_id)
    if not plan or not plan.get("modules"):
        raise HTTPException(400, "No test plan with cases. Generate or select a plan first.")

    selected_plan = plan
    case_total = sum(
        len(g.get("cases", []))
        for m in selected_plan.get("modules", [])
        for g in m.get("groups", [])
    )
    if case_total == 0:
        raise HTTPException(400, "Selection produced no test cases.")

    requested_parallelism = (body.parallelism if body else None)
    try:
        requested_engines = normalize_engines(
            (body.browser_engines if body else None),
            project_default=(project.get("browser_engine") or "chromium"),
        )
    except ValueError as ve:
        raise HTTPException(400, str(ve))

    # v1.1.0 — per-execution environment + credential role. Validate
    # the env belongs to this project up-front so a typo'd id fails the
    # request instead of silently running against the Default env.
    env_id = (body.env_id or "").strip() if body and body.env_id else None
    env_name = None
    if env_id:
        env = await db.environments.find_one(
            {"id": env_id, "project_id": project_id}, {"_id": 0, "name": 1},
        )
        if not env:
            raise HTTPException(404, "Environment not found on this project")
        env_name = env.get("name")

    exec_id = new_id("exec_")
    doc = {
        "id": exec_id,
        "project_id": project_id,
        "project_name": project["name"],
        "plan_id": plan["id"],
        "plan_name": plan.get("name", "Default"),
        "env_id": env_id,
        "env_name": env_name or "Default",
        "credential_role": ((body.credential_role or "").strip().lower() or None) if body else None,
        "status": "queued",
        "control": "running",
        "total_cases": case_total * len(requested_engines),
        "completed_cases": 0,
        "passed": 0,
        "failed": 0,
        "started_at": now_iso(),
        "finished_at": None,
        "selection": {
            "case_ids": (body.case_ids or []) if body else [],
            "group_ids": (body.group_ids or []) if body else [],
            "module_ids": (body.module_ids or []) if body else [],
        },
        "triggered_by": (x_user_id or "").strip() or None,
        "requested_parallelism": requested_parallelism,
        "requested_engines": requested_engines,
        "device": (body.device or "").strip() or None,
    }
    await db.executions.insert_one(doc)
    try:
        await enqueue_execution(
            db, execution_id=exec_id, project_id=project_id,
            plan_id=selected_plan.get("id"),
            parallelism=requested_parallelism,
            requested_engines=requested_engines,
        )
    except Exception:
        asyncio.create_task(execute_test_plan(
            db, exec_id, project, selected_plan,
            parallelism=requested_parallelism,
            requested_engines=requested_engines,
            device=(body.device or "").strip() or None,
        ))
    doc.pop("_id", None)
    return doc
