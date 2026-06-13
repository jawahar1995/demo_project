"""Integration routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional

from routes.dependencies import get_db
from models.schemas import IssueTrackerConfigIn, TeamsMonitorConfigIn
from utils.helpers import now_iso, _mask_issue_tracker, _mask_teams_monitor

router = APIRouter()

@router.get("/projects/{project_id}/integrations/issue-tracker")
async def get_issue_tracker(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    p, _role = await resolve_project_for_user(request, db, project_id)
    cfg = (p.get("integrations") or {}).get("issue_tracker")
    return _mask_issue_tracker(cfg)


@router.patch("/projects/{project_id}/integrations/issue-tracker")
async def patch_issue_tracker(project_id: str, body: IssueTrackerConfigIn, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    from audit import audit, safe_after_for_credentials
    db = get_db()
    require_csrf_if_cookie_auth(request)
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role to manage integrations (you are {role})")
    integrations = p.get("integrations") or {}
    cur = dict(integrations.get("issue_tracker") or {})
    updates = body.model_dump(exclude_none=True)
    if "token" in updates:
        from crypto_service import encrypt_secret
        tok = updates.pop("token", "")
        if tok:
            cur["encrypted_token"] = encrypt_secret(tok)
        else:
            cur.pop("encrypted_token", None)
    cur.update(updates)
    if cur.get("provider") in (None, "", "none"):
        cur = {"provider": None}
    integrations["issue_tracker"] = cur
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"integrations": integrations, "updated_at": now_iso()}},
    )
    safe_after = safe_after_for_credentials(
        provider=cur.get("provider") or "none",
        project_key=cur.get("project_key"),
        team_id=cur.get("team_id"),
        base_url=cur.get("base_url"),
    )
    await audit(
        db, action="integration.credentials_saved",
        org_id=p.get("org_id"),
        resource_type="project_integration", resource_id=project_id,
        after=safe_after, request=request,
    )
    return _mask_issue_tracker(cur)


@router.post("/projects/{project_id}/integrations/issue-tracker/test")
async def test_issue_tracker(project_id: str, body: IssueTrackerConfigIn, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    payload = body.model_dump(exclude_none=True)
    if not payload.get("token"):
        cfg = (p.get("integrations") or {}).get("issue_tracker") or {}
        if not cfg.get("encrypted_token"):
            raise HTTPException(400, "No token set for this project yet.")
        from crypto_service import decrypt_secret
        payload = {**cfg, "token": decrypt_secret(cfg["encrypted_token"])}
    from integrations.issue_trackers import resolve_provider
    from integrations.issue_trackers.base import IntegrationError
    provider = resolve_provider(payload)
    if provider is None:
        raise HTTPException(400, "Pick a provider (jira or linear) first.")
    try:
        return await provider.verify_credentials()
    except IntegrationError as e:
        raise HTTPException(
            400 if e.status == 401 else (e.status or 502),
            f"{provider.name}: {e.body[:200]}",
        )


@router.post("/projects/{project_id}/integrations/issue-tracker/list")
async def list_issue_tracker_targets(project_id: str, body: IssueTrackerConfigIn, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    payload = body.model_dump(exclude_none=True)
    if not payload.get("token"):
        cfg = (p.get("integrations") or {}).get("issue_tracker") or {}
        if not cfg.get("encrypted_token"):
            raise HTTPException(400, "No token set for this project yet.")
        from crypto_service import decrypt_secret
        payload = {**cfg, "token": decrypt_secret(cfg["encrypted_token"])}
    from integrations.issue_trackers import resolve_provider
    from integrations.issue_trackers.base import IntegrationError
    provider = resolve_provider(payload)
    if provider is None:
        raise HTTPException(400, "Pick a provider first.")
    try:
        return {"items": await provider.list_projects_or_teams()}
    except IntegrationError as e:
        raise HTTPException(e.status or 502, f"{provider.name}: {e.body[:200]}")


@router.get("/projects/{project_id}/issue-links")
async def list_issue_links(project_id: str, request: Request, status: Optional[str] = None):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    q: Dict[str, Any] = {"project_id": project_id}
    if status:
        q["status"] = status
    items = await db.issue_links.find(q, {"_id": 0}).sort(
        "created_at", -1,
    ).to_list(500)
    return {"items": items, "count": len(items)}


@router.get("/projects/{project_id}/integrations/errors")
async def list_integration_errors(project_id: str, request: Request, limit: int = 20):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    items = await db.integration_errors.find(
        {"project_id": project_id}, {"_id": 0, "ts_epoch": 0}
    ).sort("ts", -1).limit(min(50, max(1, limit))).to_list(50)
    return {"items": items, "count": len(items)}


@router.get("/projects/{project_id}/integrations/teams-monitor")
async def get_teams_monitor(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    p, _role = await resolve_project_for_user(request, db, project_id)
    cfg = (p.get("integrations") or {}).get("teams_monitor")
    return _mask_teams_monitor(cfg)


@router.patch("/projects/{project_id}/integrations/teams-monitor")
async def patch_teams_monitor(project_id: str, body: TeamsMonitorConfigIn, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    from audit import audit
    db = get_db()
    require_csrf_if_cookie_auth(request)
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role to manage integrations (you are {role})")
    
    integrations = p.get("integrations") or {}
    cur = dict(integrations.get("teams_monitor") or {})
    updates = body.model_dump(exclude_none=True)
    if "client_secret" in updates:
        from crypto_service import encrypt_secret
        sec = updates.pop("client_secret", "")
        if sec:
            cur["encrypted_client_secret"] = encrypt_secret(sec)
        else:
            cur.pop("encrypted_client_secret", None)
    cur.update(updates)
    integrations["teams_monitor"] = cur
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"integrations": integrations, "updated_at": now_iso()}},
    )
    
    await audit(
        db, action="teams_monitor.credentials_saved",
        org_id=p.get("org_id"),
        resource_type="project_integration", resource_id=project_id,
        after={
            "enabled": cur.get("enabled"),
            "tenant_id": cur.get("tenant_id"),
            "client_id": cur.get("client_id"),
            "team_id": cur.get("team_id"),
            "channel_id": cur.get("channel_id"),
        }, request=request,
    )
    return _mask_teams_monitor(cur)


@router.post("/projects/{project_id}/integrations/teams-monitor/test")
async def test_teams_monitor(project_id: str, body: TeamsMonitorConfigIn, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    
    tenant = body.tenant_id
    client_id = body.client_id
    client_secret = body.client_secret
    
    if not client_secret:
        cfg = (p.get("integrations") or {}).get("teams_monitor") or {}
        if cfg.get("encrypted_client_secret"):
            from crypto_service import decrypt_secret
            client_secret = decrypt_secret(cfg["encrypted_client_secret"])
            
    if tenant and client_id and client_secret:
        import httpx
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "scope": "https://graph.microsoft.com/.default",
                    }
                )
                if r.status_code != 200:
                    raise HTTPException(400, f"Token request failed: {r.status_code} {r.text[:200]}")
                return {"ok": True, "workspace": "Microsoft Teams (Auth Success)", "display_name": f"Team ID: {body.team_id or 'all'}"}
        except Exception as e:
            raise HTTPException(400, f"Graph API connection error: {str(e)}")
    else:
        return {"ok": True, "workspace": "Mock Workspace (Local)", "display_name": "Demo Channel"}


@router.post("/projects/{project_id}/integrations/teams-monitor/mock-message")
async def trigger_mock_teams_message(project_id: str, payload: Dict[str, Any], request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    p, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    
    message_content = payload.get("content", "").strip()
    if not message_content:
        raise HTTPException(400, "content is required")
        
    from utils.helpers import new_id, now_iso
    msg_id = new_id("msg_mock_")
    thread_id = payload.get("thread_id") or new_id("thread_mock_")
    
    mock_msg = {
        "id": msg_id,
        "message_id": msg_id,
        "thread_id": thread_id,
        "project_id": project_id,
        "content": message_content,
        "author": payload.get("author", "User"),
        "created_at": now_iso()
    }
    
    await db.teams_mock_messages.insert_one(mock_msg)
    
    from teams_monitor import process_single_message
    try:
        run_record = await process_single_message(db, p, mock_msg)
        return {
            "ok": True,
            "message": "Mock message queued and processed.",
            "run_record": run_record
        }
    except Exception as e:
        logger.exception("Error processing mock Teams message")
        raise HTTPException(500, f"Processing error: {str(e)}")


@router.get("/projects/{project_id}/integrations/teams-monitor/runs")
async def list_teams_monitor_runs(project_id: str, request: Request, limit: int = 50):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    items = await db.teams_integration_runs.find(
        {"project_id": project_id}, {"_id": 0}
    ).sort("created_at", -1).limit(min(100, max(1, limit))).to_list(100)
    return {"items": items, "count": len(items)}

