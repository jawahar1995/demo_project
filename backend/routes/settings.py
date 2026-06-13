"""Settings management routes."""
from fastapi import APIRouter, Depends, HTTPException
from typing import Dict, Any
import os

from routes.dependencies import get_current_user, get_db, require_admin
from models.schemas import SettingsIn
from llm_service import get_settings, list_openrouter_models
from pydantic import BaseModel, EmailStr
from digest_service import DEFAULT_FROM

router = APIRouter()


class EmailTestIn(BaseModel):
    recipient: EmailStr
    kind: str = "verification"


AI_SETTING_FIELDS = {"openrouter_api_key", "model", "vision_model"}


def _user_id(user: dict | None) -> str | None:
    return user.get("id") if isinstance(user, dict) else None


@router.get("/settings")
async def settings_get(user: dict = Depends(get_current_user)):
    db = get_db()
    s = await get_settings(db, user_id=_user_id(user))
    s.pop("_id", None)
    # mask OpenRouter key — and surface key_source so the UI can render
    # the right indicator ("personal" / "platform" / "none").
    env_or = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if s.get("openrouter_api_key"):
        s["openrouter_api_key_set"] = True
        s["openrouter_api_key_masked"] = "sk-or-•••" + s["openrouter_api_key"][-4:]
        s["openrouter_key_source"] = "personal"
    elif env_or:
        s["openrouter_api_key_set"] = True
        s["openrouter_api_key_masked"] = "sk-or-•••" + env_or[-4:]
        s["openrouter_key_source"] = "platform"
    else:
        s["openrouter_api_key_set"] = False
        s["openrouter_api_key_masked"] = ""
        s["openrouter_key_source"] = "none"
    s.pop("openrouter_api_key", None)
    # mask Resend key. Database settings override deployment env, but the UI
    # should still show that email is configured when RESEND_API_KEY is present.
    env_resend = (os.environ.get("RESEND_API_KEY") or "").strip()
    if s.get("resend_api_key"):
        s["resend_api_key_set"] = True
        s["resend_api_key_masked"] = "re_•••" + s["resend_api_key"][-4:]
        s["resend_key_source"] = "settings"
    elif env_resend:
        s["resend_api_key_set"] = True
        s["resend_api_key_masked"] = "re_•••" + env_resend[-4:]
        s["resend_key_source"] = "env"
    else:
        s["resend_api_key_set"] = False
        s["resend_api_key_masked"] = ""
        s["resend_key_source"] = "none"
    s.pop("resend_api_key", None)
    # vision routing — tell the UI which model image-bearing calls
    # (failure-screenshot heal, change analysis) will actually use.
    from llm_service import resolve_vision_model, is_vision_model
    s.setdefault("vision_model", "")
    s["effective_vision_model"] = resolve_vision_model(s)
    s["model_supports_vision"] = is_vision_model(s.get("model") or "")
    # echo digest defaults
    s.setdefault("digest_from_email", DEFAULT_FROM)
    s.setdefault("digest_global_enabled", False)
    s.setdefault("digest_global_frequency", "weekly")
    s.setdefault("digest_global_recipients", "")
    return s


@router.put("/settings")
async def settings_put(s: SettingsIn, user: dict = Depends(get_current_user)):
    db = get_db()
    payload = s.model_dump(exclude_unset=True)
    non_ai_fields = set(payload) - AI_SETTING_FIELDS
    if non_ai_fields and (user.get("role") or "user") != "admin":
        raise HTTPException(403, "Admin access required")

    user_upd: Dict[str, Any] = {"id": user["id"], "user_id": user["id"]}
    global_upd: Dict[str, Any] = {"id": "global"}
    if s.openrouter_api_key is not None and s.openrouter_api_key != "":
        user_upd["openrouter_api_key"] = s.openrouter_api_key
    if s.model is not None:
        user_upd["model"] = (s.model or "").strip()
    if s.vision_model is not None:
        raw_vision_model = (s.vision_model or "").strip()
        user_upd["vision_model"] = "" if raw_vision_model.lower() == "auto" else raw_vision_model
    if s.resend_api_key is not None and s.resend_api_key != "":
        global_upd["resend_api_key"] = s.resend_api_key
    if s.digest_from_email is not None:
        global_upd["digest_from_email"] = s.digest_from_email
    if s.digest_global_enabled is not None:
        global_upd["digest_global_enabled"] = bool(s.digest_global_enabled)
    if s.digest_global_frequency is not None:
        global_upd["digest_global_frequency"] = s.digest_global_frequency
    if s.digest_global_recipients is not None:
        global_upd["digest_global_recipients"] = s.digest_global_recipients
    if len(user_upd) > 2:
        await db.user_settings.update_one(
            {"id": user["id"]},
            {"$set": user_upd},
            upsert=True,
        )
    if len(global_upd) > 1:
        await db.settings.update_one({"id": "global"}, {"$set": global_upd}, upsert=True)
    return await settings_get(user)


@router.delete("/settings/openrouter-key")
async def clear_openrouter_key(user: dict = Depends(get_current_user)):
    db = get_db()
    await db.user_settings.update_one({"id": user["id"]}, {"$set": {"openrouter_api_key": ""}}, upsert=True)
    return await settings_get(user)


@router.delete("/settings/resend-key")
async def clear_resend_key(_admin: dict = Depends(require_admin)):
    db = get_db()
    await db.settings.update_one({"id": "global"}, {"$set": {"resend_api_key": ""}}, upsert=True)
    return await settings_get(_admin)


@router.get("/settings/models")
async def settings_models(user: dict = Depends(get_current_user)):
    db = get_db()
    s = await get_settings(db, user_id=_user_id(user))
    models = await list_openrouter_models(s.get("openrouter_api_key") or None)
    return {"models": models}


@router.post("/settings/email/test")
async def settings_email_test(body: EmailTestIn, _admin: dict = Depends(require_admin)):
    db = get_db()
    from digest_service import send_digest_email, get_email_settings

    kind = (body.kind or "verification").strip().lower()
    label = "password reset" if kind == "reset" else "verification"
    cfg = await get_email_settings(db)
    subject = f"Greenlight {label} email test"
    html = f"""
    <div style="font-family:Inter,Arial,sans-serif;background:#f3f4f6;padding:28px;color:#111827;">
      <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;padding:24px;">
        <div style="font-size:12px;letter-spacing:0.24em;text-transform:uppercase;color:#059669;font-weight:700;">Greenlight</div>
        <h1 style="font-size:24px;margin:10px 0;">Email delivery test</h1>
        <p style="font-size:14px;line-height:1.6;color:#4b5563;">
          This confirms Greenlight can send {label} emails through the configured Resend account.
        </p>
      </div>
    </div>
    """
    text = f"Greenlight email delivery test for {label} emails."
    ok, message = await send_digest_email(db, [str(body.recipient)], subject, html, text)
    return {
        "ok": bool(ok),
        "sent": bool(ok),
        "message": message,
        "recipient": str(body.recipient),
        "from": cfg.get("digest_from_email") or "",
        "kind": label,
    }
