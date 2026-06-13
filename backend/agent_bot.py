"""Phase D2 — Azure Bot Framework transport for the Greenlight chat agent.

D1 (`agent_chat.py`) speaks the Teams *outgoing-webhook* transport: it
can only reply to a message that @mentioned the bot. This module adds
the registered-bot transport on top of the same brain:

  Bot Framework  →  /api/agent/teams/bot
        │ JWT verify (Microsoft-signed, audience = MICROSOFT_APP_ID)
        ▼
  conversation-reference capture (lets us post back later, unprompted)
        ▼
  card-submit → text mapping ("Approve" button → "approve")
        ▼
  agent_chat.handle_teams_activity  (unchanged D1 brain: intents,
        approvals, RBAC, audit)
        ▼
  reply activity — Adaptive Card with real buttons when a proposal is
        pending, plain markdown otherwise — delivered via the
        Connector REST API (POST {serviceUrl}/v3/conversations/…)

Proactive messaging: executions started from chat carry an
`agent_thread` stamp ({provider, thread_id}). When the run finishes the
dispatcher calls `notify_agent_thread_run_finished`, which looks up the
stored conversation reference for that thread and posts a run-finished
card into it — closing the ask → approve → "here's your result" loop.

Security posture:
  * Inbound: full JWT validation against Microsoft's published JWKS
    (issuer api.botframework.com, audience = our App ID, RS256,
    `serviceurl` claim must match the activity's serviceUrl).
  * Outbound: client-credentials token from login.microsoftonline.com,
    scoped to api.botframework.com. Proactive sends only ever target a
    serviceUrl captured from a JWT-verified inbound activity — never a
    URL taken from unauthenticated input.
  * Identity/RBAC: bindings are shared with D1 (provider "teams"), so
    an account linked via the outgoing webhook keeps working through
    the bot, and every action still re-checks the bound user's role.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx
import jwt as pyjwt

logger = logging.getLogger("greenlight.agent_bot")

BOTFRAMEWORK_ISSUER = "https://api.botframework.com"
BOTFRAMEWORK_OPENID_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"
JWKS_CACHE_TTL_SECONDS = 24 * 3600
TOKEN_REFRESH_MARGIN_SECONDS = 300
JWT_LEEWAY_SECONDS = 300


def now_utc():
    from agent_chat import now_utc as _n
    return _n()


def _iso(dt) -> str:
    return dt.isoformat()


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def bot_app_id() -> str:
    return (os.environ.get("MICROSOFT_APP_ID") or "").strip()


def bot_app_password() -> str:
    return (os.environ.get("MICROSOFT_APP_PASSWORD") or "").strip()


def bot_tenant_id() -> str:
    """Only needed for single-tenant bot registrations; multi-tenant bots
    authenticate against the shared `botframework.com` tenant."""
    return (os.environ.get("MICROSOFT_APP_TENANT_ID") or "").strip()


def bot_configured() -> bool:
    return bool(bot_app_id() and bot_app_password())


# ---------------------------------------------------------------------------
# Inbound auth — Bot Framework JWT (Microsoft calls us)
# ---------------------------------------------------------------------------

class BotAuthError(Exception):
    """Raised when an inbound Bot Framework JWT fails validation."""


_jwks_cache: Dict[str, Any] = {"keys": None, "fetched_at": 0.0}


async def get_botframework_jwks(force: bool = False) -> Dict[str, Any]:
    """Fetch (and cache for 24 h) Microsoft's Bot Framework signing keys."""
    if (
        not force
        and _jwks_cache["keys"]
        and time.time() - _jwks_cache["fetched_at"] < JWKS_CACHE_TTL_SECONDS
    ):
        return _jwks_cache["keys"]
    async with httpx.AsyncClient(timeout=10.0) as cx:
        conf = (await cx.get(BOTFRAMEWORK_OPENID_URL)).json()
        jwks = (await cx.get(conf["jwks_uri"])).json()
    _jwks_cache["keys"] = jwks
    _jwks_cache["fetched_at"] = time.time()
    return jwks


