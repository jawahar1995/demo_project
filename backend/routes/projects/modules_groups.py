"""Module and group routes."""
from fastapi import APIRouter, HTTPException, Request

from routes.dependencies import get_db
from models.schemas import ModulePatch, GroupPatch, ModuleMoveBody, GroupMoveBody, CaseMoveBody
from utils.helpers import now_iso

router = APIRouter()


async def _require_editor(request: Request, db, project_id: str):
    from rbac import resolve_project_for_user, _role_at_least
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")


@router.patch("/projects/{project_id}/modules/{module_id}")
async def patch_module(project_id: str, module_id: str, patch: ModulePatch, request: Request):
    db = get_db()
    await _require_editor(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, m = None, None
    for p in plans:
        for mod in p.get("modules", []):
            if (mod.get("id") or mod.get("name")) == module_id:
                plan, m = p, mod
                break
        if m:
            break
    if not plan or not m:
        raise HTTPException(404, "Module not found")
    upd = {k: v for k, v in patch.model_dump().items() if v is not None}
    m.update(upd)
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return m


@router.patch("/projects/{project_id}/groups/{group_id}")
async def patch_group(project_id: str, group_id: str, patch: GroupPatch, request: Request):
    db = get_db()
    await _require_editor(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, m, g = None, None, None
    for p in plans:
        for mod in p.get("modules", []):
            for grp in mod.get("groups", []):
                if (grp.get("id") or grp.get("name")) == group_id:
                    plan, m, g = p, mod, grp
                    break
            if g:
                break
        if g:
            break
    if not plan or not g:
        raise HTTPException(404, "Group not found")
    upd = {k: v for k, v in patch.model_dump().items() if v is not None}
    g.update(upd)
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return g


@router.post("/projects/{project_id}/modules/{module_id}/move")
async def move_module(project_id: str, module_id: str, body: ModuleMoveBody, request: Request):
    db = get_db()
    await _require_editor(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, m = None, None
    for p in plans:
        for mod in p.get("modules", []):
            if (mod.get("id") or mod.get("name")) == module_id:
                plan, m = p, mod
                break
        if m:
            break
    if not plan or not m:
        raise HTTPException(404, "Module not found")
    cur = list(plan.get("modules", []))
    cur.remove(m)
    new_index = max(0, min(len(cur), int(body.order)))
    cur.insert(new_index, m)
    plan["modules"] = cur
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return {"ok": True, "order": new_index}


@router.post("/projects/{project_id}/groups/{group_id}/move")
async def move_group(project_id: str, group_id: str, body: GroupMoveBody, request: Request):
    db = get_db()
    await _require_editor(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    plan, src_m, g = None, None, None
    for p in plans:
        for mod in p.get("modules", []):
            for grp in mod.get("groups", []):
                if (grp.get("id") or grp.get("name")) == group_id:
                    plan, src_m, g = p, mod, grp
                    break
            if g:
                break
        if g:
            break
    if not plan or not g:
        raise HTTPException(404, "Group not found")
    target_m = next(
        (mm for mm in plan.get("modules", [])
         if (mm.get("id") or mm.get("name")) == body.target_module_id),
        None,
    )
    if not target_m:
        raise HTTPException(400, "Target module not found in this plan")
    src_m["groups"] = [gg for gg in src_m.get("groups", []) if gg is not g]
    cur = list(target_m.get("groups", []))
    new_index = max(0, min(len(cur), int(body.order)))
    cur.insert(new_index, g)
    target_m["groups"] = cur
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": {"modules": plan["modules"], "updated_at": now_iso()}},
    )
    return {"ok": True, "module_id": body.target_module_id, "order": new_index}


@router.post("/projects/{project_id}/test-cases/{case_id}/move")
async def move_case(project_id: str, case_id: str, body: CaseMoveBody, request: Request):
    db = get_db()
    await _require_editor(request, db, project_id)
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    target_plan = None
    src_g = None
    src_case = None
    for plan in plans:
        for m in plan.get("modules", []):
            for g in m.get("groups", []):
                for c in g.get("cases", []):
                    if c["id"] == case_id:
                        target_plan, src_g, src_case = plan, g, c
                        break
        if src_case:
            break
    if not target_plan or not src_case:
        raise HTTPException(404, "Case not found")
    target_g = None
    for mm in target_plan.get("modules", []):
        if (mm.get("id") or mm.get("name")) != body.target_module_id:
            continue
        for gg in mm.get("groups", []):
            if (gg.get("id") or gg.get("name")) == body.target_group_id:
                target_g = gg
                break
    if not target_g:
        raise HTTPException(400, "Target group not found in this plan")

    src_g["cases"] = [c for c in src_g.get("cases", []) if c["id"] != case_id]
    cur = list(target_g.get("cases", []))
    new_index = max(0, min(len(cur), int(body.order)))
    cur.insert(new_index, src_case)
    target_g["cases"] = cur

    await db.test_plans.update_one(
        {"id": target_plan["id"]},
        {"$set": {"modules": target_plan["modules"], "updated_at": now_iso()}},
    )
    return {
        "ok": True,
        "module_id": body.target_module_id,
        "group_id": body.target_group_id,
        "order": new_index,
    }
