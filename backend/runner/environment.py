"""v1.1.0 — per-execution environment + credential-role resolution.

Environments (multi-URL + multi-role credentials) have existed as data
since Phase 9.1.5, but the runner always tested `project.url` with
`project.auth_*`. This module closes that gap: the dispatcher calls
`resolve_execution_environment` once per execution and runs against an
"effective project" — the project merged with the selected
environment's URL, auth settings, and the requested credential role.

Selection order for the environment:
  execution.env_id (explicit, from the run dialog / change-testing
  branch rule) → project.active_env_id → none (Default env =
  project.url + project.auth_*).

Credential selection within the environment (encrypted values are kept
encrypted — the existing login path decrypts):
  execution.credential_role exact match → "user" fallback →
  env legacy auth_username/auth_password → project auth.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("greenlight.runner.environment")

_ENV_AUTH_FIELDS = (
    "auth_type", "auth_login_url",
    "auth_username", "auth_password",
    "auth_username_selector", "auth_password_selector",
    "auth_submit_selector", "auth_success_indicator",
    "auth_bearer_token", "auth_bearer_header",
)


def select_encrypted_credential(env: Dict[str, Any], role: Optional[str]) -> Optional[Dict[str, Any]]:
    """Pick a credential entry by role, falling back to 'user'.
    Returns the raw (encrypted-password) entry, or None."""
    creds = env.get("credentials") or []
    wanted = []
    if role:
        wanted.append(role.strip().lower())
    if "user" not in wanted:
        wanted.append("user")
    for want in wanted:
        for c in creds:
            if (c.get("role") or "").strip().lower() == want and c.get("email"):
                return c
    return None


def merge_environment_into_project(
    project: Dict[str, Any],
    env: Dict[str, Any],
    role: Optional[str] = None,
) -> Dict[str, Any]:
    """Pure merge — returns a copy of `project` with the environment's
    URL/auth applied and the role's credentials selected."""
    eff = dict(project)
    if env.get("url"):
        eff["url"] = env["url"]
    for k in _ENV_AUTH_FIELDS:
        if env.get(k):
            eff[k] = env[k]
    cred = select_encrypted_credential(env, role)
    if cred:
        eff["auth_username"] = cred.get("email")
        eff["auth_password"] = cred.get("password")
        if (eff.get("auth_type") or "none").lower() == "none":
            eff["auth_type"] = "form"
        eff["_credential_role"] = (cred.get("role") or "").lower()
    elif role and role != "user":
        logger.warning(
            "environment %s has no credential for role %r (and no 'user' fallback)",
            env.get("id"), role,
        )
    return eff


async def resolve_execution_environment(
    db,
    execution_id: str,
    project: Dict[str, Any],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Load the execution's environment selection and return
    (effective_project, env_doc_or_None). Never raises — any lookup
    failure degrades to the plain project (Default env)."""
    try:
        e = await db.executions.find_one(
            {"id": execution_id},
            {"_id": 0, "env_id": 1, "credential_role": 1},
        ) or {}
        env_id = e.get("env_id") or project.get("active_env_id")
        role = (e.get("credential_role") or "user").strip().lower()
        if not env_id:
            return project, None
        env = await db.environments.find_one(
            {"id": env_id, "project_id": project.get("id")}, {"_id": 0},
        )
        if not env:
            logger.warning(
                "execution %s references missing environment %s — using Default",
                execution_id, env_id,
            )
            return project, None
        eff = merge_environment_into_project(project, env, role)
        # Stamp what we actually resolved so the UI/report can show it.
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "env_id": env.get("id"),
                "env_name": env.get("name") or "Default",
                "credential_role": eff.get("_credential_role") or role,
            }},
        )
        return eff, env
    except Exception:
        logger.exception("environment resolution failed for %s", execution_id)
        return project, None