def verify_bot_jwt(
    token: str,
    app_id: str,
    jwks: Dict[str, Any],
    *,
    service_url: Optional[str] = None,
    leeway: int = JWT_LEEWAY_SECONDS,
) -> Dict[str, Any]:
    """Validate an inbound Bot Framework JWT. Returns the claims.

    Checks (per the Bot Framework auth spec): RS256 signature against
    the published JWKS, issuer api.botframework.com, audience = our App
    ID, expiry (with clock-skew leeway), and — when the activity has a
    serviceUrl — that it matches the token's `serviceurl` claim.
    """
    if not token:
        raise BotAuthError("missing bearer token")
    if not app_id:
        raise BotAuthError("bot is not configured")
    try:
        header = pyjwt.get_unverified_header(token)
    except Exception as e:
        raise BotAuthError(f"malformed token: {e}") from e
    kid = header.get("kid")
    key = None
    for jwk in (jwks or {}).get("keys", []):
        if jwk.get("kid") == kid:
            try:
                key = pyjwt.PyJWK(jwk).key
            except Exception as e:  # unsupported kty etc.
                raise BotAuthError(f"unusable signing key: {e}") from e
            break
    if key is None:
        raise BotAuthError("no matching signing key (kid)")
    try:
        claims = pyjwt.decode(
            token,
            key=key,
            algorithms=["RS256"],
            audience=app_id,
            issuer=BOTFRAMEWORK_ISSUER,
            leeway=leeway,
            options={"require": ["exp", "iss", "aud"]},
        )
    except Exception as e:
        raise BotAuthError(f"token validation failed: {e}") from e
    claim_url = (claims.get("serviceurl") or "").rstrip("/")
    if service_url and claim_url and claim_url != service_url.rstrip("/"):
        raise BotAuthError("serviceurl claim does not match activity serviceUrl")
    return claims


# ---------------------------------------------------------------------------
# Outbound auth + Connector REST client (we call Microsoft)
# ---------------------------------------------------------------------------

_token_cache: Dict[str, Any] = {"token": None, "expires_at": 0.0}


def _token_endpoint() -> str:
    tenant = bot_tenant_id() or "botframework.com"
    return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"


async def get_connector_token(force: bool = False) -> Optional[str]:
    """Client-credentials token for the Connector API, cached until close
    to expiry. Returns None (and logs) on failure — callers degrade to
    'no proactive message' rather than erroring the run."""
    if (
        not force
        and _token_cache["token"]
        and time.time() < _token_cache["expires_at"] - TOKEN_REFRESH_MARGIN_SECONDS
    ):
        return _token_cache["token"]
    if not bot_configured():
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as cx:
            r = await cx.post(_token_endpoint(), data={
                "grant_type": "client_credentials",
                "client_id": bot_app_id(),
                "client_secret": bot_app_password(),
                "scope": "https://api.botframework.com/.default",
            })
            if r.status_code != 200:
                logger.warning("connector token request failed: %s %s",
                               r.status_code, (r.text or "")[:200])
                return None
            body = r.json()
    except Exception as e:
        logger.warning("connector token request exception: %s", e)
        return None
    _token_cache["token"] = body.get("access_token")
    _token_cache["expires_at"] = time.time() + int(body.get("expires_in") or 3600)
    return _token_cache["token"]


async def send_activity(
    service_url: str,
    conversation_id: str,
    activity: Dict[str, Any],
    reply_to_id: Optional[str] = None,
) -> bool:
    """POST an activity to a conversation via the Connector REST API.
    With reply_to_id the message lands as a threaded reply; without it,
    as a new message in the conversation. Returns True on 2xx."""
    token = await get_connector_token()
    if not token:
        return False
    base = f"{service_url.rstrip('/')}/v3/conversations/{quote(conversation_id, safe='')}/activities"
    url = f"{base}/{quote(reply_to_id, safe='')}" if reply_to_id else base
    payload = {"type": "message", **activity}
    try:
        async with httpx.AsyncClient(timeout=15.0) as cx:
            r = await cx.post(url, json=payload,
                              headers={"Authorization": f"Bearer {token}"})
            ok = 200 <= r.status_code < 300
            if not ok:
                logger.warning("connector send failed: %s %s",
                               r.status_code, (r.text or "")[:200])
            return ok
    except Exception as e:
        logger.warning("connector send exception: %s", e)
        return False


# ---------------------------------------------------------------------------
# Conversation references — the key D2 capability
# ---------------------------------------------------------------------------

async def ensure_bot_indexes(db) -> None:
    """Idempotent — called at server startup next to ensure_agent_indexes."""
    try:
        await db.agent_conversation_refs.create_index(
            [("provider", 1), ("conversation_id", 1)],
            unique=True, background=True, name="conv_ref_identity",
        )
    except Exception:  # noqa: BLE001 — index races are non-fatal, but B7: never silent
        logger.warning("agent_conversation_refs index creation failed", exc_info=True)


