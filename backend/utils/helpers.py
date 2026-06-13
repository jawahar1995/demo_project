"""Utility functions extracted from server.py for better organization."""

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


# ============ Time utilities ============

def now_iso() -> str:
    """Return current UTC time in ISO format."""
    return datetime.now(timezone.utc).isoformat()


# ============ ID generation ============

def new_id(prefix: str = "") -> str:
    """Generate a new unique ID with optional prefix."""
    return f"{prefix}{uuid.uuid4().hex[:12]}"


# ============ Regex patterns ============

_ROLE_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,40}$")


# ============ Credential utilities ============

def _normalise_credential(in_c: dict, prior_c: Optional[dict] = None) -> Optional[dict]:
    """Validate + canonicalise one credential entry. password is
    Fernet-encrypted at rest; an empty password on update means
    'keep existing' (same idiom as project.auth_password)."""
    from crypto_service import encrypt_secret
    role = (in_c.get("role") or "").strip().lower()
    if not _ROLE_RE.match(role):
        return None
    email = (in_c.get("email") or "").strip()
    raw_pw = in_c.get("password")
    if raw_pw in (None, ""):
        stored_pw = prior_c.get("password") if prior_c else ""
    else:
        stored_pw = encrypt_secret(str(raw_pw))
    return {
        "role": role,
        "email": email,
        "password": stored_pw or "",
        "description": str(in_c.get("description") or "")[:160],
    }


def _mask_credential(c: dict) -> dict:
    """Strip raw passwords on read; expose a tiny mask so the UI
    knows something is set."""
    out = dict(c)
    pw = out.get("password") or ""
    out["password_set"] = bool(pw)
    out["password_masked"] = ("•••" + pw[-4:]) if pw else ""
    out.pop("password", None)
    return out


# ============ Environment utilities ============

def _mask_env(e: dict) -> dict:
    """Mask sensitive environment data."""
    out = dict(e)
    out["auth_password_set"] = bool(out.get("auth_password"))
    out["auth_bearer_token_set"] = bool(out.get("auth_bearer_token"))
    out.pop("auth_password", None)
    out.pop("auth_bearer_token", None)
    # Mask the multi-role credentials too.
    out["credentials"] = [
        _mask_credential(c) for c in (out.get("credentials") or [])
        if isinstance(c, dict)
    ]
    return out


