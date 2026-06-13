"""Phase G-1 — audit log helper.

`audit(...)` is fire-and-forget: NEVER raises into the caller. It
writes a row to `db.audit_logs` with high-signal action info and a
minimal metadata blob (ip / ua / request_id). 1-year TTL.

Never pass credentials in `before` / `after` — sanitise upstream.
Use `safe_after_for_credentials` for integration-credential changes.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import Request

logger = logging.getLogger(__name__)

AUDIT_TTL_DAYS = 365


async def ensure_indexes(db) -> None:
    try:
        await db.audit_logs.create_index("ts_epoch", expireAfterSeconds=AUDIT_TTL_DAYS * 86400)
        await db.audit_logs.create_index("org_id")
        await db.audit_logs.create_index("actor_user_id")
        await db.audit_logs.create_index("action")
    except Exception:  # noqa: BLE001
        logger.exception("audit_logs index ensure failed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _request_metadata(request: Optional[Request]) -> Dict[str, Any]:
    if request is None:
        return {}
    try:
        client = request.client
        ip = client.host if client else None
    except Exception:  # noqa: BLE001
        ip = None
    headers = request.headers
    return {
        "ip": ip,
        "user_agent": (headers.get("user-agent") or "")[:240],
        "request_id": (headers.get("x-request-id") or uuid.uuid4().hex[:12]),
    }


async def audit(
    db,
    *,
    action: str,
    org_id: Optional[str] = None,
    actor_user_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    before: Any = None,
    after: Any = None,
    request: Optional[Request] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    """Write a single audit row. Never raises into the caller."""
    try:
        meta = _request_metadata(request)
        if metadata:
            meta.update(metadata)
        if request is not None:
            actor_user_id = actor_user_id or getattr(request.state, "user_id", None)
        now = _now()
        await db.audit_logs.insert_one({
            "id": f"al_{uuid.uuid4().hex[:14]}",
            "action": action,
            "org_id": org_id,
            "actor_user_id": actor_user_id,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "before": before,
            "after": after,
            "metadata": meta,
            "ts": now.isoformat(),
            "ts_epoch": now,
        })
    except Exception:  # noqa: BLE001
        logger.exception("audit write failed (action=%s)", action)


def safe_after_for_credentials(provider: str, **public_fields) -> Dict[str, Any]:
    """Returns a sanitised `after` blob for credential changes.
    NEVER include the secret. Caller must only pass non-secret fields.
    """
    out: Dict[str, Any] = {"provider": provider}
    redacted = ("token", "api_key", "secret", "password", "webhook_secret")
    for k, v in public_fields.items():
        if any(s in k.lower() for s in redacted):
            continue
        out[k] = v
    return out
