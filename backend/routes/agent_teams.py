"""Phase D1/D2 — Teams chat-agent routes.

Inbound (public paths; the auth is transport-level — same posture as
/api/github/webhook/):

  POST /api/agent/teams/messages
      D1 Teams outgoing-webhook receiver. Verifies the HMAC security
      token, routes the message through `agent_chat.handle_teams_activity`
      and returns the reply activity Teams renders in-thread.

  POST /api/agent/teams/bot
      D2 Azure Bot Framework receiver. Validates the Microsoft-signed
      JWT, routes through `agent_bot.handle_bot_activity` (same brain,
      Adaptive-Card replies) and delivers the reply via the Connector
      REST API instead of the HTTP response.

Authenticated management surface (Settings → Teams agent):

  POST   /api/agent/teams/binding-codes      → one-time link code
  GET    /api/agent/teams/bindings           → my bound chat identities
  DELETE /api/agent/teams/bindings/{id}      → revoke a binding
  GET    /api/agent/actions                  → my agent audit trail
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from routes.dependencies import get_db

logger = logging.getLogger("greenlight.agent_teams")

router = APIRouter()


def _require_user(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required")
    return user_id


@router.post("/agent/teams/messages")
async def teams_messages(request: Request):
    """Teams outgoing-webhook receiver.

    Teams expects a 200 with a message activity within ~5 seconds; any
    longer-running work (plan generation) is kicked to the background
    by the handler and the reply links to live progress instead.
    """
    import agent_chat

    secrets_b64 = agent_chat.teams_webhook_secrets()
    if not secrets_b64:
        # Not configured — explicit 503 so an operator probing the route
        # gets a clear signal instead of a silent auth failure.
        raise HTTPException(
            503,
            "Teams agent is not configured. Set TEAMS_OUTGOING_WEBHOOK_SECRETS "
            "to the security token from your Teams outgoing webhook.",
        )

    body = await request.body()
    auth_header = request.headers.get("authorization")
    if not agent_chat.verify_teams_hmac(secrets_b64, body, auth_header):
        raise HTTPException(401, "Invalid HMAC signature")

    try:
        activity = json.loads(body.decode("utf-8"))
    except Exception:
        raise HTTPException(400, "Body is not valid JSON")
    if not isinstance(activity, dict):
        raise HTTPException(400, "Body must be a JSON object")

    db = get_db()
    try:
        reply_text = await agent_chat.handle_teams_activity(db, activity)
    except Exception:
        logger.exception("teams agent activity handling failed")
        reply_text = (
            "Something went wrong on my side handling that. The error is logged "
            "with a request id — try again, or check Greenlight directly."
        )
    # Teams renders this as the bot's threaded reply.
    return JSONResponse({"type": "message", "text": reply_text})


@router.post("/agent/teams/bot")
async def teams_bot_messages(request: Request):
    """Azure Bot Framework receiver (D2).

    Bot Framework delivery is asynchronous: Microsoft expects a bare 2xx
    from this endpoint and the bot posts its reply through the Connector
    REST API (which is what also enables proactive posting later).
    """
    import agent_bot

    if not agent_bot.bot_configured():
        raise HTTPException(
            503,
            "Teams bot is not configured. Set MICROSOFT_APP_ID and "
            "MICROSOFT_APP_PASSWORD from your Azure Bot registration.",
        )

    auth_header = (request.headers.get("authorization") or "").strip()
    parts = auth_header.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(401, "Missing bearer token")
    token = parts[1]

    try:
        activity = json.loads((await request.body()).decode("utf-8"))
    except Exception:
        raise HTTPException(400, "Body is not valid JSON")
    if not isinstance(activity, dict):
        raise HTTPException(400, "Body must be a JSON object")

    jwks = await agent_bot.get_botframework_jwks()
    try:
        try:
            agent_bot.verify_bot_jwt(
                token, agent_bot.bot_app_id(), jwks,
                service_url=activity.get("serviceUrl"),
            )
        except agent_bot.BotAuthError as e:
            # Key rotation: an unknown kid is the one failure worth one
            # forced JWKS refetch before rejecting.
            if "signing key" not in str(e):
                raise
            jwks = await agent_bot.get_botframework_jwks(force=True)
            agent_bot.verify_bot_jwt(
                token, agent_bot.bot_app_id(), jwks,
                service_url=activity.get("serviceUrl"),
            )
    except agent_bot.BotAuthError as e:
        logger.warning("bot framework auth rejected: %s", e)
        raise HTTPException(401, "Invalid Bot Framework token")

    db = get_db()
    try:
        reply = await agent_bot.handle_bot_activity(db, activity)
    except Exception:
        logger.exception("teams bot activity handling failed")
        reply = {
            "type": "message",
            "text": (
                "Something went wrong on my side handling that. The error is "
                "logged — try again, or check Greenlight directly."
            ),
        }
    if reply:
        conv_id = str((activity.get("conversation") or {}).get("id") or "")
        service_url = activity.get("serviceUrl") or ""
        if conv_id and service_url:
            await agent_bot.send_activity(
                service_url, conv_id, reply,
                reply_to_id=activity.get("id"),
            )
    return JSONResponse({}, status_code=200)


@router.post("/agent/teams/binding-codes")
async def create_teams_binding_code(request: Request):
    """Mint a one-time `link GL-XXXXXX` code (15-minute TTL)."""
    import agent_chat

    db = get_db()
    user_id = _require_user(request)
    out = await agent_chat.create_binding_code(db, user_id)
    return {
        **out,
        "instructions": (
            "In any Teams channel with the Greenlight outgoing webhook installed, "
            f"@mention the bot and send: link {out['code']}"
        ),
    }


@router.get("/agent/teams/bindings")
async def list_teams_bindings(request: Request):
    import agent_chat

    db = get_db()
    user_id = _require_user(request)
    rows = await db.agent_bindings.find(
        {"user_id": user_id},
        {"_id": 0, "id": 1, "provider": 1, "chat_user_name": 1, "tenant_id": 1,
         "default_project_id": 1, "created_at": 1, "last_used_at": 1},
    ).sort("created_at", -1).to_list(50)
    import agent_bot
    return {
        "bindings": rows,
        "configured": bool(agent_chat.teams_webhook_secrets()),
        "bot_configured": agent_bot.bot_configured(),
    }


@router.delete("/agent/teams/bindings/{binding_id}")
async def revoke_teams_binding(binding_id: str, request: Request):
    db = get_db()
    user_id = _require_user(request)
    res = await db.agent_bindings.delete_one({"id": binding_id, "user_id": user_id})
    if res.deleted_count == 0:
        raise HTTPException(404, "Binding not found")
    return {"ok": True}


@router.get("/agent/actions")
async def list_agent_actions(request: Request, limit: int = 50):
    """The caller's own agent audit trail — every intent the chat agent
    handled on their behalf, with approval state and linked executions."""
    db = get_db()
    user_id = _require_user(request)
    limit = max(1, min(int(limit or 50), 200))
    rows = await db.agent_actions.find(
        {"user_id": user_id}, {"_id": 0},
    ).sort("created_at", -1).to_list(limit)
    return {"actions": rows}
