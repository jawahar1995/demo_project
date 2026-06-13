"""Environment management routes."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from typing import Dict, Any, List
from datetime import datetime, timezone
import os

from routes.dependencies import get_db, AUTH_VERIFY_DIR
from models.schemas import EnvironmentIn, EnvironmentUpdate
from utils.helpers import (
    now_iso, new_id, _normalise_credential, _normalise_env_var, _mask_env
)

router = APIRouter()


async def _require_role_on_env(request: Request, db, env_id: str, min_role: str):
    """Phase 9.1.5 — environments are tied to a parent project. Load
    the env, resolve its project's org, gate by min_role.
    Raises 404 if env unknown OR caller is not a member of its org."""
    from rbac import resolve_project_for_user, _role_at_least
    env = await db.environments.find_one({"id": env_id}, {"_id": 0})
    if not env:
        raise HTTPException(404, "Environment not found")
    _, role = await resolve_project_for_user(request, db, env["project_id"])
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")
    return env


@router.get("/projects/{project_id}/environments")
async def list_envs(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    envs = await db.environments.find(
        {"project_id": project_id}, {"_id": 0}
    ).sort("created_at", 1).to_list(50)
    return [_mask_env(e) for e in envs]


@router.post("/projects/{project_id}/environments")
async def create_env(project_id: str, body: EnvironmentIn, request: Request):
    from crypto_service import encrypt_secret
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")

    # NEW: shape multi-role credentials + per-env vars at create time.
    creds_in = body.credentials or []
    shaped_creds = [
        c for c in (
            _normalise_credential(raw, prior_c=None) for raw in creds_in
            if isinstance(raw, dict)
        ) if c
    ]
    # Deduplicate by role — last entry per role wins.
    by_role: Dict[str, Dict[str, Any]] = {}
    for c in shaped_creds:
        by_role[c["role"]] = c
    shaped_creds = list(by_role.values())

    env_vars_in = body.env_vars or []
    shaped_env_vars = []
    for raw in env_vars_in:
        if not isinstance(raw, dict):
            continue
        normalised = _normalise_env_var(raw)
        if normalised:
            shaped_env_vars.append(normalised)

    doc = {
        "id": new_id("env_"),
        "project_id": project_id,
        "name": body.name.strip(),
        "url": body.url.strip(),
        "auth_type": (body.auth_type or "form").strip() or "form",
        "auth_login_url": body.auth_login_url or "",
        "auth_username": body.auth_username or "",
        "auth_password": encrypt_secret(body.auth_password or ""),
        "auth_username_selector": body.auth_username_selector or "",
        "auth_password_selector": body.auth_password_selector or "",
        "auth_submit_selector": body.auth_submit_selector or "",
        "auth_success_indicator": body.auth_success_indicator or "",
        "auth_bearer_token": encrypt_secret(body.auth_bearer_token or ""),
        "auth_bearer_header": body.auth_bearer_header or "Authorization",
        "credentials": shaped_creds,
        "env_vars": shaped_env_vars,
        "created_at": now_iso(),
    }
    await db.environments.insert_one(doc)
    doc.pop("_id", None)
    return _mask_env(doc)


@router.patch("/environments/{env_id}")
async def update_env(env_id: str, body: EnvironmentUpdate, request: Request):
    from crypto_service import encrypt_secret
    db = get_db()
    env = await _require_role_on_env(request, db, env_id, "admin")
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "auth_password" in upd:
        if upd["auth_password"] == "":
            upd.pop("auth_password", None)
        else:
            upd["auth_password"] = encrypt_secret(upd["auth_password"])
    if "auth_bearer_token" in upd:
        if upd["auth_bearer_token"] == "":
            upd.pop("auth_bearer_token", None)
        else:
            upd["auth_bearer_token"] = encrypt_secret(upd["auth_bearer_token"])
    # NEW: merge multi-role credentials. Empty password on a role
    # update means "keep existing for that role" — same idiom as
    # auth_password.
    if "credentials" in upd:
        prior = {
            c.get("role"): c
            for c in (env.get("credentials") or [])
            if isinstance(c, dict) and c.get("role")
        }
        merged: Dict[str, Dict[str, Any]] = {}
        for raw in (upd["credentials"] or []):
            if not isinstance(raw, dict):
                continue
            shaped = _normalise_credential(
                raw, prior_c=prior.get((raw.get("role") or "").lower()),
            )
            if shaped:
                merged[shaped["role"]] = shaped
        upd["credentials"] = list(merged.values())
    if "env_vars" in upd:
        prior_evs = {
            e.get("key"): e
            for e in (env.get("env_vars") or [])
            if isinstance(e, dict) and e.get("key")
        }
        merged_evs: List[Dict[str, Any]] = []
        seen_keys: set = set()
        for raw in (upd["env_vars"] or []):
            if not isinstance(raw, dict):
                continue
            normalised = _normalise_env_var(
                raw, prior_ev=prior_evs.get((raw.get("key") or "").strip().upper()),
            )
            if normalised and normalised["key"] not in seen_keys:
                seen_keys.add(normalised["key"])
                merged_evs.append(normalised)
        upd["env_vars"] = merged_evs
    if upd:
        await db.environments.update_one({"id": env_id}, {"$set": upd})
    e = await db.environments.find_one({"id": env_id}, {"_id": 0})
    return _mask_env(e)


@router.delete("/environments/{env_id}")
async def delete_env(env_id: str, request: Request):
    db = get_db()
    await _require_role_on_env(request, db, env_id, "admin")
    res = await db.environments.delete_one({"id": env_id})
    if res.deleted_count == 0:
        raise HTTPException(404, "Environment not found")
    # If any project's active_env_id was this, clear it
    await db.projects.update_many(
        {"active_env_id": env_id}, {"$set": {"active_env_id": None}}
    )
    return {"ok": True}


@router.post("/projects/{project_id}/environments/{env_id}/activate")
async def activate_env(project_id: str, env_id: str, request: Request):
    """Set this env as the project's active env (default for runs)."""
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    if env_id == "default":
        await db.projects.update_one(
            {"id": project_id}, {"$set": {"active_env_id": None}}
        )
        return {"ok": True, "active_env_id": None}
    env = await db.environments.find_one(
        {"id": env_id, "project_id": project_id}, {"_id": 0, "id": 1}
    )
    if not env:
        raise HTTPException(404, "Environment not found for this project")
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"active_env_id": env_id}}
    )
    return {"ok": True, "active_env_id": env_id}


