"""Project CRUD routes."""
import logging
import time
from fastapi import APIRouter, HTTPException, Request, Header
from typing import Dict, Any, Optional, List

from routes.dependencies import get_db
from models.schemas import ProjectIn, ProjectUpdate
from utils.helpers import now_iso, new_id, _mask_project, _resolve_plan
from scheduler import compute_next_run

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/projects")
async def list_projects(request: Request, limit: int = 500, cursor: Optional[str] = None):
    """List the projects visible to the caller.

    Phase 7.1 — Bug #10. Rewritten from a per-project N+1 (which 502'd at
    the gateway after ~60 s on dev DBs with ≥100 projects) to **three
    bulk queries** then dict-merge in Python:

      1. Find all projects matching the user's filter (already O(1)).
      2. One aggregation across `executions` to grab the latest
         execution per project_id in a single round-trip.
      3. One `find({"project_id": {"$in": [...]}})` against `test_plans`
         to count cases without re-issuing per-project queries.

    The handler instruments itself with `[bug10] N=… mongo_ms=…
    serialize_ms=…` so we can spot regressions in logs.

    Pagination is opt-in (cursor-based). Default behaviour preserved
    (returns up to 500 projects matching the filter, newest first) so
    no existing client breaks.
    """
    t0 = time.perf_counter()
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    user_role = getattr(request.state, "user_role", "user")
    query: Dict[str, Any] = {}
    if user_role != "admin" and user_id:
        # Phase 9.1 — org-scoped listing.
        # Previously this query scoped by `user_id`/`created_by` only,
        # which meant users invited to a shared org could not see that
        # org's projects in the list view (the single-project route
        # was fine because `resolve_project_for_user` already checks
        # org membership). The fix: union "projects I created" with
        # "projects in any org I'm a member of". Both fields are
        # individually indexed (`org_id` was added in Phase 7.1).
        org_rows = (
            await db.org_members.find({"user_id": user_id}, {"_id": 0, "org_id": 1})
            .to_list(200)
        )
        my_org_ids = [r["org_id"] for r in org_rows if r.get("org_id")]
        scope_clauses: List[Dict[str, Any]] = [
            {"user_id": user_id},
            {"created_by": user_id},
        ]
        if my_org_ids:
            scope_clauses.append({"org_id": {"$in": my_org_ids}})
        query = {"$or": scope_clauses}
    # Cursor pagination (opt-in via ?cursor=<last_id>): treats the cursor
    # as the `id` of the last project the client already has and asks
    # Mongo for everything older than it (sorted by created_at desc).
    if cursor:
        anchor = await db.projects.find_one({"id": cursor}, {"_id": 0, "created_at": 1})
        if anchor and anchor.get("created_at"):
            query = {"$and": [query or {}, {"created_at": {"$lt": anchor["created_at"]}}]}

    page_size = max(1, min(int(limit or 500), 500))

    t_mongo_start = time.perf_counter()
    items: List[dict] = (
        await db.projects.find(query, {"_id": 0})
        .sort("created_at", -1)
        .to_list(page_size)
    )
    project_ids = [p["id"] for p in items]

    async def _fetch_latest_executions() -> Dict[str, dict]:
        if not project_ids:
            return {}
        pipeline = [
            {"$match": {"project_id": {"$in": project_ids}}},
            {"$sort": {"started_at": -1}},
            {
                "$group": {
                    "_id": "$project_id",
                    "doc": {"$first": "$$ROOT"},
                }
            },
        ]
        out: Dict[str, dict] = {}
        async for row in db.executions.aggregate(pipeline):
            doc = row.get("doc") or {}
            doc.pop("_id", None)
            out[row["_id"]] = doc
        return out

    async def _fetch_plans() -> Dict[str, Dict[str, int]]:
        if not project_ids:
            return {}
        plans = (
            await db.test_plans.find(
                {"project_id": {"$in": project_ids}},
                {"_id": 0, "id": 1, "project_id": 1, "modules": 1},
            ).to_list(None)
        )
        plans_by_pid: Dict[str, Dict[str, int]] = {}
        for plan in plans:
            pid = plan.get("project_id")
            if not pid:
                continue
            cc = sum(
                len(g.get("cases", []))
                for m in plan.get("modules", [])
                for g in m.get("groups", [])
            )
            plans_by_pid.setdefault(pid, {})[plan.get("id") or "__unknown__"] = cc
        return plans_by_pid

    # Run the two follow-up queries CONCURRENTLY — they share no data,
    # so the wire-latency to Atlas (the dominant cost in dev) is hidden.
    import asyncio as _aio
    last_exec_by_pid, plans_by_pid = await _aio.gather(
        _fetch_latest_executions(), _fetch_plans()
    )

    case_count_by_pid: Dict[str, int] = {pid: 0 for pid in project_ids}
    for p in items:
        pid = p["id"]
        mapping = plans_by_pid.get(pid) or {}
        if not mapping:
            continue
        apid = p.get("active_plan_id")
        if apid and apid in mapping:
            case_count_by_pid[pid] = mapping[apid]
        elif len(mapping) == 1:
            case_count_by_pid[pid] = next(iter(mapping.values()))
        else:
            case_count_by_pid[pid] = 0
    mongo_ms = int((time.perf_counter() - t_mongo_start) * 1000)

    t_serialize_start = time.perf_counter()
    out = []
    for p in items:
        p["last_execution"] = last_exec_by_pid.get(p["id"])
        p["case_count"] = case_count_by_pid.get(p["id"], 0)
        out.append(_mask_project(p))
    serialize_ms = int((time.perf_counter() - t_serialize_start) * 1000)

    total_ms = int((time.perf_counter() - t0) * 1000)
    log.info(
        "[bug10] N=%d mongo_ms=%d serialize_ms=%d total_ms=%d",
        len(items), mongo_ms, serialize_ms, total_ms,
    )
    return out


