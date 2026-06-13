"""System, storage, dashboard, and miscellaneous routes."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from typing import Dict, Any, List, Optional
from pathlib import Path
import os
import httpx
import ipaddress

from routes.dependencies import get_db, require_admin
from models.schemas import UserPrefsIn
from utils.helpers import now_iso
import uuid
import asyncio
import fnmatch
from rbac import resolve_project_for_user
from pydantic import BaseModel

router = APIRouter()


class UrlProbeIn(BaseModel):
    url: str


_DISCOVERY_ACTION_ALIASES = {
    "type": "fill",
    "input": "fill",
    "enter": "fill",
    "tap": "click",
    "select": "click",
    "goto": "navigate",
    "go_to": "navigate",
    "open": "navigate",
    "visit": "navigate",
    "expect_text": "assert_text",
    "verify_text": "assert_text",
    "contains_text": "assert_text",
    "expect_url": "assert_url",
    "verify_url": "assert_url",
}

_RUNNER_ACTIONS = {
    "navigate",
    "click",
    "fill",
    "press",
    "wait",
    "wait_for",
    "assert_text",
    "assert_url",
    "screenshot",
    "assert_no_overlap",
    "assert_in_viewport",
    "assert_no_text_overflow",
    "assert_visual_layout",
    "assert_visual_diff",
    "assert_accessibility",
    "api_call",
    "httpget",
    "httppost",
    "httpput",
    "httppatch",
    "httpdelete",
    "assertstatus",
    "assertjsonpath",
    "assertheader",
    "assertresponsetime",
    "assertschema",
    "semantic_action",
    "semantic_assert",
}


def _looks_like_urlish(value: Any) -> bool:
    return isinstance(value, str) and (
        value.startswith("/")
        or value.startswith("http://")
        or value.startswith("https://")
    )


def _target_to_selector(target: Any, action: str) -> str | None:
    if not isinstance(target, str):
        return None
    value = target.strip()
    if not value:
        return None
    prefixes = ("text=", "role=", "css=", "xpath=", "id=", "data-testid=", "//")
    if value.startswith(prefixes):
        return value
    css_markers = ("#", ".", "[", "]", ">", ":", "=", "'", '"')
    css_tags = ("a", "button", "input", "select", "textarea", "label", "form", "div", "span")
    if any(marker in value for marker in css_markers) or value.split(" ", 1)[0].lower() in css_tags:
        return value
    if action == "fill":
        safe = value.replace("\\", "\\\\").replace('"', '\\"')
        return (
            f'input[name*="{safe}" i], textarea[name*="{safe}" i], '
            f'input[placeholder*="{safe}" i], textarea[placeholder*="{safe}" i], '
            f'[aria-label*="{safe}" i]'
        )
    return f"text={value}"


def normalize_discovery_steps(raw_steps: Any) -> tuple[list[dict], dict]:
    """Convert AI discovery step drafts into the runner's executable step shape."""
    if not isinstance(raw_steps, list):
        return [], {"input_steps": 0, "output_steps": 0, "rewrites": 0, "dropped": 0}

    normalized: list[dict] = []
    rewrites = 0
    dropped = 0

    for raw in raw_steps:
        if not isinstance(raw, dict):
            dropped += 1
            continue
        step = dict(raw)
        action = str(step.get("action") or "").strip().lower()
        action = _DISCOVERY_ACTION_ALIASES.get(action, action)
        if action != step.get("action"):
            rewrites += 1
        step["action"] = action

        target = step.get("target")
        if action == "navigate":
            if not step.get("url"):
                step["url"] = target if _looks_like_urlish(target) else "/"
                rewrites += 1
            step.pop("target", None)
        elif action in {"click", "fill", "press", "wait_for"}:
            if not step.get("selector") and isinstance(target, str) and target.strip():
                step["selector"] = _target_to_selector(target, action)
                rewrites += 1
        elif action == "assert_text":
            if not step.get("text"):
                text = step.get("value") or target
                if isinstance(text, str) and text.strip():
                    step["text"] = text.strip()
                    rewrites += 1
        elif action == "assert_url":
            if not step.get("contains"):
                contains = target or step.get("url") or step.get("value")
                if isinstance(contains, str) and contains.strip():
                    step["contains"] = contains.strip()
                    rewrites += 1

        if action == "fill" and "text" not in step and "value" in step:
            step["text"] = step["value"]
            rewrites += 1

        if action not in _RUNNER_ACTIONS:
            dropped += 1
            continue
        if action in {"click", "fill", "wait_for"} and not (
            step.get("selector") or step.get("semantic_target")
        ):
            dropped += 1
            continue
        if action == "assert_text" and not step.get("text"):
            dropped += 1
            continue

        normalized.append(step)

    if normalized and normalized[0].get("action") != "navigate":
        normalized.insert(0, {"action": "navigate", "url": "/"})
        rewrites += 1

    return normalized, {
        "input_steps": len(raw_steps),
        "output_steps": len(normalized),
        "rewrites": rewrites,
        "dropped": dropped,
    }

# Version pin for the /api/health probe. Single source of truth at
# `backend/__init__.py`; we re-resolve lazily so a hot reload during
# dev still picks up changes.
try:
    from backend import __version__ as _GREENLIGHT_VERSION
except Exception:
    _GREENLIGHT_VERSION = "1.9.16"


# ============ Health ============
@router.get("/health")
async def health_check():
    """Chunk D-deploy — lightweight liveness/readiness probe.

    Kubernetes readiness/liveness probes hit this. MUST:
      • Return 200 fast (no DB call by default)
      • Not require auth (mounted on `api_router` which has
        per-route allow-listing via `_require_jwt_on_data_routes`
        in `server.py`; `/api/health` is on the allow-list).
      • Not block on slow startup work (index creation, chromium
        bootstrap, LLM warm-up, etc.) — those all run on
        `@app.on_event("startup")` and the app keeps serving the
        probe even while they're still in flight.
    """
    return {"status": "ok", "version": _GREENLIGHT_VERSION}


@router.get("/health/deep")
async def health_check_deep():
    """Optional deep probe — pings Mongo with a 2 s ceiling. Use for
    ops triage; do NOT wire this into the k8s readiness probe — a
    slow Atlas connection would flap the pod even though the app is
    fine for static-cache reads."""
    import asyncio as _asyncio
    db = get_db()
    try:
        await _asyncio.wait_for(db.command("ping"), timeout=2.0)
        return {"status": "ok", "mongo": "ok", "version": _GREENLIGHT_VERSION}
    except _asyncio.TimeoutError:
        raise HTTPException(503, "mongo ping timed out (>2s)")
    except Exception as e:
        raise HTTPException(503, f"mongo ping failed: {type(e).__name__}")