def resolve_env_credentials(
    env: dict,
    project: dict,
    requires_role: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Pick the right credential set for a given environment + role.

    Priority order:
      1. env.credentials[role == requires_role] — exact role match
      2. env.credentials[role == 'user'] — fallback default
      3. env.auth_username / env.auth_password — legacy single-cred
         shape, treated as role='user'
      4. project.auth_username / project.auth_password — last resort
         (the 'Default' env), also legacy

    Returns {role, email, password (decrypted)} or None when no
    credentials of any kind are configured."""
    from crypto_service import decrypt_secret

    role = (requires_role or "user").strip().lower()
    creds_list = (env or {}).get("credentials") or []

    # 1. exact role match in env.credentials
    for c in creds_list:
        if not isinstance(c, dict):
            continue
        if (c.get("role") or "").lower() == role:
            pw = c.get("password") or ""
            if pw:
                try:
                    pw = decrypt_secret(pw)
                except Exception:
                    pw = ""
            return {
                "role": role,
                "email": c.get("email") or "",
                "password": pw,
                "source": f"env.credentials[{role}]",
            }

    # 2. fall back to role='user' inside env
    if role != "user":
        for c in creds_list:
            if isinstance(c, dict) and (c.get("role") or "").lower() == "user":
                pw = c.get("password") or ""
                if pw:
                    try:
                        pw = decrypt_secret(pw)
                    except Exception:
                        pw = ""
                return {
                    "role": "user",
                    "email": c.get("email") or "",
                    "password": pw,
                    "source": "env.credentials[user] (fallback)",
                }

    # 3. legacy env-level single creds
    if (env or {}).get("auth_username") and (env or {}).get("auth_password"):
        try:
            pw = decrypt_secret(env["auth_password"])
        except Exception:
            pw = ""
        return {
            "role": "user",
            "email": env["auth_username"],
            "password": pw,
            "source": "env.auth_* (legacy)",
        }

    # 4. project-level auth as the absolute fallback
    if (project or {}).get("auth_username") and (project or {}).get("auth_password"):
        try:
            pw = decrypt_secret(project["auth_password"])
        except Exception:
            pw = ""
        return {
            "role": "user",
            "email": project["auth_username"],
            "password": pw,
            "source": "project.auth_* (default env)",
        }

    return None


def _mask_env_var(ev: dict) -> dict:
    """Strip raw secret values on read; keep the boolean flag and a
    masked preview so the UI knows something is set without leaking."""
    out = dict(ev)
    if out.get("secret"):
        v = out.get("value") or ""
        out["value_set"] = bool(v)
        out["value_masked"] = "•••" + str(v)[-4:] if v else ""
        out["value"] = ""  # never expose
    else:
        out["value_set"] = bool(out.get("value"))
    return out


def _normalise_env_var(in_ev: dict, prior_ev: Optional[dict] = None) -> Optional[dict]:
    """Validate + canonicalise one env-var entry. Returns None when the
    payload is invalid (missing key, bad shape). When `prior_ev` is
    given, an empty `value` for a secret means "keep the existing
    encrypted blob" — same trick we use for auth passwords."""
    from crypto_service import encrypt_secret

    key = (in_ev.get("key") or "").strip().upper()
    if not _ENV_KEY_RE.match(key):
        return None
    secret = bool(in_ev.get("secret"))
    raw = in_ev.get("value")
    if raw is None:
        raw = ""
    if secret:
        if raw == "" and prior_ev is not None and prior_ev.get("value"):
            stored = prior_ev["value"]  # keep existing ciphertext
        else:
            stored = encrypt_secret(str(raw)) if raw else ""
    else:
        stored = str(raw)
    out = {
        "key": key,
        "value": stored,
        "secret": secret,
        "description": str(in_ev.get("description") or "")[:240],
        "status": in_ev.get("status") if in_ev.get("status") in (
            "active", "suggested", "rejected"
        ) else "active",
        "source": in_ev.get("source") if in_ev.get("source") in (
            "user", "ai"
        ) else "user",
        "rationale": str(in_ev.get("rationale") or "")[:240],
    }
    return out


# ============ Project utilities ============

def _mask_project(p: dict) -> dict:
    """Mask sensitive project data."""
    out = dict(p)
    from crypto_service import decrypt_secret
    if out.get("github_token"):
        tok = decrypt_secret(out["github_token"])
        out["github_token_set"] = True
        out["github_token_masked"] = (tok[:4] + "•••" + tok[-4:]) if len(tok) > 10 else "•••"
    else:
        out["github_token_set"] = False
        out["github_token_masked"] = ""
    if out.get("webhook_secret"):
        sec = decrypt_secret(out["webhook_secret"])
        out["webhook_secret_set"] = True
        out["webhook_secret_masked"] = "•••" + sec[-4:] if sec else ""
    else:
        out["webhook_secret_set"] = False
        out["webhook_secret_masked"] = ""
    if out.get("openrouter_api_key"):
        or_key = decrypt_secret(out["openrouter_api_key"])
        out["openrouter_api_key_set"] = True
        out["openrouter_api_key_masked"] = "sk-or-•••" + or_key[-4:] if or_key else "sk-or-•••"
    else:
        out["openrouter_api_key_set"] = False
        out["openrouter_api_key_masked"] = ""
    out.pop("github_token", None)
    out.pop("webhook_secret", None)
    out.pop("openrouter_api_key", None)
    # Mask auth secrets — never echo back the encrypted blob or plaintext
    out["auth_password_set"] = bool(out.get("auth_password"))
    out["auth_bearer_token_set"] = bool(out.get("auth_bearer_token"))
    out.pop("auth_password", None)
    out.pop("auth_bearer_token", None)
    return out



# ============ Export utilities ============

def _export_filename(name: str, ext: str) -> str:
    """Generate a safe filename for exports."""
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (name or "export"))[:60]
    return f"{safe}.{ext}"


