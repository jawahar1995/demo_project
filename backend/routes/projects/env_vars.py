"""Environment variable routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import List

from routes.dependencies import get_db
from models.schemas import EnvVarsReplace
from utils.helpers import _mask_env_var, _normalise_env_var

router = APIRouter()


def _require_role(role: str, min_role: str) -> None:
    from rbac import _role_at_least
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")


@router.get("/projects/{project_id}/env-vars")
async def list_env_vars(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()  # noqa: F841 — referenced by nested calls below
    project, _role = await resolve_project_for_user(request, db, project_id)
    raw = project.get("env_vars") or []
    return {
        "active": [_mask_env_var(e) for e in raw if e.get("status", "active") == "active"],
        "suggested": [_mask_env_var(e) for e in raw if e.get("status") == "suggested"],
        "rejected": [_mask_env_var(e) for e in raw if e.get("status") == "rejected"],
    }


@router.put("/projects/{project_id}/env-vars")
async def replace_env_vars(project_id: str, body: EnvVarsReplace, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    _require_role(role, "editor")
    prior_by_key = {e.get("key"): e for e in (project.get("env_vars") or [])}
    out: List[dict] = []
    seen_keys: set = set()
    for raw_ev in body.env_vars:
        if not isinstance(raw_ev, dict):
            continue
        normalised = _normalise_env_var(raw_ev, prior_by_key.get(
            (raw_ev.get("key") or "").strip().upper()
        ))
        if not normalised:
            continue
        if normalised["key"] in seen_keys:
            continue
        seen_keys.add(normalised["key"])
        out.append(normalised)
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"env_vars": out}}
    )
    return await list_env_vars(project_id, request)


@router.post("/projects/{project_id}/env-vars/{key}/accept")
async def accept_env_var_suggestion(project_id: str, key: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    key = key.strip().upper()
    project, role = await resolve_project_for_user(request, db, project_id)
    _require_role(role, "editor")
    env_vars = project.get("env_vars") or []
    found = False
    for ev in env_vars:
        if ev.get("key") == key and ev.get("status") == "suggested":
            ev["status"] = "active"
            found = True
    if not found:
        raise HTTPException(404, "Suggested env var not found")
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"env_vars": env_vars}}
    )
    return await list_env_vars(project_id, request)


@router.post("/projects/{project_id}/env-vars/{key}/reject")
async def reject_env_var_suggestion(project_id: str, key: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    key = key.strip().upper()
    project, role = await resolve_project_for_user(request, db, project_id)
    _require_role(role, "editor")
    env_vars = project.get("env_vars") or []
    found = False
    for ev in env_vars:
        if ev.get("key") == key and ev.get("status") == "suggested":
            ev["status"] = "rejected"
            found = True
    if not found:
        raise HTTPException(404, "Suggested env var not found")
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"env_vars": env_vars}}
    )
    return await list_env_vars(project_id, request)


@router.delete("/projects/{project_id}/env-vars/{key}")
async def delete_env_var(project_id: str, key: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    _, role = await resolve_project_for_user(request, db, project_id)
    _require_role(role, "editor")
    key = key.strip().upper()
    await db.projects.update_one(
        {"id": project_id},
        {"$pull": {"env_vars": {"key": key}}},
    )
    return await list_env_vars(project_id, request)
