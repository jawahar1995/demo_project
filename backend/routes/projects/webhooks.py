"""Webhooks and notification routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Optional, List
import asyncio
import logging
import os
from pathlib import Path

from routes.dependencies import get_db
from utils.helpers import now_iso  # noqa: F401 — used by callers indirectly via re-export

log = logging.getLogger(__name__)
router = APIRouter()


async def _run_git(args: List[str], cwd: str) -> str:
    """Run a git sub-command, return stripped stdout (raises on non-zero exit)."""
    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(stderr.decode("utf-8", "ignore").strip())
    return stdout.decode("utf-8", "ignore").strip()


@router.get("/projects/{project_id}/git-branches")
async def list_git_branches(
    project_id: str,
    request: Request,
    repo: Optional[str] = None,
    token: Optional[str] = None,
    preview_url_template: Optional[str] = None,
):
    """Return branches for the project's configured GitHub repository.

    Always retrieves from the latest live GitHub data. Never falls back to local git.
    """
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)

    passed_repo = "".join((repo or "").split())
    github_repo = passed_repo if passed_repo else "".join((project.get("github_repo") or "").split())

    if not github_repo:
        return {"branches": [], "current": None, "source": "github"}

    from crypto_service import decrypt_secret
    from github_service import _gh_get

    # Determine token: use passed token parameter if provided, otherwise decrypt DB token
    if token is not None:
        token_to_use = token
    else:
        raw_token: str = project.get("github_token") or ""
        token_to_use = decrypt_secret(raw_token) if raw_token else ""

    branches: List[str] = []
    current: Optional[str] = None

    # Fetch branches from GitHub
    page = 1
    fetched_any = False
    while True:
        data = await _gh_get(
            token_to_use,
            f"/repos/{github_repo}/branches",
            params={"per_page": 100, "page": page},
        )
        if data is None:
            # API failure (e.g. 404, bad credentials, network error)
            if page == 1:
                raise HTTPException(
                    status_code=400,
                    detail="Failed to retrieve branches from the live GitHub repository. Please verify your Repository name, GitHub Token, and PR Preview URL Template."
                )
            break
        
        fetched_any = True
        if not isinstance(data, list):
            break
            
        for item in data:
            name = (item.get("name") or "").strip()
            if name:
                branches.append(name)
        if len(data) < 100:
            break
        page += 1

    if not fetched_any:
        # If we didn't receive any successful response from GitHub
        raise HTTPException(
            status_code=400,
            detail="Failed to access the GitHub repository. Ensure the Repository name, GitHub Token, and PR Preview URL Template are correct and that the token has sufficient permissions."
        )

    branches.sort()

    # Try to fetch default branch
    try:
        repo_meta = await _gh_get(token_to_use, f"/repos/{github_repo}")
        if repo_meta:
            current = repo_meta.get("default_branch") or None
    except Exception:
        pass

    log.info(
        "git-branches[%s]: dynamically fetched %d branches from live GitHub repo %s",
        project_id, len(branches), github_repo,
    )
    return {"branches": branches, "current": current, "source": "github"}



@router.get("/projects/{project_id}/webhook-info")
async def webhook_info(project_id: str, request: Request):
    import os
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)
    base = os.environ.get("FRONTEND_PUBLIC_URL") or str(request.base_url).rstrip("/")
    return {
        "webhook_url": f"{base}/api/github/webhook/{project_id}",
        "events": ["pull_request"],
        "content_type": "application/json",
        "secret_configured": bool(project.get("webhook_secret")),
        "azure_webhook_example": f"{base}/api/integrations/azure/webhook/{project_id}?secret=... (for richer Azure DevOps PR support)",
    }


@router.post("/projects/{project_id}/notify/test")
async def notify_test(project_id: str, request: Request):
    from notify_service import post_stuck_alert, detect_provider
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    webhook_url = (project.get("notify_webhook_url") or "").strip()
    if not webhook_url:
        raise HTTPException(400, "No notification webhook configured for this project")
    provider = detect_provider(webhook_url)
    threshold = int(project.get("notify_threshold") or 5)
    sample_stuck = [
        {
            "case_id": "case_test_1",
            "case_name": "Sample stuck case — login flow",
            "module_name": "Authentication",
            "group_name": "Login",
            "error": "Locator.click: Timeout 15000ms exceeded waiting for 'Sign in' button",
        },
        {
            "case_id": "case_test_2",
            "case_name": "Sample stuck case — checkout submission",
            "module_name": "Checkout",
            "group_name": "Submit order",
            "error": "Text 'Order confirmed' not found on page",
        },
    ]
    ok = await post_stuck_alert(
        webhook_url, project, "exec_test_preview", sample_stuck, 5, threshold
    )
    return {"ok": ok, "provider": provider}


@router.post("/projects/{project_id}/digest/test")
async def project_digest_test(project_id: str, request: Request, period: Optional[str] = "weekly"):
    from digest_service import send_project_digest_now
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    if period not in ("daily", "weekly"):
        period = "weekly"
    res = await send_project_digest_now(db, project, period)
    if not res.get("ok") and res.get("reason"):
        raise HTTPException(400, res["reason"])
    return res


@router.get("/projects/{project_id}/digest/preview")
async def project_digest_preview(project_id: str, request: Request, period: Optional[str] = "weekly"):
    from digest_service import (
        compute_project_digest, render_project_digest_html, render_project_digest_text,
        _open_url_for_project,
    )
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)
    if period not in ("daily", "weekly"):
        period = "weekly"
    data = await compute_project_digest(db, project, period)
    return {
        "data": data,
        "html": render_project_digest_html(data, _open_url_for_project(project_id)),
        "text": render_project_digest_text(data),
    }
