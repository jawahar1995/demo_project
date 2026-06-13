"""Plan management routes."""
from fastapi import APIRouter, HTTPException, BackgroundTasks, Request
from fastapi.responses import Response
from typing import List, Optional
import copy
from pydantic import BaseModel, Field

from routes.dependencies import get_db
from models.schemas import PlanCreate, PlanUpdate, ApplyCaptureSuggestionsIn
from utils.helpers import now_iso, new_id, _export_filename

router = APIRouter()


@router.get("/plans/{plan_id}/export")
async def export_plan(plan_id: str, request: Request, fmt: str = "csv"):
    """Export a test plan as CSV, XLSX, Markdown (manual test script), or JSON.
    fmt = csv | xlsx | md | json. Phase 9.1: verifies the caller has
    membership in the plan's project's org before exporting."""
    from exports_service import plan_to_csv, plan_to_xlsx, plan_to_markdown, plan_to_json_script
    from rbac import resolve_project_for_user
    db = get_db()
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    project, _role = await resolve_project_for_user(request, db, plan["project_id"])
    if fmt not in ("csv", "xlsx", "md", "json"):
        raise HTTPException(400, "fmt must be csv, xlsx, md, or json")
    fname = _export_filename(
        f"plan_{project.get('name','')}_{plan.get('name','')}", fmt
    )
    if fmt == "csv":
        data = plan_to_csv(plan, project)
        return Response(
            content=data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    if fmt == "xlsx":
        data = plan_to_xlsx(plan, project)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    if fmt == "md":
        data = plan_to_markdown(plan, project)
        return Response(
            content=data,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    data = plan_to_json_script(plan, project)
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/plans/{plan_id}/lint")
async def lint_plan_endpoint(plan_id: str, request: Request):
    """Report on cross-case linkage health. Read-only."""
    from plan_linter import lint_plan
    from rbac import resolve_project_for_user
    db = get_db()
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    await resolve_project_for_user(request, db, plan["project_id"])
    return lint_plan(plan)


@router.post("/plans/{plan_id}/auto-fix-linkage")
async def auto_fix_plan_linkage(plan_id: str, request: Request):
    """One-click repair of shared_vars + produces/consumes/depends_on on an
    existing plan. Rewrites hardcoded test emails/passwords to shared-var
    references, auto-declares missing vars, links sign-in → sign-up, links
    post-auth cases → sign-in. Returns the new lint report so the UI can
    confirm the fix worked."""
    from plan_linter import auto_fix_plan, lint_plan
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    _, role = await resolve_project_for_user(request, db, plan["project_id"])
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    fixed, diff = auto_fix_plan(plan)
    fixed["updated_at"] = now_iso()
    await db.test_plans.update_one({"id": plan_id}, {"$set": fixed})
    return {"diff": diff, "lint": lint_plan(fixed)}


@router.post("/plans/{plan_id}/suggest-captures")
async def suggest_captures_endpoint(
    plan_id: str,
    request: Request,
    use_ai: bool = True,
):
    """Phase 2.5 — return AI-assisted + heuristic capture suggestions for
    the plan. Each suggestion includes the producer/consumer pair, the
    proposed capture step (source + params), and the consumer rewrite."""
    from capture_suggestor import suggest_captures
    from rbac import resolve_project_for_user
    db = get_db()
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    project, _role = await resolve_project_for_user(request, db, plan.get("project_id"))
    return await suggest_captures(db, project, plan, use_ai=use_ai)


@router.post("/plans/{plan_id}/apply-capture-suggestions")
async def apply_capture_suggestions_endpoint(
    plan_id: str,
    body: ApplyCaptureSuggestionsIn,
    request: Request,
):
    """Apply one or more capture suggestions to the plan. Each suggestion
    appends a capture step on the producer, declares the var on
    `shared_vars`, wires `produces` / `consumes` / `depends_on`, and
    rewrites the consumer's hardcoded value to `{{shared.<name>}}`.
    Returns the updated plan + a per-suggestion diff log."""
    from capture_suggestor import apply_suggestion_to_plan
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not plan:
        raise HTTPException(404, "Plan not found")
    _, role = await resolve_project_for_user(request, db, plan["project_id"])
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    diffs = []
    current = plan
    for s in body.suggestions or []:
        out = apply_suggestion_to_plan(current, s)
        current = out["plan"]
        diffs.append(out["diff"])
    current["updated_at"] = now_iso()
    await db.test_plans.update_one({"id": plan_id}, {"$set": current})
    return {"plan": current, "diffs": diffs, "applied": len(diffs)}


@router.get("/projects/{project_id}/plans")
async def list_plans(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).sort("created_at", 1).to_list(50)
    project = await db.projects.find_one({"id": project_id}, {"_id": 0, "active_plan_id": 1}) or {}
    active_id = project.get("active_plan_id")
    out = []
    for p in plans:
        case_count = sum(
            len(g.get("cases", []))
            for m in p.get("modules", [])
            for g in m.get("groups", [])
        )
        out.append({
            "id": p.get("id"),
            "name": p.get("name", "Default"),
            "description": p.get("description", ""),
            "case_count": case_count,
            "module_count": len(p.get("modules", [])),
            "is_active": p.get("id") == active_id,
            "ai_generated": p.get("ai_generated", False),
            "updated_at": p.get("updated_at"),
            "created_at": p.get("created_at"),
        })
    return out


@router.post("/projects/{project_id}/plans")
async def create_plan(project_id: str, body: PlanCreate, background: BackgroundTasks, request: Request):
    from ai_service import generate_test_plan
    # Phase-4 carve-out (bug #7): AIUnavailable lives in llm_service, not
    # ai_service. The import was failing the whole route with ImportError.
    from llm_service import AIUnavailable
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    plan_id = new_id("plan_")
    doc = {
        "id": plan_id,
        "project_id": project_id,
        "name": body.name,
        "description": body.description or "",
        "modules": [],
        "ai_generated": False,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    if body.ai_generate:
        try:
            plan_json = await generate_test_plan(db, project)
            for m in plan_json.get("modules", []):
                m.setdefault("id", new_id("mod_"))
                for g in m.get("groups", []):
                    g.setdefault("id", new_id("grp_"))
                    for c in g.get("cases", []):
                        c.setdefault("id", new_id("case_"))
            doc["modules"] = plan_json.get("modules", [])
            doc["ai_generated"] = True
        except AIUnavailable:
            raise
        except Exception as e:
            raise HTTPException(500, f"AI generation failed: {e}")
    await db.test_plans.insert_one(doc)
    # First plan auto-becomes active
    existing_active = (await db.projects.find_one({"id": project_id}, {"_id": 0, "active_plan_id": 1}) or {}).get("active_plan_id")
    if not existing_active:
        await db.projects.update_one({"id": project_id}, {"$set": {"active_plan_id": plan_id}})
    doc.pop("_id", None)
    return doc


@router.get("/plans/{plan_id}")
async def get_plan_by_id(plan_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    p = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Plan not found")
    await resolve_project_for_user(request, db, p["project_id"])
    return p


async def _resolve_plan_access(request: Request, db, plan_id: str, min_role: str):
    """Phase 9.1.5 — load plan, then check membership on its project."""
    from rbac import resolve_project_for_user, _role_at_least
    p = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Plan not found")
    _, role = await resolve_project_for_user(request, db, p["project_id"])
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")
    return p


@router.patch("/plans/{plan_id}")
async def update_plan(plan_id: str, body: PlanUpdate, request: Request):
    db = get_db()
    await _resolve_plan_access(request, db, plan_id, "editor")
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if upd:
        upd["updated_at"] = now_iso()
        await db.test_plans.update_one({"id": plan_id}, {"$set": upd})
    return await db.test_plans.find_one({"id": plan_id}, {"_id": 0})


@router.post("/plans/{plan_id}/activate")
async def activate_plan(plan_id: str, request: Request):
    db = get_db()
    p = await _resolve_plan_access(request, db, plan_id, "editor")
    await db.projects.update_one({"id": p["project_id"]}, {"$set": {"active_plan_id": plan_id}})
    return {"ok": True, "active_plan_id": plan_id}


@router.post("/plans/{plan_id}/clone")
async def clone_plan(plan_id: str, body: PlanCreate, request: Request):
    db = get_db()
    src = await _resolve_plan_access(request, db, plan_id, "editor")
    new_plan_id = new_id("plan_")
    modules = copy.deepcopy(src.get("modules", []))

    # Optional partial clone: only include the requested groups / cases.
    wanted_groups = set(body.group_ids or [])
    wanted_cases = set(body.case_ids or [])
    if wanted_groups or wanted_cases:
        filtered = []
        for m in modules:
            kept_groups = []
            for g in m.get("groups", []):
                take_whole_group = g["id"] in wanted_groups
                if take_whole_group:
                    kept_groups.append(g)
                    continue
                kept_cases = [c for c in g.get("cases", []) if c["id"] in wanted_cases]
                if kept_cases:
                    new_g = {**g, "cases": kept_cases}
                    kept_groups.append(new_g)
            if kept_groups:
                filtered.append({**m, "groups": kept_groups})
        if not filtered:
            raise HTTPException(400, "Selection didn't match any cases")
        modules = filtered

    # Fresh ids so re-edits on the new plan don't bleed back to the source
    for m in modules:
        m["id"] = new_id("mod_")
        for g in m.get("groups", []):
            g["id"] = new_id("grp_")
            for c in g.get("cases", []):
                c["id"] = new_id("case_")
    doc = {
        "id": new_plan_id,
        "project_id": src["project_id"],
        "name": body.name or f"{src.get('name', 'Plan')} (copy)",
        "description": body.description or src.get("description", ""),
        "modules": modules,
        "ai_generated": False,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.test_plans.insert_one(doc)
    doc.pop("_id", None)
    return doc


@router.delete("/plans/{plan_id}")
async def delete_plan(plan_id: str, request: Request):
    db = get_db()
    p = await _resolve_plan_access(request, db, plan_id, "editor")
    other = await db.test_plans.count_documents({"project_id": p["project_id"], "id": {"$ne": plan_id}})
    if other == 0:
        raise HTTPException(400, "Cannot delete the only plan for the project")
    await db.test_plans.delete_one({"id": plan_id})
    # If this was active, switch to another
    project = await db.projects.find_one({"id": p["project_id"]}, {"_id": 0})
    if project and project.get("active_plan_id") == plan_id:
        next_plan = await db.test_plans.find_one(
            {"project_id": p["project_id"]}, {"_id": 0}, sort=[("created_at", 1)]
        )
        await db.projects.update_one(
            {"id": p["project_id"]},
            {"$set": {"active_plan_id": next_plan["id"] if next_plan else None}},
        )
    return {"ok": True}
