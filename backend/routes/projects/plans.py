"""Plan routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Any, Dict, List, Optional
import copy as _copy
from pydantic import BaseModel, Field

from routes.dependencies import get_db
from utils.helpers import now_iso, new_id, _resolve_plan, _ensure_default_plan
from utils.mongo_serialize import serialize_mongo

router = APIRouter()


class GeneratePlanContinueIn(BaseModel):
    areas: List[Dict[str, Any]] = Field(default_factory=list)

@router.get("/projects/{project_id}/plan")
async def get_active_plan(project_id: str, request: Request, plan_id: Optional[str] = None):
    """Phase 7.3 — Bug #8 closure (see prior comment). Phase 9.1 — wraps
    with org membership check so cross-org users can't read another
    org's active plan by knowing/guessing the project_id."""
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    plan = await _resolve_plan(project_id, plan_id)
    if plan:
        return serialize_mongo(plan)
    return serialize_mongo(await _ensure_default_plan(project_id))


@router.post("/projects/{project_id}/generate-plan")
async def generate_plan_route(
    project_id: str,
    request: Request,
    plan_id: Optional[str] = None,
    with_smoke: bool = True,
    mode: str = "replace",
    instruction: Optional[str] = None,
):
    from llm_service import AIUnavailable
    from progress_tracker import progress
    from plan_orchestrator import orchestrate_plan_generation
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    if mode not in ("replace", "append"):
        raise HTTPException(400, "mode must be 'replace' or 'append'")
    target = await _resolve_plan(project_id, plan_id) or await _ensure_default_plan(project_id)
    try:
        async with progress(db, project_id, kind="generate") as track:
            plan_json = await orchestrate_plan_generation(
                db,
                project,
                existing_plan=target if mode == "append" else None,
                instruction=instruction,
                progress_tracker=track,
            )
    except AIUnavailable:
        raise
    except Exception as e:
        raise HTTPException(500, f"AI generation failed: {e}")

    if isinstance(plan_json, dict) and plan_json.get("_awaiting_review"):
        return plan_json

    new_modules = plan_json.get("modules", [])
    for m in new_modules:
        m.setdefault("id", new_id("mod_"))
        for g in m.get("groups", []):
            g.setdefault("id", new_id("grp_"))
            for c in g.get("cases", []):
                c.setdefault("id", new_id("case_"))

    if mode == "append":
        existing_modules = target.get("modules", []) or []
        existing_by_name = {m.get("name", "").lower(): m for m in existing_modules}
        for nm in new_modules:
            key = nm.get("name", "").lower()
            if key in existing_by_name:
                existing_by_name[key].setdefault("groups", []).extend(
                    nm.get("groups", []) or []
                )
            else:
                existing_modules.append(nm)
        final_modules = existing_modules
    else:
        final_modules = new_modules

    await db.test_plans.update_one(
        {"id": target["id"]},
        {"$set": {
            "modules": final_modules,
            "ai_generated": True,
            "updated_at": now_iso(),
        }},
    )
    saved = await db.test_plans.find_one({"id": target["id"]}, {"_id": 0})

    smoke_info = None
    if with_smoke:
        existing = await db.test_plans.find_one(
            {"project_id": project_id, "name": "Smoke", "auto_generated": True},
            {"_id": 0},
        )
        if existing:
            smoke_info = {
                "id": existing["id"],
                "name": existing["name"],
                "case_count": sum(
                    len(g.get("cases", []))
                    for m in existing.get("modules", [])
                    for g in m.get("groups", [])
                ),
                "already_existed": True,
            }
        else:
            smoke_created = await _build_smoke_plan_from(
                project_id, saved.get("modules", []), saved.get("name", "Default")
            )
            if smoke_created:
                smoke_info = {
                    "id": smoke_created["id"],
                    "name": smoke_created["name"],
                    "case_count": sum(
                        len(g.get("cases", []))
                        for m in smoke_created.get("modules", [])
                        for g in m.get("groups", [])
                    ),
                    "already_existed": False,
                }
            else:
                smoke_info = {"already_existed": False, "skipped_reason": "no_high_priority_cases"}
    saved["smoke_plan"] = smoke_info
    return saved