@router.post("/system/url-probe")
async def system_url_probe(body: UrlProbeIn, request: Request):
    """Probe a user-entered app URL from the backend.

    Onboarding used to rely on browser-side HEAD + no-cors, which cannot
    reliably distinguish CORS failures from site reachability. This route
    returns a small structured result with bounded network time.
    """
    from urllib.parse import urlparse

    if not getattr(request.state, "user_id", None):
        raise HTTPException(401, "Not authenticated")
    url = (body.url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(400, "Enter a valid http(s) URL")
    host = (parsed.hostname or "").strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(400, "Localhost URLs cannot be probed from the server")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            raise HTTPException(400, "Private network URLs cannot be probed from the server")
    except ValueError:
        pass
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(4.0, connect=2.0),
            follow_redirects=True,
            headers={"User-Agent": "Greenlight-URL-Probe/1.0"},
        ) as client:
            response = await client.head(url)
            if response.status_code in (405, 501):
                response = await client.get(url)
        return {
            "ok": response.status_code < 500,
            "status_code": response.status_code,
            "final_url": str(response.url),
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_code": None,
            "final_url": url,
            "error": f"{type(exc).__name__}: {str(exc)[:160]}",
        }


# ============ Dashboard ============
@router.get("/dashboard/summary")
async def dashboard_summary(request: Request, project_id: Optional[str] = None):
    """Phase 9.1 — was leaking by counting projects/executions globally
    across all users. Now scoped to the requester's accessible
    org_ids (with `is_superadmin` / `role=admin` bypass)."""
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    user_role = getattr(request.state, "user_role", "user")

    proj_scope: Dict[str, Any] = {}
    if user_role != "admin" and user_id:
        org_rows = await db.org_members.find(
            {"user_id": user_id}, {"_id": 0, "org_id": 1},
        ).to_list(200)
        my_org_ids = [r["org_id"] for r in org_rows if r.get("org_id")]
        scope_clauses: List[Dict[str, Any]] = [
            {"user_id": user_id},
            {"created_by": user_id},
        ]
        if my_org_ids:
            scope_clauses.append({"org_id": {"$in": my_org_ids}})
        proj_scope = {"$or": scope_clauses}

    accessible_project_ids: Optional[List[str]] = None
    if proj_scope:
        accessible_project_ids = [
            p["id"]
            async for p in db.projects.find(proj_scope, {"_id": 0, "id": 1})
        ]

    total_projects = (
        await db.projects.count_documents(proj_scope) if proj_scope
        else await db.projects.count_documents({})
    )

    exec_filter: Dict[str, Any] = {}
    if project_id:
        # If the user supplied a project_id, also gate it through the
        # accessible set so they can't probe arbitrary projects.
        if accessible_project_ids is not None and project_id not in accessible_project_ids:
            exec_filter["project_id"] = "__no_match__"
        else:
            exec_filter["project_id"] = project_id
    elif accessible_project_ids is not None:
        exec_filter["project_id"] = {"$in": accessible_project_ids}

    total_executions = await db.executions.count_documents(exec_filter)
    recent_executions = await db.executions.find(
        exec_filter, {"_id": 0}
    ).sort("started_at", -1).limit(100).to_list(100)

    passed = sum(e.get("passed", 0) for e in recent_executions)
    total = sum(e.get("total_cases", 0) for e in recent_executions)
    pass_rate = round(100 * passed / total) if total > 0 else 0
    recent_passed = sum(1 for e in recent_executions if e.get("status") == "passed")
    recent_failed = sum(1 for e in recent_executions if e.get("status") == "failed")

    timeline = [
        {"passed": e.get("passed", 0), "failed": e.get("failed", 0)}
        for e in recent_executions
    ]

    return {
        "projects_count": total_projects,
        "executions_count": total_executions,
        "recent_executions": recent_executions,
        "pass_rate": pass_rate,
        "recent_passed": recent_passed,
        "recent_failed": recent_failed,
        "timeline": timeline,
    }


# ============ User Preferences ============
@router.get("/user/prefs")
async def get_user_prefs(request: Request, x_user_id: Optional[str] = None):
    """Returns ``user_prefs`` for the caller.

    Identity resolution (in order):
      • ``X-User-Id`` header (legacy anon-id flow, kept for the
        Chrome extension and older clients);
      • ``request.state.user_id`` (canonical authenticated user from
        the JWT middleware).
    If neither is available, returns the empty default.
    """
    db = get_db()
    uid = x_user_id or getattr(request.state, "user_id", None)
    if not uid:
        return {"favorites": [], "theme": "light"}
    prefs = await db.user_prefs.find_one({"user_id": uid}, {"_id": 0})
    return prefs or {"favorites": [], "theme": "light"}


@router.put("/user/prefs")
async def update_user_prefs(body: UserPrefsIn, request: Request, x_user_id: Optional[str] = None):
    db = get_db()
    uid = x_user_id or getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(400, "X-User-Id header or authentication required")

    update_data = body.model_dump(exclude_none=True)
    if update_data:
        await db.user_prefs.update_one(
            {"user_id": uid},
            {"$set": update_data},
            upsert=True
        )

    prefs = await db.user_prefs.find_one({"user_id": uid}, {"_id": 0})
    return prefs or {"favorites": [], "theme": "light"}


# ============ System ============
@router.get("/system/browser-status")
async def system_browser_status():
    from browser_bootstrap import browser_state
    state = browser_state()
    return {
        "verified": state.get("verified", False),
        "tried_install": state.get("tried_install", False),
        "last_error": state.get("last_error"),
        "browsers_path": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
    }


@router.post("/system/browser-install")
async def system_browser_install():
    from browser_bootstrap import install_browser
    try:
        result = await install_browser()
        return result
    except Exception as e:
        raise HTTPException(500, f"Browser installation failed: {str(e)}")


@router.post("/system/browser-verify")
async def system_browser_verify():
    from browser_bootstrap import verify_browser
    try:
        result = await verify_browser()
        return result
    except Exception as e:
        return {"ok": False, "verified": False, "error": str(e)}


@router.get("/system/credits-status")
async def system_credits_status(request: Request):
    from llm_service import get_credits_status
    db = get_db()
    status = await get_credits_status(db, user_id=getattr(request.state, "user_id", None))
    return status


