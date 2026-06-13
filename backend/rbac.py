"""Phase G-1 — RBAC enforcement helpers.

* `require_role(min_role)` is a FastAPI dependency factory.
* `resolve_project_for_user` / `resolve_org_for_user` return (doc, role)
  or raise 404 (NOT 403) so cross-org access doesn't leak existence.
* Superadmin bypass (`is_superadmin: True` flag on user) for
  cross-org support flows (CS / customer analytics).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, Request

from tenancy import ROLE_ORDER


def _role_at_least(actual: Optional[str], required: str) -> bool:
    if actual is None:
        return False
    return ROLE_ORDER.get(actual, -1) >= ROLE_ORDER.get(required, 999)


async def get_request_user(request: Request, db) -> Dict[str, Any]:
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(401, "Not authenticated")
    user = await db.users.find_one({"id": uid}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(401, "User not found")
    return user


async def get_org_role(request: Request, db, org_id: str) -> Optional[str]:
    """Return the requesting user's role in `org_id`, or None."""
    if not org_id:
        return None
    cache = getattr(request.state, "org_roles", None)
    if cache and org_id in cache:
        return cache[org_id]
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return None
    m = await db.org_members.find_one(
        {"org_id": org_id, "user_id": uid}, {"_id": 0, "role": 1},
    )
    role = (m or {}).get("role")
    if cache is None:
        request.state.org_roles = {}
    if role:
        request.state.org_roles[org_id] = role
    return role


async def resolve_project_for_user(
    request: Request, db, project_id: str,
) -> Tuple[Dict[str, Any], Optional[str]]:
    """Look up a project and the requester's role in its org.
    Raises 404 if the project doesn't exist OR the user has no role
    in the project's org (so cross-org probes look identical to a
    missing project).
    Superadmins always see the project but their role is reported as
    "admin" (not "owner") to keep destructive actions intentional.
    """
    proj = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not proj:
        raise HTTPException(404, "Project not found")
    user = await get_request_user(request, db)
    if user.get("is_superadmin") or user.get("role") == "admin":
        return proj, "admin"
    org_id = proj.get("org_id")
    role = await get_org_role(request, db, org_id) if org_id else None
    if not role:
        # Cross-org — hide existence.
        raise HTTPException(404, "Project not found")
    return proj, role


async def resolve_org_for_user(
    request: Request, db, org_id: str,
) -> Tuple[Dict[str, Any], Optional[str]]:
    org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
    if not org:
        raise HTTPException(404, "Organization not found")
    user = await get_request_user(request, db)
    if user.get("is_superadmin") or user.get("role") == "admin":
        return org, "admin"
    role = await get_org_role(request, db, org_id)
    if not role:
        raise HTTPException(404, "Organization not found")
    return org, role


def require_role(min_role: str):
    """FastAPI dependency factory that enforces a minimum role on the
    project resolved from `project_id` path param.

    Usage:
        @router.post("/projects/{project_id}/execute",
                     dependencies=[Depends(require_role("editor"))])
        async def execute(project_id: str): ...
    """
    if min_role not in ROLE_ORDER:
        raise ValueError(f"unknown role {min_role!r}")

    async def _dep(request: Request) -> None:
        from server import db  # late import to avoid cycle
        project_id = request.path_params.get("project_id")
        if not project_id:
            raise HTTPException(400, "missing project_id in path")
        _proj, role = await resolve_project_for_user(request, db, project_id)
        if not _role_at_least(role, min_role):
            raise HTTPException(
                403,
                f"Forbidden — requires {min_role} role (you are {role or 'none'})",
            )

    return _dep