@router.post("/projects")
async def create_project(
    p: ProjectIn,
    request: Request,
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
):
    from crypto_service import encrypt_secret
    from url_validation import allow_localhost_urls, validate_target_url

    db = get_db()
    owner_id = getattr(request.state, "user_id", None) or (x_user_id or "").strip() or None
    validated_url = validate_target_url(p.url, allow_localhost=allow_localhost_urls())
    doc = {
        "id": new_id("proj_"),
        "name": p.name,
        "description": p.description,
        "url": validated_url,
        "tech_stack": p.tech_stack,
        "auth_creds": p.auth_creds,
        "notes": p.notes,
        "test_data_hints": p.test_data_hints or "",
        "github_repo": "".join((p.github_repo or "").split()),
        "github_token": encrypt_secret(p.github_token or ""),
        "webhook_secret": encrypt_secret(p.webhook_secret or ""),

        "preview_url_template": p.preview_url_template or "",
        "schedule": p.schedule or "off",
        "next_scheduled_run_at": compute_next_run(p.schedule or "off"),
        "self_heal_enabled": bool(p.self_heal_enabled if p.self_heal_enabled is not None else True),
        "self_heal_retry_budget": int(p.self_heal_retry_budget or 1),
        "pr_plan_id": p.pr_plan_id or None,
        "notify_enabled": bool(p.notify_enabled),
        "notify_webhook_url": p.notify_webhook_url or "",
        "notify_threshold": int(p.notify_threshold or 5),
        "notify_routes": p.notify_routes or [],
        "digest_frequency": p.digest_frequency or "off",
        "digest_recipients": p.digest_recipients or "",
        "auth_type": (p.auth_type or "none"),
        "auth_login_url": p.auth_login_url or "",
        "auth_username": p.auth_username or "",
        "auth_password": encrypt_secret(p.auth_password or ""),
        "auth_username_selector": p.auth_username_selector or "",
        "auth_password_selector": p.auth_password_selector or "",
        "auth_submit_selector": p.auth_submit_selector or "",
        "auth_success_indicator": p.auth_success_indicator or "",
        "auth_bearer_token": encrypt_secret(p.auth_bearer_token or ""),
        "auth_bearer_header": p.auth_bearer_header or "Authorization",
        "branch_rules": p.branch_rules or [],
        "browser_engine": (p.browser_engine or "chromium"),
        "auto_discovery_signup": bool(p.auto_discovery_signup if p.auto_discovery_signup is not None else True),
        "parallelism": max(1, min(16, int(p.parallelism or 1))),
        "openrouter_api_key": encrypt_secret(p.openrouter_api_key or ""),
        "model": (p.model or "").strip(),
        "vision_model": (p.vision_model or "").strip(),
        "user_id": owner_id,
        "created_by": owner_id,
        "created_at": now_iso(),
    }
    try:
        from tenancy import ensure_default_org_for_user
        if owner_id:
            owner = await db.users.find_one({"id": owner_id}, {"_id": 0})
            if owner:
                org_id = await ensure_default_org_for_user(db, owner)
                doc["org_id"] = org_id
    except Exception:
        pass

    # Chunk C2 — wire `template_id` into project creation.
    # `project_templates.materialize_template_plan` already exists
    # (Phase H-1) but `create_project` was silently dropping the
    # field; this lights it up. 404 on unknown id; null/unset is a
    # no-op (regression-tested).
    if p.template_id:
        from project_templates import materialize_template_plan
        plan = materialize_template_plan(
            template_id=p.template_id,
            project_id=doc["id"],
            target_url=p.url or "",
        )
        if plan is None:
            raise HTTPException(
                status_code=404,
                detail=f"template_id={p.template_id!r} not found",
            )
        # Inherit the org_id so the plan is tenant-scoped alongside
        # the project, then stamp the wire-up on the project doc so
        # the UI can render "Created from {{template}}" provenance.
        if doc.get("org_id"):
            plan["org_id"] = doc["org_id"]
        plan["user_id"] = owner_id
        await db.test_plans.insert_one(plan)
        doc["active_plan_id"] = plan["id"]
        doc["from_template"] = p.template_id

    await db.projects.insert_one(doc)
    doc.pop("_id", None)
    return _mask_project(doc)


