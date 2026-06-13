"""Auth verify and discovery routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional

from routes.dependencies import get_db
from utils.helpers import _resolve_plan, _ensure_default_plan

router = APIRouter()


@router.post("/projects/{project_id}/auth/verify")
async def auth_verify(project_id: str, request: Request):
    from playwright.async_api import async_playwright
    from auth_runner import perform_login_if_configured
    from browser_bootstrap import launch_chromium
    from test_runner import STORAGE
    from rbac import resolve_project_for_user, _role_at_least
    import os
    from datetime import datetime, timezone

    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    if (project.get("auth_type") or "none").lower() == "none":
        raise HTTPException(400, "Authentication is not configured for this project")

    shot_name = f"{project_id}_{int(datetime.now(timezone.utc).timestamp())}.png"
    auth_verify_dir = STORAGE / "_auth_verify"
    auth_verify_dir.mkdir(parents=True, exist_ok=True)
    shot_path = auth_verify_dir / shot_name
    result: Dict[str, Any] = {"ok": False, "message": "", "final_url": None}
    async with async_playwright() as p:
        browser = await launch_chromium(
            p, headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            login_res = await perform_login_if_configured(ctx, page, project)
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
            f"{base}/api/projects/{project_id}/auth/verify-screenshot/{shot_name}"
            if base
            else f"/api/projects/{project_id}/auth/verify-screenshot/{shot_name}"
        )
    return result


@router.get("/projects/{project_id}/auth/verify-screenshot/{filename}")
async def auth_verify_screenshot(project_id: str, filename: str, request: Request):
    from fastapi.responses import FileResponse
    from test_runner import STORAGE
    from rbac import resolve_project_for_user

    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    auth_verify_dir = STORAGE / "_auth_verify"
    if not filename.startswith(project_id + "_") or "/" in filename or ".." in filename:
        raise HTTPException(400, "Invalid filename")
    path = auth_verify_dir / filename
    if not path.exists():
        raise HTTPException(404, "Screenshot not found")
    return FileResponse(str(path), media_type="image/png")


@router.post("/projects/{project_id}/auth-discover")
async def auth_discover(project_id: str, request: Request, plan_id: Optional[str] = None):
    from auth_discovery import auth_aware_discover
    from progress_tracker import progress
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    plan = await _resolve_plan(project_id, plan_id)
    if not plan:
        plan = await _ensure_default_plan(project_id)
    async with progress(db, project_id, kind="auth_crawl") as track:
        res = await auth_aware_discover(db, project, plan, progress_tracker=track)
    if not res.get("ok"):
        raise HTTPException(400, res.get("message") or "Auth discovery failed")
    return res


@router.get("/projects/{project_id}/discovery-status")
async def discovery_status(project_id: str, request: Request):
    from progress_tracker import get_status
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    return await get_status(db, project_id)