def build_conversation_reference(activity: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract the minimal reference needed to post back into this
    conversation later. Returns None when the activity lacks the basics."""
    conv = activity.get("conversation") or {}
    service_url = (activity.get("serviceUrl") or "").strip()
    conversation_id = str(conv.get("id") or "")
    if not service_url or not conversation_id:
        return None
    tenant = ((activity.get("channelData") or {}).get("tenant") or {})
    bot = activity.get("recipient") or {}
    return {
        "provider": "teams",
        "conversation_id": conversation_id,
        "service_url": service_url,
        "conversation_type": conv.get("conversationType") or "",
        "is_group": bool(conv.get("isGroup")),
        "tenant_id": str(tenant.get("id") or ""),
        "bot_id": str(bot.get("id") or ""),
        "channel_id": activity.get("channelId") or "msteams",
        "last_activity_id": str(activity.get("id") or ""),
    }


async def save_conversation_reference(db, activity: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ref = build_conversation_reference(activity)
    if not ref:
        return None
    await db.agent_conversation_refs.update_one(
        {"provider": ref["provider"], "conversation_id": ref["conversation_id"]},
        {"$set": {**ref, "updated_at": _iso(now_utc())}},
        upsert=True,
    )
    return ref


async def get_conversation_reference(db, thread_id: str) -> Optional[Dict[str, Any]]:
    if not thread_id:
        return None
    return await db.agent_conversation_refs.find_one(
        {"provider": "teams", "conversation_id": thread_id}, {"_id": 0},
    )


# ---------------------------------------------------------------------------
# Adaptive Cards
# ---------------------------------------------------------------------------

def _adaptive_attachment(card: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "contentType": "application/vnd.microsoft.card.adaptive",
        "content": {
            "type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4",
            **card,
        },
    }


def build_approval_card(proposal_text: str, pending: Dict[str, Any]) -> Dict[str, Any]:
    """Approve / Cancel buttons for a pending proposal. The buttons
    submit {gl_action: ...}, which the activity handler maps back onto
    the same 'approve'/'cancel' intents the typed words hit — so the
    D1 approval state machine (TTL, RBAC re-check, audit) is reused
    verbatim and typing the words still works."""
    from agent_chat import _project_link
    body: List[Dict[str, Any]] = [
        {"type": "TextBlock", "text": proposal_text, "wrap": True},
        {
            "type": "TextBlock",
            "isSubtle": True,
            "size": "Small",
            "wrap": True,
            "text": "Buttons act as your typed reply — nothing runs without this approval.",
        },
    ]
    actions: List[Dict[str, Any]] = [
        {"type": "Action.Submit", "title": "✅ Approve",
         "data": {"gl_action": "approve"}},
        {"type": "Action.Submit", "title": "✖️ Cancel",
         "data": {"gl_action": "cancel"}},
    ]
    if pending.get("project_id"):
        actions.append({
            "type": "Action.OpenUrl",
            "title": "Open in Greenlight",
            "url": _project_link(pending["project_id"]),
        })
    return _adaptive_attachment({"body": body, "actions": actions})


def build_run_finished_card(
    execution: Dict[str, Any],
    project: Dict[str, Any],
) -> Dict[str, Any]:
    """Proactive run-finished card posted into the requesting thread."""
    from agent_chat import _exec_link
    status = execution.get("status") or "finished"
    passed = int(execution.get("passed") or 0)
    failed = int(execution.get("failed") or 0)
    total = int(execution.get("total_cases") or 0) or (passed + failed)
    badge = {"passed": "✅", "failed": "❌", "stopped": "⏹️"}.get(status, "ℹ️")
    color = {"passed": "Good", "failed": "Attention"}.get(status, "Default")
    title = f"{badge} {project.get('name', 'Project')} — run {status.upper()}"

    facts: List[Dict[str, str]] = [
        {"title": "Result", "value": f"{passed}/{total} passed · {failed} failed"},
    ]
    if execution.get("plan_name"):
        facts.append({"title": "Plan", "value": str(execution["plan_name"])})
    if execution.get("env_name"):
        facts.append({"title": "Environment", "value": str(execution["env_name"])})
    summary = execution.get("summary") or {}
    if summary.get("healed"):
        facts.append({"title": "Self-healed", "value": str(summary["healed"])})
    gh = execution.get("github") or {}
    if gh.get("pr_number"):
        facts.append({"title": "Change", "value": f"PR #{gh['pr_number']} on {gh.get('branch') or '?'}"})

    body: List[Dict[str, Any]] = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder",
         "color": color, "text": title, "wrap": True},
        {"type": "FactSet", "facts": facts},
    ]
    actions = [{
        "type": "Action.OpenUrl",
        "title": "Open report",
        "url": _exec_link(execution["project_id"], execution["id"]),
    }]
    return _adaptive_attachment({"body": body, "actions": actions})


WELCOME_TEXT = (
    "👋 I'm **Greenlight** — I run real-browser QA on your apps and report back here.\n\n"
    "To get started, link this chat to your Greenlight account:\n"
    "1. In Greenlight, open **Settings → Teams agent** and click **Generate link code**.\n"
    "2. Send me: **link GL-XXXXXX**\n\n"
    "Then try **help**, **status**, or **test pr 42 on <project>**. "
    "I propose, you approve — nothing runs without your OK."
)


# ---------------------------------------------------------------------------
# Inbound activity handling
# ---------------------------------------------------------------------------

def extract_text_from_activity(activity: Dict[str, Any]) -> str:
    """Typed text, or the card-submit payload mapped back to a command."""
    value = activity.get("value")
    if isinstance(value, dict):
        action = (value.get("gl_action") or "").strip().lower()
        if action in ("approve", "cancel"):
            return action
        if value.get("gl_text"):
            return str(value["gl_text"])
    from agent_chat import clean_activity_text
    return clean_activity_text(activity.get("text"))


def _bot_was_added(activity: Dict[str, Any]) -> bool:
    bot_id = str((activity.get("recipient") or {}).get("id") or "")
    for m in activity.get("membersAdded") or []:
        if str(m.get("id") or "") == bot_id and bot_id:
            return True
    return False


async def handle_bot_activity(db, activity: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One inbound Bot Framework activity → one reply activity (or None
    when no reply is warranted, e.g. a member-removed system event)."""
    atype = activity.get("type") or "message"

    # Every authenticated touch refreshes the conversation reference —
    # installation events included, so proactive posting works even
    # before the first message.
    await save_conversation_reference(db, activity)

    if atype == "conversationUpdate":
        if _bot_was_added(activity):
            return {"type": "message", "text": WELCOME_TEXT}
        return None
    if atype != "message":
        return None

    text = extract_text_from_activity(activity)
    # The D1 brain reads activity["text"]; card submits arrive with the
    # payload in activity["value"] instead, so normalise before routing.
    routed = dict(activity)
    routed["text"] = text

    from agent_chat import handle_teams_activity, parse_chat_identity

    before = _iso(now_utc())
    reply_text = await handle_teams_activity(db, routed)

    # If this turn just created a proposal, upgrade the reply to an
    # Adaptive Card with real Approve/Cancel buttons.
    identity = parse_chat_identity(routed)
    conv = await db.agent_conversations.find_one(
        {
            "provider": "teams",
            "thread_id": identity["thread_id"],
            "chat_user_id": identity["chat_user_id"],
        },
        {"_id": 0, "pending_approval": 1},
    )
    pending = (conv or {}).get("pending_approval")
    if pending and (pending.get("created_at") or "") >= before:
        return {
            "type": "message",
            "attachments": [build_approval_card(reply_text, pending)],
        }
    return {"type": "message", "text": reply_text}


# ---------------------------------------------------------------------------
# Proactive: run-finished → post into the thread that asked for it
# ---------------------------------------------------------------------------

async def notify_agent_thread_run_finished(db, execution_id: str) -> bool:
    """Close the loop: if this execution was started from a chat thread
    (agent_thread stamp) and we hold a conversation reference for that
    thread (bot transport), post the result card there.

    Degrades silently: D1-only chats have no stored reference, and an
    unconfigured bot can't send — both just mean 'no proactive post',
    never a failed run. Returns True only when a card was delivered.
    """
    if not bot_configured():
        return False
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        return False
    thread = e.get("agent_thread") or {}
    if thread.get("provider") != "teams" or not thread.get("thread_id"):
        return False
    ref = await get_conversation_reference(db, thread["thread_id"])
    if not ref:
        return False
    project = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0})
    if not project:
        return False
    card = build_run_finished_card(e, project)
    ok = await send_activity(
        ref["service_url"], ref["conversation_id"],
        {"attachments": [card]},
    )
    try:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {"agent_thread.notified": bool(ok),
                      "agent_thread.notified_at": _iso(now_utc())}},
        )
    except Exception:  # noqa: BLE001 — bookkeeping must not fail the caller
        logger.exception("agent_thread notify bookkeeping failed")
    return ok