@router.get("/projects/{project_id}")
async def get_project(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    p, _role = await resolve_project_for_user(request, db, project_id)
    return _mask_project(p)


@router.patch("/projects/{project_id}")
async def update_project(project_id: str, patch: ProjectUpdate, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    db = get_db()
    require_csrf_if_cookie_auth(request)
    proj, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")
    from crypto_service import encrypt_secret
    from url_validation import allow_localhost_urls, validate_target_url

    upd = {k: v for k, v in patch.model_dump().items() if v is not None}
    if "github_repo" in upd:
        upd["github_repo"] = "".join((upd["github_repo"] or "").split())
    if "url" in upd:
        upd["url"] = validate_target_url(upd["url"], allow_localhost=allow_localhost_urls())
    if "github_token" in upd:
        if upd["github_token"] == "":
            upd.pop("github_token", None)
        else:
            upd["github_token"] = encrypt_secret(upd["github_token"])
    if "webhook_secret" in upd:
        if upd["webhook_secret"] == "":
            upd.pop("webhook_secret", None)
        else:
            upd["webhook_secret"] = encrypt_secret(upd["webhook_secret"])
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
    if "openrouter_api_key" in upd:
        upd["openrouter_api_key"] = encrypt_secret(upd["openrouter_api_key"] or "")
    if "model" in upd:
        upd["model"] = (upd["model"] or "").strip()
    if "vision_model" in upd:
        raw_vision_model = (upd["vision_model"] or "").strip()
        upd["vision_model"] = "" if raw_vision_model.lower() == "auto" else raw_vision_model
    if "schedule" in upd:
        upd["next_scheduled_run_at"] = compute_next_run(upd["schedule"])
    if upd:
        await db.projects.update_one({"id": project_id}, {"$set": upd})
    return await get_project(project_id, request)


@router.get("/projects/{project_id}/reveal-secrets")
async def reveal_project_secrets(project_id: str, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    proj, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin role (you are {role})")

    from crypto_service import decrypt_secret
    raw_token = proj.get("github_token") or ""
    token = decrypt_secret(raw_token) if raw_token else ""

    raw_secret = proj.get("webhook_secret") or ""
    secret = decrypt_secret(raw_secret) if raw_secret else ""

    return {
        "github_token": token,
        "webhook_secret": secret,
    }



@router.delete("/projects/{project_id}")
async def delete_project(project_id: str, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    from auth import require_csrf_if_cookie_auth
    from audit import audit
    db = get_db()
    require_csrf_if_cookie_auth(request)
    proj, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "owner"):
        raise HTTPException(403, f"Forbidden — only org owners can delete a project (you are {role})")
    exec_ids = [
        e["id"]
        async for e in db.executions.find({"project_id": project_id}, {"_id": 0, "id": 1})
    ]
    await db.projects.delete_one({"id": project_id})
    await db.test_plans.delete_many({"project_id": project_id})
    await db.executions.delete_many({"project_id": project_id})
    if exec_ids:
        await db.case_runs.delete_many({"execution_id": {"$in": exec_ids}})
    await db.discoveries.delete_many({"project_id": project_id})
    await audit(
        db, action="project.deleted",
        org_id=proj.get("org_id"),
        resource_type="project", resource_id=project_id,
        before={"name": proj.get("name"), "url": proj.get("url")},
        request=request,
    )
    return {"ok": True}
