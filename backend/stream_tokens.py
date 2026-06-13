"""Short-lived tokens for execution SSE + live screenshot WebSockets.

EventSource and WebSocket clients cannot always send Authorization headers
(cross-origin local dev). Authenticated users mint a scoped token via
POST /api/executions/{id}/stream-token; the token is passed as ?token=.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt

JWT_ALGORITHM = "HS256"
STREAM_TOKEN_TTL_SEC = 15 * 60


def _secret() -> str:
    s = os.environ.get("JWT_SECRET")
    if not s:
        raise RuntimeError("JWT_SECRET env var is missing.")
    return s


def issue_stream_token(
    execution_id: str,
    user_id: str,
    ttl_sec: int = STREAM_TOKEN_TTL_SEC,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=ttl_sec)
    payload = {
        "kind": "execution_stream",
        "execution_id": execution_id,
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


def verify_stream_token(token: str, execution_id: str) -> Optional[Dict[str, Any]]:
    if not token or not execution_id:
        return None
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None
    if payload.get("kind") != "execution_stream":
        return None
    if payload.get("execution_id") != execution_id:
        return None
    return payload