@router.post("/projects/{project_id}/generate-plan/continue")
async def generate_plan_continue_route(
    project_id: str,
    body: GeneratePlanContinueIn,
    request: Request,
    plan_id: Optional[str] = None,
    with_smoke: bool = True,
):
    from progress_tracker import PHASES, ProgressTracker
    from plan_orchestrator import resume_cases_phase
    from rbac import resolve_project_for_user, _role_at_least

    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden â€” requires editor role (you are {role})")
    if not body.areas:
        raise HTTPException(400, "areas is required")

    target = await _resolve_plan(project_id, plan_id) or await _ensure_default_plan(project_id)
    track = ProgressTracker(db, project_id, "generate", PHASES["generate"])
    try:
        plan_json = await resume_cases_phase(
            db,
            project,
            body.areas,
            progress_tracker=track,
        )
    except Exception as e:
        await track._finish(error=str(e))
        raise HTTPException(500, f"AI generation resume failed: {e}")

    new_modules = plan_json.get("modules", [])
    for m in new_modules:
        m.setdefault("id", new_id("mod_"))
        for g in m.get("groups", []):
            g.setdefault("id", new_id("grp_"))
            for c in g.get("cases", []):
                c.setdefault("id", new_id("case_"))

    await db.test_plans.update_one(
        {"id": target["id"]},
        {"$set": {
            "modules": new_modules,
            "ai_generated": True,
            "updated_at": now_iso(),
        }},
    )
    saved = await db.test_plans.find_one({"id": target["id"]}, {"_id": 0})

    smoke_info = None
    if with_smoke:
        existing = await db.test_plans.find_one(
            {"project_id": project_id, "name": "Smoke", "auto_generated": True},
            {"_id": 0},
        )
        if existing:
            smoke_info = {
                "id": existing["id"],
                "name": existing["name"],
                "case_count": sum(
                    len(g.get("cases", []))
                    for m in existing.get("modules", [])
                    for g in m.get("groups", [])
                ),
                "already_existed": True,
            }
        else:
            smoke_created = await _build_smoke_plan_from(
                project_id, saved.get("modules", []), saved.get("name", "Default")
            )
            if smoke_created:
                smoke_info = {
                    "id": smoke_created["id"],
                    "name": smoke_created["name"],
                    "case_count": sum(
                        len(g.get("cases", []))
                        for m in smoke_created.get("modules", [])
                        for g in m.get("groups", [])
                    ),
                    "already_existed": False,
                }
            else:
                smoke_info = {"already_existed": False, "skipped_reason": "no_high_priority_cases"}
    saved["smoke_plan"] = smoke_info
    await track._finish()
    return saved


async def _build_smoke_plan_from(project_id: str, source_modules: list, source_name: str) -> Optional[dict]:
    db = get_db()
    smoke_modules = []
    for m in source_modules:
        kept_groups = []
        for g in m.get("groups", []):
            kept = []
            for c in g.get("cases", []):
                pri = (c.get("priority") or "").lower()
                typ = (c.get("type") or "").lower()
                if pri == "high" and typ in ("smoke", "e2e", ""):
                    kept.append(c)
            if kept:
                kept_groups.append({**g, "cases": kept})
        if kept_groups:
            smoke_modules.append({**m, "groups": kept_groups})

    if not smoke_modules:
        for m in source_modules:
            kept_groups = []
            for g in m.get("groups", []):
                kept = [c for c in g.get("cases", []) if (c.get("priority") or "").lower() == "high"]
                if kept:
                    kept_groups.append({**g, "cases": kept})
            if kept_groups:
                smoke_modules.append({**m, "groups": kept_groups})

    if not smoke_modules:
        return None

    cloned = _copy.deepcopy(smoke_modules)
    for m in cloned:
        m["id"] = new_id("mod_")
        for g in m.get("groups", []):
            g["id"] = new_id("grp_")
            for c in g.get("cases", []):
                c["id"] = new_id("case_")

    plan_id = new_id("plan_")
    doc = {
        "id": plan_id,
        "project_id": project_id,
        "name": "Smoke",
        "description": f"Auto-curated smoke subset of \"{source_name}\" (priority=high).",
        "modules": cloned,
        "ai_generated": True,
        "auto_generated": True,
        "source_plan_name": source_name,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.test_plans.insert_one(doc)
    doc.pop("_id", None)
    return doc