@router.post("/system/openrouter/test")
async def system_openrouter_test(request: Request):
    """Phase 7.5 — self-diagnose path for the Settings page.

    Hits OpenRouter's `/credits` (and `/key`) endpoints with whatever
    key the workspace currently has configured. Returns a structured
    verdict the frontend "Test connection" button shows inline:

      ok       → valid key, returns balance + model
      no_key   → no personal OR platform key configured
      invalid  → upstream rejected the key (401/403)
      error    → upstream timeout / network / other non-OK status

    This is a thin wrapper around the existing
    ``fetch_openrouter_credits`` plumbing so it reuses the 60 s cache;
    we do NOT do an additional probe call.
    """
    import os as _os
    from llm_service import fetch_openrouter_credits, get_settings
    db = get_db()
    settings = await get_settings(db, user_id=getattr(request.state, "user_id", None))
    personal = (settings.get("openrouter_api_key") or "").strip()
    platform = (_os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if personal:
        key, source = personal, "personal"
    elif platform:
        key, source = platform, "platform"
    else:
        return {
            "ok": False,
            "verdict": "no_key",
            "key_source": "none",
            "message": "No OpenRouter key configured.",
            "balance": None,
            "model": settings.get("model"),
        }

    credits = await fetch_openrouter_credits(key)
    if credits.get("ok"):
        return {
            "ok": True,
            "verdict": "valid",
            "key_source": source,
            "message": "Key is valid.",
            "balance": credits.get("balance"),
            "total_credits": credits.get("total_credits"),
            "total_usage": credits.get("total_usage"),
            "limit_remaining": credits.get("limit_remaining"),
            "model": settings.get("model"),
        }
    err = credits.get("error") or "Unknown error"
    invalid = "rejected" in err.lower() or "401" in err or "403" in err
    return {
        "ok": False,
        "verdict": "invalid" if invalid else "error",
        "key_source": source,
        "message": err,
        "balance": None,
        "model": settings.get("model"),
    }


# ============ Storage ============
@router.get("/storage/info")
async def storage_info():
    from test_runner import STORAGE
    return {
        "storage_path": str(STORAGE),
        "exists": STORAGE.exists(),
        "is_directory": STORAGE.is_dir() if STORAGE.exists() else False,
    }


@router.post("/storage/test-write")
async def storage_test_write(_admin: dict = Depends(require_admin)):
    from test_runner import STORAGE
    test_file = STORAGE / "_test_write.txt"
    try:
        test_file.write_text(f"Test write at {now_iso()}")
        content = test_file.read_text()
        test_file.unlink()
        return {"ok": True, "content": content}
    except Exception as e:
        raise HTTPException(500, f"Storage write test failed: {str(e)}")


@router.get("/storage/local/{key:path}")
async def storage_local(key: str, request: Request):
    from test_runner import STORAGE
    from rbac import resolve_project_for_user, _role_at_least

    file_path = STORAGE / key
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(404, "File not found")

    try:
        file_path.resolve().relative_to(STORAGE.resolve())
    except ValueError:
        raise HTTPException(403, "Access denied")

    # Artifact keys are typically <execution_id>/<case_id>/...
    parts = key.split("/")
    if parts and parts[0].startswith("exec_"):
        db = get_db()
        e = await db.executions.find_one({"id": parts[0]}, {"_id": 0, "project_id": 1})
        if not e:
            raise HTTPException(404, "File not found")
        _, role = await resolve_project_for_user(request, db, e["project_id"])
        if not _role_at_least(role, "viewer"):
            raise HTTPException(403, "Access denied")
    elif parts and parts[0] == "_baselines" and len(parts) >= 2:
        db = get_db()
        _, role = await resolve_project_for_user(request, db, parts[1])
        if not _role_at_least(role, "viewer"):
            raise HTTPException(403, "Access denied")
    else:
        raise HTTPException(403, "Access denied")

    return FileResponse(file_path)


# ============ Discoveries ============
@router.post("/discoveries/{disc_id}/accept")
async def accept_discovery(disc_id: str, request: Request):
    from utils.helpers import new_id
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    from plan_linter import auto_fix_plan, lint_plan

    require_csrf_if_cookie_auth(request)
    db = get_db()
    disc = await db.discoveries.find_one({"id": disc_id}, {"_id": 0})
    if not disc:
        raise HTTPException(404, "Discovery not found")
    project_id = disc.get("project_id")
    _, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    
    # Convert discovery to a test case and add it to the intended plan.
    project_id = disc.get("project_id")
    target_plan_id = disc.get("plan_id")
    plan = None
    if target_plan_id:
        plan = await db.test_plans.find_one(
            {"id": target_plan_id, "project_id": project_id},
            {"_id": 0},
        )
    if not plan:
        plan = await db.test_plans.find_one({"project_id": project_id, "active": True}, {"_id": 0})
    if not plan:
        plan = await db.test_plans.find_one({"project_id": project_id}, {"_id": 0})
    if not plan:
        raise HTTPException(400, "No plan found for this project")
    
    raw_steps = disc.get("steps", [])
    normalized_steps, normalization = normalize_discovery_steps(raw_steps)
    has_executable_case = bool(normalized_steps) or (disc.get("type") or "case") == "case"

    target_type = (disc.get("type") or "case").strip().lower()
    discovery_name = (disc.get("name") or "New Test Case").strip() or "New Test Case"
    if target_type == "module":
        target_module_name = (disc.get("module_name") or discovery_name).strip() or "Discovered"
        target_group_name = (disc.get("group_name") or "Default flow").strip() or "Default flow"
    elif target_type == "group":
        target_module_name = (disc.get("module_name") or "Discovered").strip() or "Discovered"
        target_group_name = (disc.get("group_name") or discovery_name).strip() or "Suggested cases"
    else:
        target_module_name = (disc.get("module_name") or "Discovered").strip() or "Discovered"
        target_group_name = (disc.get("group_name") or "Suggested cases").strip() or "Suggested cases"

    def _find_or_create_module(modules):
        for module in modules:
            if (module.get("name") or "").strip().lower() == target_module_name.lower():
                module.setdefault("groups", [])
                return module
        module = {
            "id": new_id("mod_"),
            "name": target_module_name,
            "groups": [],
        }
        modules.append(module)
        return module

    def _find_or_create_group(module):
        groups = module.setdefault("groups", [])
        for group in groups:
            if (group.get("name") or "").strip().lower() == target_group_name.lower():
                group.setdefault("cases", [])
                return group
        group = {
            "id": new_id("grp_"),
            "name": target_group_name,
            "cases": [],
        }
        groups.append(group)
        return group

    # Add to the suggested module/group, creating those containers if needed.
    if not plan.get("modules"):
        plan["modules"] = []
    module = _find_or_create_module(plan["modules"])
    new_case = None
    if has_executable_case:
        new_case = {
            "id": new_id("case_"),
            "name": discovery_name,
            "description": disc.get("description") or disc.get("rationale", ""),
            "priority": disc.get("priority", "medium"),
            "steps": normalized_steps,
            "created_at": now_iso(),
            "discovery_id": disc_id,
        }
        for key in ("semantic_role", "produces", "consumes", "depends_on"):
            if key in disc:
                new_case[key] = disc[key]
        group = _find_or_create_group(module)
        group.setdefault("cases", []).append(new_case)

    fixed_plan, autofix = auto_fix_plan(plan)
    health = lint_plan(fixed_plan)
    plan_set = {
        "modules": fixed_plan.get("modules", plan["modules"]),
        "shared_vars": fixed_plan.get("shared_vars", plan.get("shared_vars", {})),
        "updated_at": now_iso(),
    }
    
    await db.test_plans.update_one(
        {"id": plan["id"]},
        {"$set": plan_set}
    )
    
    # Mark discovery as accepted
    await db.discoveries.update_one(
        {"id": disc_id},
        {"$set": {
            "status": "accepted",
            "accepted_at": now_iso(),
            "accept_normalization": normalization,
            "accept_autofix": autofix,
            "accepted_case_id": new_case["id"] if new_case else None,
        }}
    )
    
    return {
        "ok": True,
        "case_id": new_case["id"] if new_case else None,
        "normalization": normalization,
        "autofix": autofix,
        "plan_health": health,
    }


@router.post("/discoveries/{disc_id}/reject")
async def reject_discovery(disc_id: str, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth

    require_csrf_if_cookie_auth(request)
    db = get_db()
    disc = await db.discoveries.find_one({"id": disc_id}, {"_id": 0})
    if not disc:
        raise HTTPException(404, "Discovery not found")
    _, role = await resolve_project_for_user(request, db, disc.get("project_id"))
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")
    
    await db.discoveries.update_one(
        {"id": disc_id},
        {"$set": {"status": "rejected", "rejected_at": now_iso()}}
    )
    
    return {"ok": True}


# ============ Cluster Fix Jobs ============
@router.get("/cluster-fix-jobs/{job_id}")
async def get_cluster_fix_job(job_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    job = await db.cluster_fix_jobs.find_one({"id": job_id}, {"_id": 0})
    if not job:
        raise HTTPException(404, "Cluster fix job not found")
    # Phase 9.1.5 — gate by membership in the job's project's org.
    if job.get("project_id"):
        await resolve_project_for_user(request, db, job["project_id"])
    return job


# ============ Integration Webhooks (W2-2) ============
# Inbound handlers for Jira/Linear (issue status changes -> close links)
# and GitHub (PR events -> trigger plan/run + feedback).
# Signature/secret verification + project-scoped mapping.
# Graduates the xfailed tests in test_iter38_phaseD_webhooks_http.py and
# enables c) "upon github/azure devops code commit / PR".

def _find_matching_branch_rule(branch: str, rules: list) -> dict:
    """Simple branch rule matcher for more smarts in webhooks (polish for W2-2).
    Supports glob patterns like 'feature/*', 'release/*' etc.
    """
    if not branch or not rules:
        return {}
    for r in rules:
        pat = r.get("pattern") or ""
        if not pat:
            continue
        # support * and ** roughly with fnmatch
        if fnmatch.fnmatch(branch, pat) or fnmatch.fnmatch(branch, pat.replace("**", "*")):
            return r
    return {}


async def _create_pr_triggered_execution(db, project: dict, plan: dict, metadata: dict) -> str:
    """Shared helper for GitHub/Azure PR webhooks to create execution (polish)."""
    exec_id = f"exec_{uuid.uuid4().hex[:12]}"
    exec_doc = {
        "id": exec_id,
        "project_id": project["id"],
        "plan_id": plan["id"],
        "plan_name": plan.get("name"),
        "status": "queued",
        "trigger": metadata.get("trigger", "pr_webhook"),
        "github": metadata.get("github", {}),
        "azure": metadata.get("azure", {}),
        "env_name": metadata.get("env_name", "Default"),
        "total_cases": 0,
        "passed": 0,
        "failed": 0,
        "created_at": now_iso(),
        "started_at": None,
        "finished_at": None,
    }
    await db.executions.insert_one(exec_doc)
    # Hand the execution to the worker queue — without this the doc sat
    # at status="queued" forever (no queue row → no worker ever claimed
    # it), so PR-triggered runs never actually started.
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines
    await enqueue_execution(
        db,
        execution_id=exec_id,
        project_id=project["id"],
        plan_id=plan.get("id"),
        parallelism=project.get("parallelism") or 1,
        requested_engines=normalize_engines(
            None, project_default=(project.get("browser_engine") or "chromium"),
        ),
    )
    return exec_id


# (unused _post helper removed for cleanliness after inlining feedback in _handle_github_pr_webhook)

@router.post("/integrations/jira/webhook")
async def jira_webhook(request: Request):
    from integrations.service import _log_error  # reuse error logging if present
    db = get_db()
    # Support secret via query param (common for Jira webhooks) or header
    secret = request.query_params.get("secret") or request.headers.get("X-Jira-Secret") or ""
    body = await request.body()
    payload = await request.json()

    # Find project that has a matching Jira integration secret for this webhook
    # (in real multi-tenant, we may look up by issue or have a global mapping;
    # for now we iterate small or use a token in future. Tests seed per-project.)
    # Simpler for W2-2: the tests post with the project's secret, we verify against
    # the project's integrations.jira secret (decrypted).
    # For this impl we expect the caller (test or real Jira) to target a project-aware URL
    # or we do best-effort lookup. To satisfy tests, we accept ?secret and find link first.

    issue = (payload.get("issue") or {})
    issue_id = str(issue.get("id") or "")
    issue_key = issue.get("key") or ""

    link = None
    if issue_id:
        link = await db.issue_links.find_one({"issue_id": issue_id}, {"_id": 0})
    if not link and issue_key:
        link = await db.issue_links.find_one({"issue_key": issue_key}, {"_id": 0})

    if not link:
        # Unknown issue — there is no project to verify a secret against,
        # so NOTHING can authenticate this call. Always 401 (identical for
        # "no secret", "wrong secret", and "issue doesn't exist") so the
        # route can't be used to probe which issue ids Greenlight tracks.
        raise HTTPException(401, "invalid secret or unknown issue")

    proj_id = link["project_id"]
    project = await db.projects.find_one({"id": proj_id}, {"_id": 0, "integrations": 1, "webhook_secret": 1})

    # v1.1.1 security pass — verification is now MANDATORY. The old check
    # (`if expected and secret and secret != expected`) only fired when the
    # caller volunteered a mismatching secret; omitting it entirely walked
    # straight through to the issue_links mutation.
    from crypto_service import decrypt_secret
    jira_cfg = (project or {}).get("integrations", {}).get("jira", {}) or {}
    enc = jira_cfg.get("secret") or jira_cfg.get("webhook_secret")
    expected = decrypt_secret(enc) if enc else (project or {}).get("webhook_secret")

    if not expected:
        raise HTTPException(
            400,
            "No webhook secret configured for this project's Jira integration — "
            "set one before pointing Jira webhooks here.",
        )
    import hmac as _hmac
    secret_ok = bool(secret) and _hmac.compare_digest(secret, expected)
    if not secret_ok:
        sig = request.headers.get("X-Hub-Signature-256") or request.headers.get("X-Jira-Signature")
        if not sig or not _verify_generic_secret(expected, body, sig):
            raise HTTPException(401, "invalid secret/signature")

    # Determine if this is a "closed/done" transition
    fields = (issue.get("fields") or {})
    status_name = (fields.get("status") or {}).get("name", "").lower()
    is_closed = status_name in ("done", "closed", "resolved")

    if is_closed and link.get("status") == "open":
        await db.issue_links.update_one(
            {"id": link["id"]},
            {"$set": {"status": "closed", "closed_at": now_iso(), "updated_at": now_iso(), "closed_by": "jira_webhook"}},
        )
        # optional: add comment via provider, but for inbound we just close the link
        return {"ok": True, "closed_link": link["id"]}

    return {"ok": True, "ignored": True, "link_status": link.get("status")}


@router.post("/integrations/linear/webhook")
async def linear_webhook(request: Request):
    db = get_db()
    # Linear uses webhook signature (HMAC) or secret token
    secret = request.query_params.get("secret") or request.headers.get("Linear-Delivery") or ""
    body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        payload = {}

    issue = payload.get("data") or payload.get("issue") or {}
    issue_id = str(issue.get("id") or issue.get("issueId") or "")
    issue_key = issue.get("key") or issue.get("identifier") or ""

    link = None
    if issue_id:
        link = await db.issue_links.find_one({"issue_id": issue_id}, {"_id": 0})
    if not link and issue_key:
        link = await db.issue_links.find_one({"issue_key": issue_key}, {"_id": 0})

    if not link:
        # Same posture as the Jira handler: no link → no project → nothing
        # to verify against → always 401, regardless of what was provided.
        raise HTTPException(401, "invalid signature or unknown issue")

    proj_id = link["project_id"]
    project = await db.projects.find_one({"id": proj_id}, {"_id": 0, "integrations": 1, "webhook_secret": 1})

    # v1.1.1 security pass — mandatory verification. Previously a project
    # with no Linear secret configured accepted ANY caller's mutation.
    from crypto_service import decrypt_secret
    lin_cfg = (project or {}).get("integrations", {}).get("linear", {}) or {}
    enc = lin_cfg.get("secret") or lin_cfg.get("webhook_secret")
    expected = decrypt_secret(enc) if enc else (project or {}).get("webhook_secret")

    if not expected:
        raise HTTPException(
            400,
            "No webhook secret configured for this project's Linear integration — "
            "set one before pointing Linear webhooks here.",
        )
    sig = request.headers.get("Linear-Signature") or request.headers.get("X-Hub-Signature-256")
    if not _verify_generic_secret(expected, body, sig or secret):
        raise HTTPException(401, "invalid signature")

    # Linear payload for issue update
    action = payload.get("action") or ""
    new_status = (issue.get("state") or {}).get("name", "").lower() if isinstance(issue.get("state"), dict) else str(issue.get("state") or "").lower()
    is_closed = "done" in new_status or "closed" in new_status or action == "issue.closed"

    if is_closed and link.get("status") == "open":
        await db.issue_links.update_one(
            {"id": link["id"]},
            {"$set": {"status": "closed", "closed_at": now_iso(), "updated_at": now_iso(), "closed_by": "linear_webhook"}},
        )
        return {"ok": True, "closed_link": link["id"]}

    return {"ok": True, "ignored": True}


def _verify_generic_secret(secret: str, payload: bytes, signature: str) -> bool:
    """Generic HMAC sha256 verify (used by Linear, some Jira setups, fallback)."""
    if not secret or not signature:
        return False
    try:
        import hmac, hashlib
        digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        # support sha256= prefix or raw
        candidate = signature
        if candidate.startswith("sha256="):
            candidate = candidate.split("=", 1)[1]
        return hmac.compare_digest(digest, candidate)
    except Exception:
        return False


# ============ GitHub Webhook (per-project + top-level duplicate support for polish) ============
async def _handle_github_pr_webhook(project: dict, payload: dict, body: bytes, sig: str, db, frontend_url: str) -> dict:
    """Core logic for GitHub PR webhooks, with branch rule smarts (W2-2 polish)."""
    from github_service import (
        verify_signature as gh_verify,
        post_check_and_comment,
    )
    secret = project.get("webhook_secret")
    if not secret:
        raise HTTPException(400, "No webhook_secret configured on project")

    if not gh_verify(secret, body, sig):
        raise HTTPException(401, "Invalid GitHub signature")

    pr = payload.get("pull_request") or {}
    action = payload.get("action", "")
    pr_number = pr.get("number") or payload.get("number")
    head = pr.get("head") or {}
    branch = head.get("ref", "")
    sha = head.get("sha", "")

    # Find plan with more branch rule smarts (polish)
    plan = None
    pr_plan_id = project.get("pr_plan_id")
    if pr_plan_id:
        plan = await db.test_plans.find_one({"id": pr_plan_id, "project_id": project["id"]}, {"_id": 0})
    if not plan:
        rules = project.get("branch_rules") or []
        rule = _find_matching_branch_rule(branch, rules)
        if rule and rule.get("plan_id"):
            plan = await db.test_plans.find_one({"id": rule["plan_id"], "project_id": project["id"]}, {"_id": 0})
    if not plan:
        plan = await db.test_plans.find_one({"project_id": project["id"], "active": True}, {"_id": 0})
    if not plan:
        plan = await db.test_plans.find_one({"project_id": project["id"]}, {"_id": 0})

    if not plan:
        raise HTTPException(400, "No test plan configured for this project (set pr_plan_id, branch_rules, or create an active plan)")

    exec_id = await _create_pr_triggered_execution(
        db, project, plan,
        {
            "trigger": "github_pr",
            "github": {
                "pr_number": pr_number,
                "branch": branch,
                "sha": sha,
                "action": action,
            },
            "env_name": "Default",
        }
    )

    # feedback
    token = None
    gh_cfg = (project.get("integrations") or {}).get("github") or {}
    if gh_cfg.get("token"):
        from crypto_service import decrypt_secret
        token = decrypt_secret(gh_cfg["token"])
    if token and pr_number:
        exec_doc = await db.executions.find_one({"id": exec_id}, {"_id": 0})
        asyncio.create_task(
            post_check_and_comment(
                token,
                gh_cfg.get("repo", ""),
                sha,
                pr_number,
                exec_doc or {"id": exec_id},
                frontend_url,
                project["id"],
            )
        )

    return {"ok": True, "execution_id": exec_id, "plan_id": plan["id"], "triggered": True, "pr": pr_number}


@router.post("/github/webhook/{project_id}")
async def github_webhook(project_id: str, request: Request):
    db = get_db()
    # GitHub posts here unauthenticated — the HMAC signature (verified
    # below against the project's webhook_secret) IS the auth. The
    # previous `resolve_project_for_user` call required a Greenlight
    # session, so every real GitHub delivery died with a 401.
    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        raise HTTPException(404, "Project not found")

    secret = project.get("webhook_secret")
    if not secret:
        raise HTTPException(400, "No webhook_secret configured on project. Use /webhook-info to set it.")

    body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256") or request.headers.get("X-Hub-Signature")
    event = request.headers.get("X-GitHub-Event", "")
    payload = await request.json()

    if event == "ping":
        return {"ok": True, "msg": "pong"}

    if event == "pull_request":
        frontend_url = os.environ.get("FRONTEND_PUBLIC_URL", "http://localhost:3000")
        return await _handle_github_pr_webhook(project, payload, body, sig, db, frontend_url)

    if event == "push":
        return await _handle_github_push_webhook(project, payload, body, sig, db)

    # Other events ignored for now (batch "bunch of PRs" could be check_suite etc.)
    if event in ("check_suite", "check_run") or payload.get("bunch_prs"):
        # basic batch support: acknowledge and suggest using digest or org usage for summary
        return {"ok": True, "event": event, "batch_note": "For bunch of PRs summaries, use project digest or org LLM usage + reports. Handler can be extended."}

    return {"ok": True, "event": event, "ignored": True}


async def _handle_github_push_webhook(project: dict, payload: dict, body: bytes, sig: str, db) -> dict:
    """v1.1.0 — change-driven testing on push. Analyzes the HEAD
    commit's incremental diff, optionally appends targeted cases, and
    runs on the branch-matched environment. Gated per-project by
    `commit_testing_enabled` (Settings → GitHub)."""
    from github_service import verify_signature as gh_verify

    secret = project.get("webhook_secret")
    if not secret:
        raise HTTPException(400, "No webhook_secret configured on project")
    if not gh_verify(secret, body, sig):
        raise HTTPException(401, "Invalid GitHub signature")

    if not project.get("commit_testing_enabled"):
        return {
            "ok": True, "event": "push", "ignored": True,
            "hint": "Enable commit testing in Project settings → GitHub to analyze and test pushes.",
        }

    from change_analysis import build_change_set_from_push, schedule_change_driven_testing
    change_set = await build_change_set_from_push(project, payload, single_commit=True)
    if not change_set.get("sha"):
        return {"ok": True, "event": "push", "ignored": True, "reason": "no head commit"}

    # Branch filtering: only process pushes to the watched branch if configured
    watch_branch = (project.get("watch_branch") or "").strip()
    push_branch = change_set.get("branch") or ""
    from git_watcher import _branch_matches
    if not _branch_matches(push_branch, watch_branch):
        return {
            "ok": True, "event": "push", "ignored": True,
            "reason": f"push branch '{push_branch}' does not match watched branch '{watch_branch}'",
        }

    schedule_change_driven_testing(db, project, change_set)
    return {
        "ok": True, "event": "push", "change_testing": "scheduled",
        "sha": change_set.get("sha"), "branch": change_set.get("branch"),
    }


# Top-level duplicate route support (polish for W2-2, as suggested)
@router.post("/github/webhook")
async def github_webhook_top_level(request: Request):
    """Supports the legacy/top-level /api/github/webhook route (duplicate in comments).
    Looks up project by repository.full_name from payload (matches github_repo on project).
    """
    body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256") or request.headers.get("X-Hub-Signature")
    event = request.headers.get("X-GitHub-Event", "")
    payload = await request.json()

    if event == "ping":
        return {"ok": True, "msg": "pong"}

    repo_full = (payload.get("repository") or {}).get("full_name", "")
    if not repo_full:
        raise HTTPException(400, "top-level github webhook requires repository.full_name in payload or use per-project URL")

    db = get_db()
    project = await db.projects.find_one({"github_repo": repo_full}, {"_id": 0})
    if not project:
        raise HTTPException(404, f"no project with github_repo matching {repo_full}")

    if event == "pull_request":
        frontend_url = os.environ.get("FRONTEND_PUBLIC_URL", "http://localhost:3000")
        return await _handle_github_pr_webhook(project, payload, body, sig, db, frontend_url)

    if event == "push":
        return await _handle_github_push_webhook(project, payload, body, sig, db)

    if event in ("check_suite", "check_run") or payload.get("bunch_prs"):
        return {"ok": True, "event": event, "batch_note": "batch/bunch PR summary support - see org usage and digests for reports."}

    return {"ok": True, "event": event, "ignored": True, "repo": repo_full}


# ============ Azure DevOps basic support (richer Azure for W2-2 polish) ============
@router.post("/integrations/azure/webhook/{project_id}")
async def azure_webhook(project_id: str, request: Request):
    """Basic Azure DevOps PR webhook support for c) (polish).
    Similar structure to GitHub. Uses secret query/header for verify.
    Payloads differ: resource.pullRequest.sourceRefName , eventType git.pullrequest.*
    """
    db = get_db()
    # Azure Service Hooks post unauthenticated — the shared secret is
    # the auth (same posture as the GitHub webhook). No session lookup.
    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        raise HTTPException(404, "Project not found")

    expected = project.get("webhook_secret")
    if not expected:
        raise HTTPException(400, "No webhook_secret configured on project. Use /webhook-info to set it.")

    body = await request.body()
    provided = (
        request.query_params.get("secret")
        or request.headers.get("X-Azure-Signature")
        or ""
    )
    if not provided:
        # Azure's native option is Basic auth on the Service Hook URL —
        # the password half must match the project secret.
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Basic "):
            try:
                import base64 as _b64
                decoded = _b64.b64decode(auth[6:]).decode("utf-8", "ignore")
                provided = decoded.split(":", 1)[1] if ":" in decoded else decoded
            except Exception:
                provided = ""
    import hmac as _hmac
    if not provided or (
        not _hmac.compare_digest(provided, expected)
        and not _verify_generic_secret(expected, body, provided)
    ):
        raise HTTPException(401, "invalid azure secret/signature")

    payload = await request.json()
    event_type = payload.get("eventType", "") or payload.get("event", "")
    resource = payload.get("resource", {}) or {}
    pr = resource.get("pullRequest", {}) or resource
    branch = pr.get("sourceRefName", "").replace("refs/heads/", "")
    pr_id = pr.get("pullRequestId") or pr.get("id") or pr.get("pullRequest", {}).get("pullRequestId")

    if "pullrequest" in str(event_type).lower() or "pull_request" in str(event_type).lower():
        # use same plan selection + exec creation
        plan = None
        pr_plan_id = project.get("pr_plan_id")
        if pr_plan_id:
            plan = await db.test_plans.find_one({"id": pr_plan_id, "project_id": project["id"]}, {"_id": 0})
        if not plan:
            rules = project.get("branch_rules") or []
            rule = _find_matching_branch_rule(branch, rules)
            if rule and rule.get("plan_id"):
                plan = await db.test_plans.find_one({"id": rule["plan_id"], "project_id": project["id"]}, {"_id": 0})
        if not plan:
            plan = await db.test_plans.find_one({"project_id": project["id"], "active": True}, {"_id": 0})
        if not plan:
            plan = await db.test_plans.find_one({"project_id": project["id"]}, {"_id": 0})

        if not plan:
            return {"ok": False, "msg": "no plan for azure pr"}

        exec_id = await _create_pr_triggered_execution(
            db, project, plan,
            {
                "trigger": "azure_pr",
                "azure": {
                    "pr_id": pr_id,
                    "branch": branch,
                    "event": event_type,
                },
                "env_name": "Default",
            }
        )
        return {"ok": True, "execution_id": exec_id, "plan_id": plan.get("id"), "pr": pr_id}

    # v1.1.0 — change-driven testing on Azure pushes. Azure Service
    # Hooks embed commit ids + comments (no patches); the analyzer
    # works from messages + file lists when patches are unavailable.
    if "git.push" in str(event_type).lower():
        if not project.get("commit_testing_enabled"):
            return {
                "ok": True, "event": event_type, "ignored": True,
                "hint": "Enable commit testing in Project settings to analyze and test pushes.",
            }
        commits = resource.get("commits") or []
        ref_updates = resource.get("refUpdates") or []
        push_branch = ""
        if ref_updates:
            push_branch = (ref_updates[0].get("name") or "").replace("refs/heads/", "")
        head = commits[0] if commits else {}
        change_set = {
            "source": "azure_push",
            "repo": ((resource.get("repository") or {}).get("name")) or "",
            "branch": push_branch,
            "sha": head.get("commitId") or "",
            "shas": [c.get("commitId") for c in commits[:20] if c.get("commitId")],
            "message": "\n".join(
                (c.get("comment") or "").split("\n")[0][:200] for c in commits[:20]
            ),
            "files": [],
        }
        if not change_set["sha"]:
            return {"ok": True, "event": event_type, "ignored": True, "reason": "no commits"}
        from change_analysis import schedule_change_driven_testing
        schedule_change_driven_testing(db, project, change_set)
        return {"ok": True, "event": event_type, "change_testing": "scheduled",
                "sha": change_set["sha"], "branch": push_branch}

    return {"ok": True, "event": event_type, "ignored": True}


# ============ Change-driven testing (v1.1.0, manual trigger) ============

@router.post("/projects/{project_id}/change-testing")
async def trigger_change_testing(project_id: str, request: Request):
    """Manually analyze + test a commit, a batch of commits, a PR, or a
    base...head range. Body (all optional, pick one source):
      { "shas": ["abc123", ...] }           — specific commit(s)
      { "pr_number": 42 }                    — a pull request
      { "base": "main", "head": "feat-x" }  — compare range
      { "recent": 5, "branch": "develop" }  — last N commits on a branch
    Plus: { "env_id": "...", "update_plan": true|false }.
    Runs in the background; poll GET /projects/{id}/change-analyses.
    """
    from rbac import resolve_project_for_user, _role_at_least
    from change_analysis import (
        resolve_github_token, schedule_change_driven_testing,
    )
    from github_service import (
        fetch_commit_changes, fetch_pr_changes, fetch_compare_changes,
        fetch_recent_commits,
    )

    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")

    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}

    repo = "".join((project.get("github_repo") or "").split())
    token = resolve_github_token(project)
    if not token or not repo:
        raise HTTPException(
            400,
            "Project needs github_repo and a GitHub token configured "
            "(Settings → GitHub) to fetch commit diffs.",
        )

    change_set = None
    if body.get("pr_number"):
        change_set = await fetch_pr_changes(token, repo, int(body["pr_number"]))
        if change_set:
            change_set["source"] = "github_pr_manual"
    elif body.get("base") and body.get("head"):
        change_set = await fetch_compare_changes(token, repo, str(body["base"]), str(body["head"]))
        if change_set:
            change_set["source"] = "github_range"
            change_set["branch"] = str(body["head"])
    elif body.get("shas"):
        shas = [str(s) for s in body["shas"]][:10]
        files, msgs = [], []
        for sha in shas:
            c = await fetch_commit_changes(token, repo, sha)
            if c:
                msgs.append(c.get("message") or "")
                files.extend(c.get("files") or [])
        if files or msgs:
            change_set = {
                "source": "github_batch",
                "sha": shas[0], "shas": shas,
                "message": "\n".join(msgs), "files": files,
            }
    else:
        n = max(1, min(int(body.get("recent") or 1), 10))
        commits = await fetch_recent_commits(token, repo, branch=body.get("branch"), limit=n)
        if commits:
            files, msgs = [], []
            for c in commits:
                rich = await fetch_commit_changes(token, repo, c["sha"])
                if rich:
                    msgs.append(rich.get("message") or "")
                    files.extend(rich.get("files") or [])
            change_set = {
                "source": "github_recent",
                "branch": body.get("branch") or "",
                "sha": commits[0]["sha"],
                "shas": [c["sha"] for c in commits],
                "message": "\n".join(msgs), "files": files,
            }

    if not change_set:
        raise HTTPException(404, "Couldn't fetch any changes from GitHub for that request.")
    change_set.setdefault("repo", repo)

    schedule_change_driven_testing(
        db, project, change_set,
        requested_by=getattr(request.state, "user_id", None),
        env_id=body.get("env_id"),
        update_plan=body.get("update_plan"),
    )
    return {
        "ok": True, "scheduled": True,
        "source": change_set["source"],
        "shas": change_set.get("shas") or [],
        "files": len(change_set.get("files") or []),
    }


@router.get("/projects/{project_id}/change-analyses")
async def list_change_analyses(project_id: str, request: Request, limit: int = 20):
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)

    query = {
        "project_id": project_id,
        "source": {"$nin": ["local_git", "LOCAL_GIT"]}
    }

    watch_branch: str = (project.get("watch_branch") or "").strip()
    if watch_branch:
        wb_clean = watch_branch.removeprefix("refs/heads/").strip()
        query["$or"] = [
            {"branch": wb_clean},
            {"branch": f"refs/heads/{wb_clean}"},
            {"branch": {"$regex": f"^refs/heads/{wb_clean}$", "$options": "i"}},
            {"branch": {"$regex": f"^{wb_clean}$", "$options": "i"}},
        ]

    rows = await db.change_analyses.find(
        query, {"_id": 0},
    ).sort("created_at", -1).to_list(max(1, min(int(limit or 20), 100)))
    return {"analyses": rows}


# ============ Managed-cloud waitlist (v1.1.x, P1 item 5) ============

@router.post("/waitlist")
async def join_waitlist(request: Request):
    """Public email capture for the managed-cloud waitlist — a demand
    signal before any multi-tenant cloud is built. Body: {email, note?}.
    Idempotent per email; per-IP rate-limited via the existing Mongo
    sliding-window limiter so it can't be used as a write amplifier."""
    import re as _re

    db = get_db()
    try:
        body = await request.json()
    except Exception:
        body = {}
    email = (body.get("email") or "").strip().lower() if isinstance(body, dict) else ""
    if not _re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", email) or len(email) > 254:
        raise HTTPException(400, "A valid email is required")

    from rate_limit import check_rate_limit
    ip = (request.client.host if request.client else "") or "unknown"
    decision = await check_rate_limit(
        db, user_id=f"waitlist:{ip}", bucket="waitlist", limit=5, window_seconds=3600,
    )
    if not decision.allowed:
        raise HTTPException(429, "Too many signups from this address — try again later.")

    note = ""
    if isinstance(body, dict):
        note = str(body.get("note") or "")[:500]
    await db.waitlist.update_one(
        {"email": email},
        {
            "$setOnInsert": {"email": email, "created_at": now_iso(), "source": "pricing"},
            "$set": {"updated_at": now_iso(), **({"note": note} if note else {})},
        },
        upsert=True,
    )
    return {"ok": True}


# ============ Digest ============
@router.post("/digest/global/test")
async def digest_global_test(_admin: dict = Depends(require_admin)):
    from digest_service import send_global_digest
    try:
        result = await send_global_digest(test_mode=True)
        return {"ok": True, "result": result}
    except Exception as e:
        raise HTTPException(500, f"Global digest test failed: {str(e)}")


# ============ Changelog ============
@router.get("/changelog")
async def get_changelog():
    import re
    # Prefer the root canonical CHANGELOG.md; fall back to the
    # legacy memory/CHANGELOG.md path for one release while older
    # forks catch up.
    repo_root = Path(__file__).parent.parent.parent
    for candidate in (repo_root / "CHANGELOG.md", repo_root / "memory" / "CHANGELOG.md"):
        if candidate.exists():
            changelog_path = candidate
            break
    else:
        return {"versions": []}

    content = changelog_path.read_text(encoding="utf-8")
    versions = []
    current_version = None
    current_entry = None
    current_kac_kind: str | None = None  # set when inside a Keep-a-Changelog "### Added/Changed/..." block

    KAC_KINDS = {
        "added": "new",
        "changed": "other",
        "fixed": "fix",
        "removed": "other",
        "security": "fix",
        "deprecated": "other",
    }

    for raw in content.split("\n"):
        line = raw.rstrip()

        # Match version header in both styles:
        #   ## [1.53] - 2026-05-28          (Keep a Changelog)
        #   ## v1.53 — 2026-05-28           (legacy narrative)
        #   ## [Unreleased]
        m_kac = re.match(r"^##\s+\[([^\]]+)\](?:\s*[-—]\s*(\d{4}-\d{2}-\d{2}))?", line)
        m_legacy = re.match(r"^##\s+v?([\d.]+)\s*(?:[-—]\s*(\d{4}-\d{2}-\d{2}))?", line)
        m_ver = m_kac or m_legacy
        if m_ver:
            if current_entry and current_version:
                current_version["entries"].append(current_entry)
                current_entry = None
            if current_version:
                versions.append(current_version)
            current_version = {
                "version": m_ver.group(1),
                "date": (m_ver.group(2) if m_ver.lastindex and m_ver.lastindex >= 2 else "") or "",
                "entries": [],
            }
            current_kac_kind = None
            continue

        if current_version is None:
            continue

        # Keep-a-Changelog sub-section header: "### Added"
        m_sub = re.match(r"^###\s+(Added|Changed|Fixed|Removed|Security|Deprecated)\s*$", line, re.IGNORECASE)
        if m_sub:
            if current_entry:
                current_version["entries"].append(current_entry)
                current_entry = None
            current_kac_kind = KAC_KINDS[m_sub.group(1).lower()]
            continue

        # Keep-a-Changelog bullet entry inside a sub-section.
        m_bullet = re.match(r"^-\s+(.*)", line)
        if m_bullet and current_kac_kind is not None:
            if current_entry:
                current_version["entries"].append(current_entry)
            current_entry = {"kind": current_kac_kind, "text": m_bullet.group(1).strip()}
            continue

        # Legacy narrative "**Kind ...**" line at start of a paragraph.
        kind_match = re.match(
            r"^\*\*(New|Fix|UX|Note|Feat|Bug|Breaking|Improvement)\b",
            line.strip(),
            re.IGNORECASE,
        )
        if kind_match:
            if current_entry:
                current_version["entries"].append(current_entry)
            raw_kind = kind_match.group(1).strip().lower()
            if raw_kind in ("feat",):
                raw_kind = "new"
            if raw_kind in ("bug",):
                raw_kind = "fix"
            if raw_kind in ("improvement", "note"):
                raw_kind = "other"
            text = re.sub(r"^\*\*|[\* ]*\*\*\.?$", "", line.strip()).strip()
            text = re.sub(r"^(New|Fix|UX|Note|Feat|Bug|Breaking|Improvement)\s*[-—]*\s*", "", text).strip()
            current_entry = {"kind": raw_kind, "text": text}
            continue

        # Continuation of an existing entry (multi-line description).
        if current_entry and line.strip():
            current_entry["text"] = (
                current_entry["text"] + " " + line.strip()
            ).strip()

    if current_entry and current_version:
        current_version["entries"].append(current_entry)
    if current_version:
        versions.append(current_version)

    return {"versions": versions}


# ============ Project Templates ============
@router.get("/project-templates")
async def list_project_templates():
    """Chunk D — single source of truth is now
    `backend/project_templates.PROJECT_TEMPLATES` (the same list
    `materialize_template_plan` reads). The legacy Mongo
    `project_templates` collection was empty in every deployed pod
    we checked, so the previous route returned `{"templates": []}`
    and the UI showed an empty dropdown. The static list is
    versioned-in-code and travels with releases — exactly the
    immutable surface a starter-template catalog wants."""
    from project_templates import list_templates
    return {"templates": list_templates()}


@router.get("/project-templates/{template_id}")
async def get_project_template(template_id: str):
    from project_templates import get_template
    template = get_template(template_id)
    if not template:
        raise HTTPException(404, "Template not found")
    return template


# ============ Schedule ============
@router.get("/schedule/options")
async def get_schedule_options():
    return {
        "options": [
            {"value": "manual", "label": "Manual only"},
            {"value": "hourly", "label": "Every hour"},
            {"value": "daily", "label": "Daily"},
            {"value": "weekly", "label": "Weekly"},
            {"value": "monthly", "label": "Monthly"},
        ]
    }


# ============ SEO ============
@router.get("/seo/robots.txt", include_in_schema=False)
async def seo_robots_txt():
    content = """User-agent: *
Allow: /
Sitemap: /api/seo/sitemap.xml
"""
    return Response(content=content, media_type="text/plain")


@router.get("/seo/sitemap.xml", include_in_schema=False)
async def seo_sitemap_xml(request: Request):
    base_url = str(request.base_url).rstrip("/")
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{base_url}/</loc>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>{base_url}/dashboard</loc>
    <changefreq>hourly</changefreq>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>{base_url}/projects</loc>
    <changefreq>daily</changefreq>
    <priority>0.9</priority>
  </url>
</urlset>"""
    return Response(content=content, media_type="application/xml")


# ============ Admin ============
@router.get("/admin/workers")
async def admin_workers(_admin: dict = Depends(require_admin)):
    """Phase 7.1 — was a 500 (ImportError on a function name that no
    longer exists in runner.queue). Now returns `pool_snapshot(db)`
    which is the actual public API, and wraps the result in
    serialize_mongo() so an ObjectId can't leak through the worker
    docs."""
    from runner.queue import pool_snapshot
    from routes.dependencies import get_db
    from utils.mongo_serialize import serialize_mongo
    try:
        snap = await pool_snapshot(get_db())
        return serialize_mongo({"workers": snap})
    except Exception as e:  # noqa: BLE001
        return {"workers": {"alive": 0, "total": 0, "details": []}, "error": str(e)}


# ============ Device Presets ============
@router.get("/devices")
async def list_devices():
    from runner.device_presets import list_devices as _list_devices
    return {"devices": _list_devices()}


# ============ Root ============
@router.get("/")
async def root():
    return {
        "name": "Greenlight QA Bot API",
        "version": _GREENLIGHT_VERSION,
        "status": "running",
        "timestamp": now_iso()
    }
