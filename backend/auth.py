"""Email/password JWT authentication.

Designed to be small, pluggable, and easy to swap for an external auth
service later. Uses bcrypt for password hashing and PyJWT for tokens.
Tokens go in the Authorization: Bearer <token> header — no cookie
complexity, which plays nicely with the existing axios client.

A single admin account is seeded from ADMIN_EMAIL / ADMIN_PASSWORD on
startup. Regular users can register themselves via /api/auth/register.
The `role` claim on the JWT controls admin-only endpoints.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Optional
import os
import secrets
import uuid

import bcrypt
import jwt
import logging

logger = logging.getLogger("greenlight.auth")
from fastapi import HTTPException, Header, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field


JWT_ALGORITHM = "HS256"
TOKEN_LIFETIME_DAYS = 7

# Phase G-1 cookie + CSRF
SESSION_COOKIE_NAME = "greenlight_session"
CSRF_HEADER = "X-CSRF-Token"
CSRF_COOKIE_NAME = "greenlight_csrf"  # informational mirror; the real source of truth is the JWT jti

# Brute-force guard: 5 failed attempts within 15 min → reject login.
LOGIN_ATTEMPT_WINDOW_SEC = 15 * 60
LOGIN_ATTEMPT_MAX = 5


# ---------- password hashing --------------------------------------------


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


# ---------- tokens ------------------------------------------------------


def _jwt_secret() -> str:
    s = os.environ.get("JWT_SECRET")
    if not s:
        raise RuntimeError("JWT_SECRET env var is missing.")
    return s


def create_access_token(user_id: str, email: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "jti": secrets.token_hex(8),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=TOKEN_LIFETIME_DAYS)).timestamp()),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)


def create_extension_token(user_id: str, email: str, role: str) -> dict:
    """Phase F-1 — short-lived (24h) JWT for the Chrome extension.

    Distinguished from the normal session token by the `extension: True`
    claim. The `_decode_user_token` middleware already accepts any
    valid JWT signed with our secret (it doesn't differentiate by
    claim) — extension code paths just need to be aware that the
    `extension` flag is set. We deliberately keep the same `sub` /
    `email` / `role` shape so the rest of the API works unchanged.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=24)
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "extension": True,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, _jwt_secret(), algorithm=JWT_ALGORITHM)
    return {
        "extension_token": token,
        "expires_at": expires_at.isoformat(),
    }


