"""Phase G-1 — personal API tokens.

Format:  gl_pat_<32 hex chars>     (~40 chars total)

Storage: only the bcrypt hash + a display prefix are kept. The full
token is shown ONCE at creation and never returned again.

Auth:    Bearer gl_pat_... in `Authorization` header. The middleware
         tries this BEFORE JWT decode so PATs round-trip cleanly.
"""
from __future__ import annotations

import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import bcrypt
import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger("greenlight.api_tokens")


TOKEN_PREFIX = "gl_pat_"
ALL_SCOPES = ("read", "write", "admin")


def _is_admin_user(user: Dict[str, Any]) -> bool:
    return (user.get("role") or "").strip().lower() == "admin" or bool(user.get("is_admin"))


def normalize_requested_scopes(requested: List[str], user: Dict[str, Any]) -> List[str]:
    allowed = set(ALL_SCOPES)
    if not _is_admin_user(user):
        allowed.discard("admin")
    scopes = [s for s in requested if s in allowed]
    return scopes or ["read"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(token: str) -> str:
    return bcrypt.hashpw(token.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")


def _verify(token: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(token.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return False


def _gen_token() -> str:
    return TOKEN_PREFIX + secrets.token_hex(16)


async def ensure_indexes(db) -> None:
    try:
        await db.api_tokens.create_index("user_id")
        await db.api_tokens.create_index("prefix")
    except Exception:  # noqa: BLE001 — best-effort, but B7: never silent
        logger.warning("api_tokens index creation failed — PAT lookups may be slow", exc_info=True)


async def resolve_user_from_pat(db, token: str) -> Optional[Dict[str, Any]]:
    """If `token` looks like a PAT, look it up + verify the hash.
    Returns the user doc on success, None otherwise. Updates
    `last_used_at` on success."""
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    prefix = token[: len(TOKEN_PREFIX) + 8]  # gl_pat_ + 8 hex chars
    cursor = db.api_tokens.find(
        {"prefix": prefix, "revoked_at": {"$exists": False}},
        {"_id": 0},
    )
    async for row in cursor:
        if row.get("expires_at"):
            try:
                exp = datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00"))
                if exp < datetime.now(timezone.utc):
                    continue
            except Exception:  # noqa: BLE001 — treat unparseable expiry as non-expiring
                logger.debug("unparseable expires_at on PAT %s — ignoring expiry", row.get("id"), exc_info=True)
        if not _verify(token, row.get("hash") or ""):
            continue
        # Hit
        try:
            await db.api_tokens.update_one(
                {"id": row["id"]}, {"$set": {"last_used_at": _now_iso()}},
            )
        except Exception:  # noqa: BLE001 — bookkeeping must not block auth
            logger.debug("PAT last_used_at update failed for %s", row.get("id"), exc_info=True)
        user = await db.users.find_one({"id": row["user_id"]}, {"_id": 0, "password_hash": 0})
        if not user:
            return None
        user["_pat_scopes"] = row.get("scopes") or []
        user["_pat_id"] = row["id"]
        return user
    return None


# -------------------- pydantic --------------------


class ApiTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    scopes: List[str] = Field(default_factory=lambda: ["read", "write"])
    expires_at: Optional[str] = None  # ISO 8601


class ApiTokenOut(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: List[str]
    last_used_at: Optional[str]
    expires_at: Optional[str]
    created_at: str
    revoked_at: Optional[str] = None


# -------------------- mount --------------------


def mount_routes(api_router: APIRouter, db, deps: Dict[str, Any]) -> None:
    get_current_user = deps["get_current_user"]

    @api_router.post("/me/api-tokens")
    async def create_token(body: ApiTokenCreate, request: Request, user: dict = Depends(get_current_user)):
        scopes = normalize_requested_scopes(body.scopes, user)
        full = _gen_token()
        prefix = full[: len(TOKEN_PREFIX) + 8]
        doc = {
            "id": f"pat_{uuid.uuid4().hex[:14]}",
            "user_id": user["id"],
            "name": body.name.strip()[:80],
            "prefix": prefix,
            "hash": _hash(full),
            "scopes": scopes,
            "expires_at": body.expires_at,
            "last_used_at": None,
            "created_at": _now_iso(),
        }
        await db.api_tokens.insert_one(dict(doc))
        # Audit
        from audit import audit as _audit
        await _audit(
            db,
            action="api_token.created",
            actor_user_id=user["id"],
            resource_type="api_token",
            resource_id=doc["id"],
            after={"name": doc["name"], "scopes": doc["scopes"], "prefix": doc["prefix"]},
            request=request,
        )
        # Return the full token EXACTLY ONCE.
        return {
            "id": doc["id"],
            "token": full,
            "prefix": doc["prefix"],
            "name": doc["name"],
            "scopes": doc["scopes"],
            "expires_at": doc["expires_at"],
            "created_at": doc["created_at"],
            "warning": "Copy this token now — it will not be shown again.",
        }

    @api_router.get("/me/api-tokens")
    async def list_tokens(user: dict = Depends(get_current_user)):
        rows = await db.api_tokens.find(
            {"user_id": user["id"]}, {"_id": 0, "hash": 0},
        ).sort("created_at", -1).to_list(200)
        return rows

    @api_router.delete("/me/api-tokens/{token_id}")
    async def revoke_token(token_id: str, request: Request, user: dict = Depends(get_current_user)):
        row = await db.api_tokens.find_one({"id": token_id, "user_id": user["id"]}, {"_id": 0})
        if not row:
            raise HTTPException(404, "API token not found")
        if row.get("revoked_at"):
            return {"ok": True, "already_revoked": True}
        await db.api_tokens.update_one(
            {"id": token_id}, {"$set": {"revoked_at": _now_iso()}},
        )
        from audit import audit as _audit
        await _audit(
            db,
            action="api_token.revoked",
            actor_user_id=user["id"],
            resource_type="api_token",
            resource_id=token_id,
            request=request,
        )
        return {"ok": True}
