"""WebSocket authorization for execution-scoped streams."""
from __future__ import annotations

from typing import Optional

from fastapi import WebSocket

from auth import SESSION_COOKIE_NAME, _decode, _extract_bearer
from rbac import _role_at_least
from stream_tokens import verify_stream_token


async def authorize_execution_ws(
    websocket: WebSocket,
    db,
    execution_id: str,
    token: Optional[str] = None,
    *,
    min_role: str = "viewer",
) -> bool:
    """Return True if the client may subscribe to this execution stream."""
    uid = None
    if token:
        payload = verify_stream_token(token, execution_id)
        if payload:
            uid = payload.get("sub")
    if not uid:
        raw = websocket.cookies.get(SESSION_COOKIE_NAME) if websocket.cookies else None
        if not raw:
            auth = websocket.headers.get("authorization") or ""
            raw = _extract_bearer(auth)
        if raw:
            try:
                uid = _decode(raw).get("sub")
            except Exception:
                return False
    if not uid:
        return False

    e = await db.executions.find_one({"id": execution_id}, {"_id": 0, "project_id": 1})
    if not e:
        return False
    proj = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0, "org_id": 1})
    if not proj:
        return False
    user = await db.users.find_one({"id": uid}, {"_id": 0, "role": 1, "is_superadmin": 1})
    if not user:
        return False
    if user.get("is_superadmin") or user.get("role") == "admin":
        return True
    org_id = proj.get("org_id")
    if not org_id:
        return False
    m = await db.org_members.find_one(
        {"org_id": org_id, "user_id": uid}, {"_id": 0, "role": 1},
    )
    role = (m or {}).get("role")
    return _role_at_least(role, min_role)