def _decode(token: str) -> dict:
    try:
        return jwt.decode(token, _jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")


# ---------- request models ---------------------------------------------


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: Optional[str] = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class AuthOut(BaseModel):
    token: str
    user: dict


# ---------- helpers to be mounted from server.py -----------------------


def _public_user(doc: dict) -> dict:
    if not doc:
        return {}
    return {
        "id": doc.get("id"),
        "email": doc.get("email"),
        "name": doc.get("name") or "",
        "role": doc.get("role") or "user",
        "email_verified": bool(doc.get("email_verified")),
        "created_at": doc.get("created_at"),
    }


async def register_user(db, body: RegisterIn) -> dict:
    email = body.email.lower().strip()
    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(409, "An account with this email already exists.")
    doc = {
        "id": "u_" + uuid.uuid4().hex[:16],
        "email": email,
        "name": (body.name or "").strip() or email.split("@")[0],
        "password_hash": hash_password(body.password),
        "role": "user",
        "email_verified": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.users.insert_one(dict(doc))
    return {"user": _public_user(doc)}


async def login_user(db, body: LoginIn) -> dict:
    email = body.email.lower().strip()
    # brute-force guard — check recent failures for this email
    since = datetime.now(timezone.utc) - timedelta(seconds=LOGIN_ATTEMPT_WINDOW_SEC)
    recent_fail = await db.login_attempts.count_documents(
        {
            "email": email,
            "ok": False,
            "blocked_reason": {"$ne": "email_unverified"},
            "at": {"$gte": since.isoformat()},
        }
    )
    if recent_fail >= LOGIN_ATTEMPT_MAX:
        raise HTTPException(
            429,
            "Too many failed attempts. Try again in a few minutes.",
        )
    user = await db.users.find_one({"email": email})
    ok = bool(user) and verify_password(body.password, user.get("password_hash") or "")
    blocked_unverified = bool(ok and user and not bool(user.get("email_verified")))
    await db.login_attempts.insert_one(
        {
            "email": email,
            "ok": bool(ok and not blocked_unverified),
            "blocked_reason": "email_unverified" if blocked_unverified else "",
            "at": datetime.now(timezone.utc).isoformat(),
        }
    )
    if not ok:
        raise HTTPException(401, "Invalid email or password.")
    if blocked_unverified:
        raise HTTPException(403, "Confirm your email before signing in.")
    token = create_access_token(user["id"], user["email"], user.get("role") or "user")
    return {"token": token, "user": _public_user(user)}


async def _clear_login_attempts(db, email: str) -> int:
    """Drop any failed login_attempts rows that could have brute-force
    locked the seeded account. Returns the deleted row count so the
    startup log can record it. Safe to call on a fresh DB (returns 0)."""
    try:
        res = await db.login_attempts.delete_many({"email": email, "ok": False})
        return int(getattr(res, "deleted_count", 0) or 0)
    except Exception:  # noqa: BLE001
        return 0


async def seed_admin(db) -> None:
    """Idempotent admin seed. On every startup:
      * Creates the admin user if missing.
      * Re-hashes the password if the stored hash no longer verifies
        (bcrypt format drift, env password rotation, manual edits…).
      * Re-applies the admin role if the row was demoted.
      * Clears failed login_attempts for the seeded email so a previous
        brute-force lockout can't permanently brick the demo creds.
      * Logs a single line per startup: `state=<created|rehashed|verified>,
        attempts_cleared=N`.
    """
    import logging as _lg
    log = _lg.getLogger("seed_admin")
    email = (os.environ.get("ADMIN_EMAIL") or "").lower().strip()
    password = os.environ.get("ADMIN_PASSWORD")
    if not email or not password:
        log.warning("seed_admin skipped — ADMIN_EMAIL/ADMIN_PASSWORD not set")
        return

    state = "unknown"
    try:
        target = await db.users.find_one({"email": email})
        if target is None:
            legacy = await db.users.find_one(
                {"role": "admin", "email": {"$ne": email}}
            )
            if legacy is not None:
                await db.users.update_one(
                    {"id": legacy["id"]},
                    {"$set": {
                        "email": email,
                        "password_hash": hash_password(password),
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                    }},
                )
                state = "rekeyed"
            else:
                await db.users.insert_one(
                    {
                        "id": "u_admin_" + uuid.uuid4().hex[:10],
                        "email": email,
                        "name": "Admin",
                        "password_hash": hash_password(password),
                        "role": "admin",
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
                state = "created"
        elif not verify_password(password, target.get("password_hash") or ""):
            await db.users.update_one(
                {"email": email},
                {"$set": {
                    "password_hash": hash_password(password),
                    "role": "admin",
                    "email_verified": True,
                    "email_verified_at": datetime.now(timezone.utc).isoformat(),
                }},
            )
            state = "rehashed"
        elif target.get("role") != "admin":
            await db.users.update_one(
                {"email": email},
                {"$set": {
                    "role": "admin",
                    "email_verified": True,
                    "email_verified_at": datetime.now(timezone.utc).isoformat(),
                }},
            )
            state = "role_reapplied"
        else:
            if not target.get("email_verified"):
                await db.users.update_one(
                    {"email": email},
                    {"$set": {
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                    }},
                )
            state = "verified"

        cleared = await _clear_login_attempts(db, email)
        log.info(
            "seeded admin: state=%s, login_attempts_cleared=%d, email=%s",
            state, cleared, email,
        )
    except Exception:  # noqa: BLE001
        # Never let a seed failure kill startup.
        log.exception("seed_admin failed — admin may not be loginable")


async def seed_test_user(db) -> None:
    """Seed the demo non-admin account from TEST_USER_EMAIL / TEST_USER_PASSWORD
    so reviewers can click 'Fill' on the Login page and get in without
    registering. Also migrates any pre-existing demo user to the new email.
    Idempotent + defensive — re-hashes if the stored hash no longer verifies.
    """
    import logging as _lg
    log = _lg.getLogger("seed_test_user")
    email = (os.environ.get("TEST_USER_EMAIL") or "").lower().strip()
    password = os.environ.get("TEST_USER_PASSWORD")
    if not email or not password:
        return

    state = "unknown"
    try:
        target = await db.users.find_one({"email": email})
        if target is None:
            legacy = await db.users.find_one(
                {
                    "role": "user",
                    "email": {"$regex": "^testuser|^test\\.user|^demo", "$options": "i"},
                }
            )
            if legacy is not None:
                await db.users.update_one(
                    {"id": legacy["id"]},
                    {"$set": {
                        "email": email,
                        "password_hash": hash_password(password),
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                    }},
                )
                state = "rekeyed"
            else:
                await db.users.insert_one(
                    {
                        "id": "u_demo_" + uuid.uuid4().hex[:10],
                        "email": email,
                        "name": "Demo User",
                        "password_hash": hash_password(password),
                        "role": "user",
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
                state = "created"
        elif not verify_password(password, target.get("password_hash") or ""):
            await db.users.update_one(
                {"email": email},
                {"$set": {
                    "password_hash": hash_password(password),
                    "email_verified": True,
                    "email_verified_at": datetime.now(timezone.utc).isoformat(),
                }},
            )
            state = "rehashed"
        else:
            if not target.get("email_verified"):
                await db.users.update_one(
                    {"email": email},
                    {"$set": {
                        "email_verified": True,
                        "email_verified_at": datetime.now(timezone.utc).isoformat(),
                    }},
                )
            state = "verified"

        cleared = await _clear_login_attempts(db, email)
        log.info(
            "seeded test user: state=%s, login_attempts_cleared=%d, email=%s",
            state, cleared, email,
        )
    except Exception:  # noqa: BLE001
        log.exception("seed_test_user failed — demo account may not be loginable")


# ---------- FastAPI dependencies ---------------------------------------


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip() or None
    return None


def _make_dependencies(db):
    """Build `get_current_user` + `require_admin` bound to a given db.
    Called once in server.py so the router can import them.

    Phase G-1+: the global cookie/bearer middleware in server.py
    populates `request.state.user_id` for *every* authenticated
    request, regardless of whether the JWT arrived via the
    `Authorization: Bearer` header OR the httpOnly session cookie.
    These deps prefer `request.state` and fall back to the header
    parser so they keep working in test contexts that bypass the
    middleware.
    """

    async def _resolve_user(request: Request, authorization: Optional[str]) -> Optional[dict]:
        uid = getattr(request.state, "user_id", None) if hasattr(request, "state") else None
        if not uid:
            token = _extract_bearer(authorization)
            if not token:
                return None
            try:
                payload = _decode(token)
            except HTTPException:
                return None
            uid = payload.get("sub")
        if not uid:
            return None
        return await db.users.find_one(
            {"id": uid}, {"_id": 0, "password_hash": 0},
        )

    async def get_current_user(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> dict:
        user = await _resolve_user(request, authorization)
        if not user:
            raise HTTPException(401, "Not authenticated")
        return user

    async def get_optional_user(
        request: Request,
        authorization: Optional[str] = Header(default=None),
    ) -> Optional[dict]:
        return await _resolve_user(request, authorization)

    async def require_admin(
        user: dict = Depends(get_current_user),
    ) -> dict:
        if (user.get("role") or "user") != "admin":
            raise HTTPException(403, "Admin access required")
        return user

    return get_current_user, get_optional_user, require_admin


async def ensure_indexes(db) -> None:
    await db.users.create_index("email", unique=True)
    await db.user_settings.create_index("id", unique=True)
    await db.login_attempts.create_index("email")
    await db.feedback.create_index("user_id")
    await db.tickets.create_index("user_id")
    await db.tickets.create_index("status")
    # Phase G-1 — revoked JWTs (logout). TTL on `expires_at` so the
    # revocation row dies when the token would have expired anyway.
    try:
        await db.revoked_tokens.create_index(
            "expires_at", expireAfterSeconds=0, name="ttl_revoked",
        )
        await db.revoked_tokens.create_index("jti", unique=True)
    except Exception:  # noqa: BLE001 — best-effort, but B7: never silent
        logger.warning(
            "revoked_tokens index creation failed — logout revocation rows "
            "may not expire and jti lookups may be slow",
            exc_info=True,
        )


# ---------- Phase G-1: cookie + CSRF + revocation ---------------------


def csrf_token_for(jwt_token: str) -> str:
    """Per-session CSRF token derived deterministically from the JWT
    `jti` claim — so the frontend doesn't need a separate fetch and we
    don't need server-side state.
    """
    try:
        payload = jwt.decode(jwt_token, options={"verify_signature": False})
        jti = payload.get("jti") or ""
    except Exception:  # noqa: BLE001
        jti = ""
    return secrets.token_hex(16) if not jti else f"glcsrf_{jti}"


def _session_cookie_samesite() -> str:
    return os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()

def _session_cookie_secure() -> bool:
    if _session_cookie_samesite() == "none":
        return True
    return (os.environ.get("GREENLIGHT_ENV") or "development").strip().lower() == "production"


def set_session_cookie(response: Response, token: str) -> None:
    """Set the httpOnly session cookie."""
    secure = _session_cookie_secure()
    samesite = _session_cookie_samesite()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=TOKEN_LIFETIME_DAYS * 86400,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    secure = _session_cookie_secure()
    samesite = _session_cookie_samesite()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/", samesite=samesite, secure=secure)


def extract_session_token(request: Request) -> Optional[str]:
    """Read the JWT from cookie OR `Authorization: Bearer ...`. Cookie
    takes precedence when both are present (standard browsers).
    Returns None if nothing valid is found. The caller is responsible
    for treating PATs (`gl_pat_*`) separately."""
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME) if hasattr(request, "cookies") else None
    if cookie_val:
        return cookie_val.strip() or None
    auth = request.headers.get("authorization")
    return _extract_bearer(auth)


def select_request_jwt_token(
    request: Request,
    bearer: Optional[str],
    pat_prefix: str,
) -> tuple[Optional[str], str]:
    """Return the JWT token and auth kind for cookie/Bearer auth.

    Explicit non-PAT Bearer JWTs win over cookies. This matters for browser
    extension calls made while a Greenlight session cookie is also present:
    the extension token is header auth and should bypass CSRF.
    """
    if bearer and not bearer.startswith(pat_prefix):
        return bearer, "bearer"
    token = extract_session_token(request)
    if not token:
        return None, "none"
    if hasattr(request, "cookies") and request.cookies.get(SESSION_COOKIE_NAME):
        return token, "cookie"
    return token, "bearer"


async def is_token_revoked(db, jti: Optional[str]) -> bool:
    if not jti:
        return False
    try:
        row = await db.revoked_tokens.find_one({"jti": jti}, {"_id": 0, "jti": 1})
        return bool(row)
    except Exception:  # noqa: BLE001
        return False


async def revoke_jwt(db, token: str) -> None:
    """Add the JWT's `jti` to the revoked set, expiring at the token's
    natural expiry so the row TTLs out."""
    try:
        payload = jwt.decode(token, options={"verify_signature": False})
        jti = payload.get("jti")
        exp = payload.get("exp")
        if not jti:
            return
        expires_at = (
            datetime.fromtimestamp(exp, tz=timezone.utc)
            if isinstance(exp, (int, float))
            else datetime.now(timezone.utc) + timedelta(days=TOKEN_LIFETIME_DAYS)
        )
        await db.revoked_tokens.update_one(
            {"jti": jti},
            {"$set": {"jti": jti, "expires_at": expires_at}},
            upsert=True,
        )
    except Exception:  # noqa: BLE001
        pass


def is_cookie_authed(request: Request) -> bool:
    """True if this request is authed via the session cookie (and so
    requires CSRF protection on mutating verbs)."""
    if not hasattr(request, "cookies"):
        return False
    if not request.cookies.get(SESSION_COOKIE_NAME):
        return False
    auth = request.headers.get("authorization") or ""
    # If a Bearer header is also present, treat it as header-bearer
    # auth — the middleware prefers the cookie but for CSRF purposes,
    # the explicit Bearer header is the safer of the two paths.
    if auth.lower().startswith("bearer "):
        return False
    return True


def require_csrf_if_cookie_auth(request: Request) -> None:
    """FastAPI dependency: if the request is cookie-authed AND uses a
    mutating verb, require an `X-CSRF-Token` header that matches the
    session's CSRF token."""
    method = (request.method or "").upper()
    if method in ("GET", "HEAD", "OPTIONS"):
        return
    if not is_cookie_authed(request):
        return
    sent = request.headers.get(CSRF_HEADER) or ""
    expected = getattr(request.state, "csrf_token", None) or ""
    if not sent or not expected or not secrets.compare_digest(sent, expected):
        raise HTTPException(403, "Missing or invalid CSRF token")
