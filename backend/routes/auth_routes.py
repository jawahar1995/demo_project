"""Authentication routes."""
from __future__ import annotations

import secrets
import uuid
import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import quote_plus

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from routes.dependencies import get_db
from models.schemas import RegisterIn, LoginIn
from pydantic import BaseModel

router = APIRouter()
logger = logging.getLogger("greenlight.auth_routes")

_SSO_STATE_COOKIE = "gl_sso_state"
_SSO_VERIFIER_COOKIE = "gl_sso_pkce"
_SSO_PROVIDER_COOKIE = "gl_sso_provider"
TRANSACTIONAL_FROM = "Greenlight <noreply@greenlightyourapp.com>"
TRANSACTIONAL_DELIVERY_ERROR = (
    "Confirmation email could not be sent. Please contact support or try again later."
)
RESET_DELIVERY_ERROR = (
    "Password reset email could not be sent. Please contact support or try again later."
)


def _frontend_url() -> str:
    import os
    return (os.environ.get("FRONTEND_PUBLIC_URL") or "http://localhost:3000").rstrip("/")


class ResendVerificationIn(BaseModel):
    email: Optional[str] = None


class VerifyEmailIn(BaseModel):
    token: str


class ForgotPasswordIn(BaseModel):
    email: str


class ResetPasswordIn(BaseModel):
    token: str
    password: str


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _verification_email_html(name: str, verify_url: str) -> str:
    safe_name = (name or "there").replace("<", "").replace(">", "")
    return f"""
    <div style="margin:0;padding:0;background:#f3f4f6;font-family:Inter,Arial,sans-serif;color:#111827;">
      <div style="max-width:560px;margin:0 auto;padding:32px 16px;">
        <div style="background:#ffffff;border:1px solid #e5e7eb;padding:28px;">
          <div style="font-size:12px;letter-spacing:0.24em;text-transform:uppercase;color:#059669;font-weight:700;">Greenlight</div>
          <h1 style="margin:10px 0 8px;font-size:28px;line-height:1.1;color:#111827;">Confirm your email</h1>
          <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#4b5563;">
            Hi {safe_name}, thanks for creating a Greenlight account. Confirm this email so we can keep account and workspace notifications tied to the right person.
          </p>
          <a href="{verify_url}" style="display:inline-block;background:#059669;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:12px 18px;border-radius:4px;">
            Confirm email
          </a>
          <p style="margin:20px 0 0;font-size:12px;line-height:1.6;color:#6b7280;">
            This link expires in 24 hours. If you did not create this account, you can ignore this email.
          </p>
          <p style="margin:14px 0 0;font-size:11px;line-height:1.6;color:#9ca3af;word-break:break-all;">
            {verify_url}
          </p>
        </div>
      </div>
    </div>
    """


def _reset_password_email_html(name: str, reset_url: str) -> str:
    safe_name = (name or "there").replace("<", "").replace(">", "")
    return f"""
    <div style="margin:0;padding:0;background:#f3f4f6;font-family:Inter,Arial,sans-serif;color:#111827;">
      <div style="max-width:560px;margin:0 auto;padding:32px 16px;">
        <div style="background:#ffffff;border:1px solid #e5e7eb;padding:28px;">
          <div style="font-size:12px;letter-spacing:0.24em;text-transform:uppercase;color:#059669;font-weight:700;">Greenlight</div>
          <h1 style="margin:10px 0 8px;font-size:28px;line-height:1.1;color:#111827;">Reset your password</h1>
          <p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#4b5563;">
            Hi {safe_name}, use this link to choose a new Greenlight password.
          </p>
          <a href="{reset_url}" style="display:inline-block;background:#059669;color:#ffffff;text-decoration:none;font-weight:700;font-size:14px;padding:12px 18px;border-radius:4px;">
            Reset password
          </a>
          <p style="margin:20px 0 0;font-size:12px;line-height:1.6;color:#6b7280;">
            This link expires in 1 hour. If you did not request this, you can ignore this email.
          </p>
          <p style="margin:14px 0 0;font-size:11px;line-height:1.6;color:#9ca3af;word-break:break-all;">
            {reset_url}
          </p>
        </div>
      </div>
    </div>
    """