@router.post("/environments/{env_id}/auth/verify")
async def env_verify_login(env_id: str, request: Request):
    """Verify login using THIS environment's credentials. Returns screenshot URL."""
    from playwright.async_api import async_playwright
    from auth_runner import perform_login_if_configured
    from browser_bootstrap import launch_chromium

    db = get_db()
    env = await _require_role_on_env(request, db, env_id, "admin")
    if (env.get("auth_type") or "none").lower() == "none":
        raise HTTPException(400, "No auth configured on this environment")

    # AUTH_VERIFY_DIR lives in routes.dependencies and is imported at module level.
    shot_name = f"env_{env_id}_{int(datetime.now(timezone.utc).timestamp())}.png"
    shot_path = AUTH_VERIFY_DIR / shot_name
    result: Dict[str, Any] = {"ok": False, "message": "", "final_url": None}
    async with async_playwright() as p:
        browser = await launch_chromium(
            p, headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            login_res = await perform_login_if_configured(ctx, page, env)
            result.update(login_res)
            try:
                await page.screenshot(path=str(shot_path), full_page=False)
            except Exception:
                pass
        finally:
            try:
                await browser.close()
            except Exception:
                pass
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    if shot_path.exists():
        result["screenshot_url"] = (
            f"{base}/api/environments/{env_id}/auth/verify-screenshot/{shot_name}"
            if base else f"/api/environments/{env_id}/auth/verify-screenshot/{shot_name}"
        )
    return result


@router.get("/environments/{env_id}/auth/verify-screenshot/{filename}")
async def env_verify_screenshot(env_id: str, filename: str, request: Request):
    db = get_db()
    # Phase 9.1.5 — gate before touching the (currently broken) server
    # import, so non-members 404 cleanly.
    await _require_role_on_env(request, db, env_id, "viewer")
    if not filename.startswith(f"env_{env_id}_") or "/" in filename or ".." in filename:
        raise HTTPException(400, "Invalid filename")
    path = AUTH_VERIFY_DIR / filename
    if not path.exists():
        raise HTTPException(404, "Screenshot not found")
    return FileResponse(str(path), media_type="image/png")