# ============ Integration utilities ============

def _mask_issue_tracker(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Mask sensitive issue tracker configuration."""
    if not cfg:
        return {"provider": None}
    safe = {
        k: v for k, v in cfg.items()
        if k not in ("encrypted_token", "token", "webhook_secret")
    }
    safe["token_set"] = bool(cfg.get("encrypted_token"))
    safe["webhook_secret_set"] = bool(cfg.get("webhook_secret"))
    return safe


def _mask_teams_monitor(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Mask sensitive Teams monitor configuration."""
    if not cfg:
        return {"enabled": False}
    safe = {
        k: v for k, v in cfg.items()
        if k not in ("encrypted_client_secret", "client_secret")
    }
    safe["client_secret_set"] = bool(cfg.get("encrypted_client_secret"))
    return safe



# ============ Error utilities ============

def _normalize_error(msg: str) -> str:
    """Collapse error to a stable cluster key."""
    s = (msg or "").strip()
    # strip leading "<class>:" prefix
    s = re.sub(r"^[A-Za-z]+Error:\s*", "", s)
    # strip line/column/timing numbers
    s = re.sub(r"\b\d{2,}\b", "#", s)
    # strip CRLFs / collapse whitespace
    s = re.sub(r"\s+", " ", s)
    # truncate
    return s[:160].strip()


# ============ Security utilities ============

def _safe_eq(a: str, b: str) -> bool:
    """Constant-time string comparison to prevent timing attacks."""
    import secrets as _s
    return _s.compare_digest((a or "").encode(), (b or "").encode())


# ============ Plan utilities ============

async def _resolve_plan(project_id: str, plan_id: Optional[str] = None) -> Optional[dict]:
    """Return a single plan doc. plan_id wins; else project.active_plan_id; else only plan; else None."""
    from routes.dependencies import get_db
    db = get_db()
    
    if plan_id:
        return await db.test_plans.find_one({"id": plan_id, "project_id": project_id}, {"_id": 0})
    project = await db.projects.find_one({"id": project_id}, {"_id": 0, "active_plan_id": 1})
    if project and project.get("active_plan_id"):
        p = await db.test_plans.find_one(
            {"id": project["active_plan_id"], "project_id": project_id}, {"_id": 0}
        )
        if p:
            return p
    plans = await db.test_plans.find({"project_id": project_id}, {"_id": 0}).to_list(50)
    return plans[0] if len(plans) == 1 else None


async def _ensure_default_plan(project_id: str) -> dict:
    """Create a Default plan if project has none, set as active."""
    from routes.dependencies import get_db
    db = get_db()
    
    p = await db.test_plans.find_one({"project_id": project_id}, {"_id": 0})
    if p and p.get("id"):
        return p
    if p and not p.get("id"):
        # legacy doc without id — migrate in place
        plan_id = new_id("plan_")
        await db.test_plans.update_one(
            {"_id": p.get("_id")} if "_id" in p else {"project_id": project_id, "id": {"$exists": False}},
            {"$set": {"id": plan_id, "name": "Default", "ai_generated": p.get("ai_generated", False), "created_at": p.get("updated_at") or now_iso()}},
        )
        await db.projects.update_one({"id": project_id}, {"$set": {"active_plan_id": plan_id}})
        return await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    # No plan at all — create empty default
    plan_id = new_id("plan_")
    doc = {
        "id": plan_id,
        "project_id": project_id,
        "name": "Default",
        "description": "",
        "modules": [],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.test_plans.insert_one(doc)
    await db.projects.update_one({"id": project_id}, {"$set": {"active_plan_id": plan_id}})
    return doc
