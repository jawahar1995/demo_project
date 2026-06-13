"""Phase H-2 — short-lived trace tokens for the in-app DOM time-travel viewer.

POST /api/case-runs/{run_id}/trace-token issues a 15-minute JWT scoped
to a single run_id. The Playwright trace viewer then loads
GET /api/case-runs/{run_id}/trace?token=<jwt> from inside an iframe.
The GET endpoint is public (token IS the auth) but verifies the
token's `run_id` claim matches the URL.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt

JWT_ALGORITHM = "HS256"
TRACE_TOKEN_TTL_SEC = 15 * 60  # 15 minutes


def _secret() -> str:
    s = os.environ.get("JWT_SECRET")
    if not s:
        raise RuntimeError("JWT_SECRET env var is missing.")
    return s


def issue_trace_token(run_id: str, user_id: str, ttl_sec: int = TRACE_TOKEN_TTL_SEC) -> Dict[str, Any]:
    """Returns {token, expires_at_iso, expires_in_sec}."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=ttl_sec)
    payload = {
        "kind": "trace",
        "run_id": run_id,
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    tok = jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)
    return {
        "token": tok,
        "expires_at": exp.isoformat(),
        "expires_in_sec": ttl_sec,
    }


def verify_trace_token(token: str, run_id: str) -> Optional[Dict[str, Any]]:
    """Returns the decoded payload if the token is valid, signed by us,
    not expired, and scoped to `run_id`. Returns None otherwise."""
    if not token or not run_id:
        return None
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
    if payload.get("kind") != "trace":
        return None
    if payload.get("run_id") != run_id:
        return None
    return payload