async def _send_verification_email(db, user: dict) -> dict:
    from datetime import timedelta
    from digest_service import send_digest_email

    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    verify_url = f"{_frontend_url()}/verify-email?token={quote_plus(token)}"
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "email_verification_token_hash": _hash_token(token),
            "email_verification_expires_at": expires.isoformat(),
            "email_verification_sent_at": datetime.now(timezone.utc).isoformat(),
        }},
    )
    subject = "Confirm your Greenlight email"
    text = (
        f"Hi {user.get('name') or 'there'},\n\n"
        "Confirm your Greenlight email using this link:\n"
        f"{verify_url}\n\n"
        "This link expires in 24 hours."
    )
    ok, message = await send_digest_email(
        db,
        [user["email"]],
        subject,
        _verification_email_html(user.get("name") or "", verify_url),
        text,
        from_email=TRANSACTIONAL_FROM,
    )
    if not ok and message:
        logger.warning("Verification email delivery failed for user_id=%s: %s", user.get("id"), message)
        message = TRANSACTIONAL_DELIVERY_ERROR
    return {"sent": ok, "message": message}


async def _send_password_reset_email(db, user: dict) -> dict:
    from datetime import timedelta
    from digest_service import send_digest_email

    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=1)
    reset_url = f"{_frontend_url()}/reset-password?token={token}"
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "password_reset_token_hash": _hash_token(token),
            "password_reset_expires_at": expires.isoformat(),
            "password_reset_sent_at": datetime.now(timezone.utc).isoformat(),
        }},
    )
    subject = "Reset your Greenlight password"
    text = (
        f"Hi {user.get('name') or 'there'},\n\n"
        "Reset your Greenlight password using this link:\n"
        f"{reset_url}\n\n"
        "This link expires in 1 hour."
    )
    ok, message = await send_digest_email(
        db,
        [user["email"]],
        subject,
        _reset_password_email_html(user.get("name") or "", reset_url),
        text,
        from_email=TRANSACTIONAL_FROM,
    )
    if not ok and message:
        logger.warning("Password reset email delivery failed for user_id=%s: %s", user.get("id"), message)
        message = RESET_DELIVERY_ERROR
    return {"sent": ok, "message": message}


async def _verify_email_token(db, token: str) -> dict:
    token = (token or "").strip()
    if not token:
        raise HTTPException(400, "Verification token is missing")
    user = await db.users.find_one(
        {"email_verification_token_hash": _hash_token(token)},
        {"_id": 0},
    )
    if not user:
        raise HTTPException(400, "Verification link is invalid or already used")
    expires_raw = user.get("email_verification_expires_at")
    try:
        expires = datetime.fromisoformat(expires_raw)
    except Exception:
        expires = datetime.now(timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(400, "Verification link expired. Request a new one.")
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "email_verified": True,
            "email_verified_at": datetime.now(timezone.utc).isoformat(),
        }, "$unset": {
            "email_verification_token_hash": "",
            "email_verification_expires_at": "",
        }},
    )
    return {"ok": True, "email": user["email"]}


async def _reset_password_with_token(db, token: str, password: str) -> dict:
    from auth import hash_password

    token = (token or "").strip()
    if not token:
        raise HTTPException(400, "Reset token is missing")
    if not password or len(password) < 6 or len(password) > 128:
        raise HTTPException(422, "Password must be between 6 and 128 characters")
    user = await db.users.find_one(
        {"password_reset_token_hash": _hash_token(token)},
        {"_id": 0},
    )
    if not user:
        raise HTTPException(400, "Reset link is invalid or already used")
    expires_raw = user.get("password_reset_expires_at")
    try:
        expires = datetime.fromisoformat(expires_raw)
    except Exception:
        expires = datetime.now(timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise HTTPException(400, "Reset link expired. Request a new one.")
    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {
            "password_hash": hash_password(password),
            "password_reset_at": datetime.now(timezone.utc).isoformat(),
        }, "$unset": {
            "password_reset_token_hash": "",
            "password_reset_expires_at": "",
        }},
    )
    return {"ok": True}


async def _oauth_login_or_create_user(
    db,
    *,
    email: str,
    name: Optional[str],
    provider: str,
) -> dict:
    from auth import hash_password, _public_user

    email = (email or "").lower().strip()
    if not email:
        raise HTTPException(400, f"{provider} did not return an email address")
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user:
        user = {
            "id": "u_" + uuid.uuid4().hex[:16],
            "email": email,
            "name": (name or "").strip() or email.split("@", 1)[0],
            "password_hash": hash_password(secrets.token_urlsafe(32)),
            "role": "user",
            "sso_provider": provider,
            "email_verified": True,
            "email_verified_at": datetime.now(timezone.utc).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await db.users.insert_one(dict(user))
    else:
        await db.users.update_one(
            {"id": user["id"]},
            {"$set": {
                "sso_provider": provider,
                "name": (name or user.get("name") or ""),
                "email_verified": True,
                "email_verified_at": datetime.now(timezone.utc).isoformat(),
            }},
        )
        user["email_verified"] = True
    from tenancy import ensure_default_org_for_user
    try:
        await ensure_default_org_for_user(db, _public_user(user))
    except Exception:
        pass
    return user


def _set_sso_cookies(response: Response, *, state: str, provider: str, verifier: Optional[str] = None):
    response.set_cookie(
        _SSO_STATE_COOKIE, state, max_age=600, httponly=True, secure=True, samesite="lax", path="/",
    )
    response.set_cookie(
        _SSO_PROVIDER_COOKIE, provider, max_age=600, httponly=True, secure=True, samesite="lax", path="/",
    )
    if verifier:
        response.set_cookie(
            _SSO_VERIFIER_COOKIE, verifier, max_age=600, httponly=True, secure=True, samesite="lax", path="/",
        )


def _clear_sso_cookies(response: Response):
    for name in (_SSO_STATE_COOKIE, _SSO_VERIFIER_COOKIE, _SSO_PROVIDER_COOKIE):
        response.delete_cookie(name, path="/")


def _verify_sso_state(request: Request, state: str, provider: str) -> None:
    expected = request.cookies.get(_SSO_STATE_COOKIE)
    prov = request.cookies.get(_SSO_PROVIDER_COOKIE)
    if not expected or not secrets.compare_digest(expected, state or ""):
        raise HTTPException(400, "Invalid OAuth state")
    if prov != provider:
        raise HTTPException(400, "OAuth provider mismatch")


@router.post("/auth/register")
async def auth_register(body: RegisterIn, request: Request, response: Response):
    db = get_db()
    from auth import register_user
    from tenancy import ensure_default_org_for_user
    from audit import audit

    out = await register_user(db, body)
    try:
        org_id = await ensure_default_org_for_user(db, out["user"])
        out["user"]["default_org_id"] = org_id
    except Exception:
        pass
    try:
        email_result = await _send_verification_email(db, out["user"])
        out["email_verification"] = email_result
    except Exception as exc:
        logger.warning("Verification email send raised for user_id=%s: %s", out["user"].get("id"), exc)
        out["email_verification"] = {"sent": False, "message": TRANSACTIONAL_DELIVERY_ERROR}
    await audit(
        db, action="user.registered",
        actor_user_id=out["user"]["id"],
        resource_type="user", resource_id=out["user"]["id"],
        request=request,
    )
    return out


@router.post("/auth/resend-verification")
async def auth_resend_verification(body: ResendVerificationIn, request: Request):
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    query = {"id": user_id} if user_id else {"email": (body.email or "").lower().strip()}
    user = await db.users.find_one(query, {"_id": 0})
    if not user:
        raise HTTPException(404, "Account not found")
    if user.get("email_verified"):
        return {"ok": True, "already_verified": True}
    result = await _send_verification_email(db, user)
    return {"ok": bool(result.get("sent")), **result}


@router.post("/auth/verify-email")
async def auth_verify_email(body: VerifyEmailIn):
    db = get_db()
    return await _verify_email_token(db, body.token)


@router.post("/auth/forgot-password")
async def auth_forgot_password(body: ForgotPasswordIn, request: Request):
    db = get_db()
    from audit import audit

    email = (body.email or "").lower().strip()
    user = await db.users.find_one({"email": email}, {"_id": 0}) if email else None
    delivery = None
    if user:
        try:
            delivery = await _send_password_reset_email(db, user)
        except Exception as exc:
            logger.warning("Password reset email send raised for user_id=%s: %s", user.get("id"), exc)
            delivery = {"sent": False, "message": RESET_DELIVERY_ERROR}
        await audit(
            db, action="user.password_reset_requested",
            actor_user_id=user.get("id"),
            resource_type="user", resource_id=user.get("id"),
            after={"sent": bool(delivery.get("sent"))},
            request=request,
        )
    return {
        "ok": True,
        "message": "If an account exists for that email, a reset link has been sent.",
    }


@router.post("/auth/reset-password")
async def auth_reset_password(body: ResetPasswordIn, request: Request):
    db = get_db()
    from audit import audit

    result = await _reset_password_with_token(db, body.token, body.password)
    await audit(db, action="user.password_reset_completed", request=request)
    return result


@router.get("/auth/verify-email")
async def auth_verify_email_link(token: str):
    db = get_db()
    frontend = _frontend_url()
    try:
        await _verify_email_token(db, token)
        return RedirectResponse(f"{frontend}/verify-email?verified=1")
    except HTTPException as exc:
        return RedirectResponse(
            f"{frontend}/verify-email?error={quote_plus(str(exc.detail))}"
        )


@router.post("/auth/login")
async def auth_login(body: LoginIn, request: Request, response: Response):
    db = get_db()
    from auth import login_user, set_session_cookie, csrf_token_for
    from audit import audit

    try:
        out = await login_user(db, body)
    except HTTPException as e:
        await audit(
            db, action="user.login_failed",
            after={"email": body.email},
            request=request,
        )
        raise
    set_session_cookie(response, out["token"])
    out["csrf_token"] = csrf_token_for(out["token"])
    await audit(
        db, action="user.login",
        actor_user_id=out["user"]["id"],
        resource_type="user", resource_id=out["user"]["id"],
        request=request,
    )
    return out


@router.get("/auth/me")
async def auth_me(request: Request):
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Not authenticated")
    return {
        "id": user_id,
        "email": getattr(request.state, "user_email", ""),
        "role": getattr(request.state, "user_role", "user"),
        "csrf_token": getattr(request.state, "csrf_token", None),
        "org_roles": getattr(request.state, "org_roles", {}) or {},
        "email_verified": bool((await db.users.find_one({"id": user_id}, {"_id": 0, "email_verified": 1}) or {}).get("email_verified")),
    }


@router.post("/auth/logout")
async def auth_logout(request: Request, response: Response):
    db = get_db()
    from auth import revoke_jwt, clear_session_cookie, extract_session_token
    from audit import audit

    user_id = getattr(request.state, "user_id", None)
    tok = extract_session_token(request)
    if tok:
        await revoke_jwt(db, tok)
    clear_session_cookie(response)
    if user_id:
        await audit(
            db, action="user.logout",
            actor_user_id=user_id,
            resource_type="user", resource_id=user_id,
            request=request,
        )
    return {"ok": True}


@router.get("/auth/sso/providers")
async def sso_providers():
    import sso as _sso
    google = {"configured": _sso.google_configured(), "redirect_url": None}
    github = {"configured": _sso.github_configured(), "redirect_url": None}
    if google["configured"]:
        url, _, _ = _sso.google_start_url()
        google["redirect_url"] = url
    if github["configured"]:
        url, _ = _sso.github_start_url()
        github["redirect_url"] = url
    return {"google": google, "github": github}


@router.get("/auth/sso/google/start")
async def sso_google_start(request: Request, response: Response):
    import sso as _sso
    if not _sso.google_configured():
        return {
            "configured": False,
            "provider": "google",
            "redirect_url": None,
            "message": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env",
        }
    url, state, verifier = _sso.google_start_url()
    _set_sso_cookies(response, state=state, provider="google", verifier=verifier)
    accept = (request.headers.get("accept") or "").lower()
    if "application/json" in accept or request.query_params.get("json") == "1":
        return {"configured": True, "provider": "google", "redirect_url": url}
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/sso/google/callback")
async def sso_google_callback(
    request: Request,
    response: Response,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    if error:
        return RedirectResponse(f"{_frontend_url()}/login?sso_error={error}", status_code=302)
    if not code or not state:
        raise HTTPException(400, "Missing code or state")
    _verify_sso_state(request, state, "google")
    verifier = request.cookies.get(_SSO_VERIFIER_COOKIE) or ""
    if not verifier:
        raise HTTPException(400, "Missing PKCE verifier")

    import sso as _sso
    db = get_db()
    async with httpx.AsyncClient(timeout=20.0) as client:
        tok_r = await client.post(
            _sso.GOOGLE_TOKEN_URL,
            data=_sso.google_token_payload(code, verifier),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if tok_r.status_code != 200:
            raise HTTPException(400, "Google token exchange failed")
        access = tok_r.json().get("access_token")
        if not access:
            raise HTTPException(400, "Google did not return an access token")
        ui_r = await client.get(
            _sso.GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access}"},
        )
        if ui_r.status_code != 200:
            raise HTTPException(400, "Google userinfo failed")
        profile = ui_r.json()

    user = await _oauth_login_or_create_user(
        db,
        email=profile.get("email") or "",
        name=profile.get("name"),
        provider="google",
    )
    from auth import create_access_token, set_session_cookie, csrf_token_for, _public_user
    from audit import audit

    token = create_access_token(user["id"], user["email"], user.get("role") or "user")
    set_session_cookie(response, token)
    _clear_sso_cookies(response)
    await audit(
        db, action="user.sso_login",
        actor_user_id=user["id"],
        resource_type="user", resource_id=user["id"],
        after={"provider": "google"},
        request=request,
    )
    return RedirectResponse(
        f"{_frontend_url()}/dashboard?sso=google&csrf_token={csrf_token_for(token)}",
        status_code=302,
    )


@router.get("/auth/sso/github/start")
async def sso_github_start(request: Request, response: Response):
    import sso as _sso
    if not _sso.github_configured():
        return {
            "configured": False,
            "provider": "github",
            "redirect_url": None,
            "message": "Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET in .env",
        }
    url, state = _sso.github_start_url()
    _set_sso_cookies(response, state=state, provider="github")
    accept = (request.headers.get("accept") or "").lower()
    if "application/json" in accept or request.query_params.get("json") == "1":
        return {"configured": True, "provider": "github", "redirect_url": url}
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/sso/github/callback")
async def sso_github_callback(
    request: Request,
    response: Response,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    if error:
        return RedirectResponse(f"{_frontend_url()}/login?sso_error={error}", status_code=302)
    if not code or not state:
        raise HTTPException(400, "Missing code or state")
    _verify_sso_state(request, state, "github")

    import sso as _sso
    db = get_db()
    async with httpx.AsyncClient(timeout=20.0) as client:
        tok_r = await client.post(
            _sso.GITHUB_TOKEN_URL,
            json={
                "client_id": _sso._env("GITHUB_CLIENT_ID"),
                "client_secret": _sso._env("GITHUB_CLIENT_SECRET"),
                "code": code,
            },
            headers={"Accept": "application/json"},
        )
        if tok_r.status_code != 200:
            raise HTTPException(400, "GitHub token exchange failed")
        access = tok_r.json().get("access_token")
        if not access:
            raise HTTPException(400, "GitHub did not return an access token")
        hdr = {
            "Authorization": f"Bearer {access}",
            "Accept": "application/vnd.github+json",
        }
        ui_r = await client.get(_sso.GITHUB_USER_URL, headers=hdr)
        if ui_r.status_code != 200:
            raise HTTPException(400, "GitHub user profile failed")
        profile = ui_r.json()
        email = profile.get("email")
        if not email:
            em_r = await client.get(_sso.GITHUB_EMAILS_URL, headers=hdr)
            if em_r.status_code == 200:
                for row in em_r.json() or []:
                    if row.get("primary") and row.get("email"):
                        email = row["email"]
                        break
                if not email:
                    for row in em_r.json() or []:
                        if row.get("email"):
                            email = row["email"]
                            break

    user = await _oauth_login_or_create_user(
        db,
        email=email or "",
        name=profile.get("name") or profile.get("login"),
        provider="github",
    )
    from auth import create_access_token, set_session_cookie, csrf_token_for
    from audit import audit

    token = create_access_token(user["id"], user["email"], user.get("role") or "user")
    set_session_cookie(response, token)
    _clear_sso_cookies(response)
    await audit(
        db, action="user.sso_login",
        actor_user_id=user["id"],
        resource_type="user", resource_id=user["id"],
        after={"provider": "github"},
        request=request,
    )
    return RedirectResponse(
        f"{_frontend_url()}/dashboard?sso=github&csrf_token={csrf_token_for(token)}",
        status_code=302,
    )
