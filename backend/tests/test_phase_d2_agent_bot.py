"""Phase D2 — Azure Bot Framework transport unit tests.

Covers: inbound JWT validation (signature, issuer, audience, expiry,
serviceurl claim, key rotation), card-submit → text mapping,
conversation-reference capture, Adaptive Card shapes, the activity
handler's approval-card upgrade, and the proactive run-finished
notifier. No Mongo, no FastAPI, no live network (respx where HTTP is
exercised).
"""
import base64
import time

import httpx
import pytest
import respx
import jwt as pyjwt
from cryptography.hazmat.primitives.asymmetric import rsa

import agent_bot
from agent_bot import (
    BotAuthError,
    build_approval_card,
    build_conversation_reference,
    build_run_finished_card,
    extract_text_from_activity,
    handle_bot_activity,
    notify_agent_thread_run_finished,
    verify_bot_jwt,
)

pytestmark = pytest.mark.unit

APP_ID = "11111111-2222-3333-4444-555555555555"
SERVICE_URL = "https://smba.trafficmanager.net/amer/"

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _b64url_uint(n: int) -> str:
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _jwks_for(key, kid="test-key") -> dict:
    pub = key.public_key().public_numbers()
    return {"keys": [{
        "kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid,
        "n": _b64url_uint(pub.n), "e": _b64url_uint(pub.e),
    }]}


JWKS = _jwks_for(_KEY)


def _token(key=_KEY, kid="test-key", **overrides) -> str:
    claims = {
        "iss": "https://api.botframework.com",
        "aud": APP_ID,
        "exp": int(time.time()) + 600,
        "serviceurl": SERVICE_URL,
        **overrides,
    }
    claims = {k: v for k, v in claims.items() if v is not None}
    return pyjwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


# --- inbound JWT validation ---------------------------------------------

def test_jwt_accepts_valid_token():
    claims = verify_bot_jwt(_token(), APP_ID, JWKS, service_url=SERVICE_URL)
    assert claims["aud"] == APP_ID


def test_jwt_rejects_wrong_audience():
    with pytest.raises(BotAuthError):
        verify_bot_jwt(_token(aud="some-other-app"), APP_ID, JWKS)


def test_jwt_rejects_wrong_issuer():
    with pytest.raises(BotAuthError):
        verify_bot_jwt(_token(iss="https://evil.example.com"), APP_ID, JWKS)


def test_jwt_rejects_expired_beyond_leeway():
    with pytest.raises(BotAuthError):
        verify_bot_jwt(
            _token(exp=int(time.time()) - 4000), APP_ID, JWKS, leeway=300,
        )


def test_jwt_rejects_wrong_signing_key():
    # Signed by a different key but advertising the known kid.
    with pytest.raises(BotAuthError):
        verify_bot_jwt(_token(key=_OTHER_KEY), APP_ID, JWKS)


def test_jwt_rejects_unknown_kid_with_signing_key_message():
    with pytest.raises(BotAuthError) as exc:
        verify_bot_jwt(_token(kid="rotated-away"), APP_ID, JWKS)
    # The route retries a forced JWKS refetch on this message family.
    assert "signing key" in str(exc.value)


def test_jwt_rejects_serviceurl_mismatch():
    with pytest.raises(BotAuthError):
        verify_bot_jwt(
            _token(), APP_ID, JWKS,
            service_url="https://attacker.example.com/",
        )


def test_jwt_serviceurl_trailing_slash_is_not_a_mismatch():
    claims = verify_bot_jwt(
        _token(), APP_ID, JWKS, service_url=SERVICE_URL.rstrip("/"),
    )
    assert claims["serviceurl"] == SERVICE_URL


def test_jwt_rejects_missing_token_and_unconfigured_app():
    with pytest.raises(BotAuthError):
        verify_bot_jwt("", APP_ID, JWKS)
    with pytest.raises(BotAuthError):
        verify_bot_jwt(_token(), "", JWKS)


# --- card-submit → text mapping -------------------------------------------

def test_extract_text_maps_approve_button():
    assert extract_text_from_activity({"value": {"gl_action": "approve"}}) == "approve"
    assert extract_text_from_activity({"value": {"gl_action": "cancel"}}) == "cancel"


def test_extract_text_ignores_unknown_action_and_falls_back_to_text():
    out = extract_text_from_activity(
        {"value": {"gl_action": "rm -rf"}, "text": "<at>Greenlight</at> status"},
    )
    assert out == "status"


def test_extract_text_gl_text_passthrough():
    assert extract_text_from_activity({"value": {"gl_text": "status acme"}}) == "status acme"


# --- conversation references ----------------------------------------------

def _activity(**over):
    base = {
        "type": "message",
        "id": "act-1",
        "serviceUrl": SERVICE_URL,
        "channelId": "msteams",
        "from": {"id": "29:user", "name": "Jane"},
        "recipient": {"id": "28:bot", "name": "Greenlight"},
        "conversation": {"id": "19:thread", "conversationType": "channel", "isGroup": True},
        "channelData": {"tenant": {"id": "ten-1"}},
        "text": "help",
    }
    base.update(over)
    return base


def test_build_conversation_reference_shape():
    ref = build_conversation_reference(_activity())
    assert ref == {
        "provider": "teams",
        "conversation_id": "19:thread",
        "service_url": SERVICE_URL,
        "conversation_type": "channel",
        "is_group": True,
        "tenant_id": "ten-1",
        "bot_id": "28:bot",
        "channel_id": "msteams",
        "last_activity_id": "act-1",
    }


def test_build_conversation_reference_requires_service_url_and_conv():
    assert build_conversation_reference(_activity(serviceUrl="")) is None
    assert build_conversation_reference(_activity(conversation={})) is None


# --- adaptive cards ---------------------------------------------------------

def test_approval_card_has_buttons_and_open_link():
    att = build_approval_card("**Proposed:** run plan X", {"project_id": "proj1"})
    assert att["contentType"] == "application/vnd.microsoft.card.adaptive"
    card = att["content"]
    titles = [a["type"] for a in card["actions"]]
    assert titles.count("Action.Submit") == 2
    assert titles.count("Action.OpenUrl") == 1
    datas = [a.get("data", {}).get("gl_action") for a in card["actions"]]
    assert "approve" in datas and "cancel" in datas
    assert card["body"][0]["text"].startswith("**Proposed:**")


def test_approval_card_without_project_has_no_open_link():
    att = build_approval_card("text", {})
    assert all(a["type"] != "Action.OpenUrl" for a in att["content"]["actions"])


def test_run_finished_card_shape():
    execution = {
        "id": "exec_1", "project_id": "proj1", "status": "passed",
        "passed": 18, "failed": 0, "total_cases": 18,
        "plan_name": "Smoke", "env_name": "staging",
        "summary": {"healed": 2},
        "github": {"pr_number": 42, "branch": "feat/x"},
    }
    att = build_run_finished_card(execution, {"name": "Acme"})
    card = att["content"]
    assert "Acme" in card["body"][0]["text"]
    assert "PASSED" in card["body"][0]["text"]
    facts = {f["title"]: f["value"] for f in card["body"][1]["facts"]}
    assert facts["Result"] == "18/18 passed · 0 failed"
    assert facts["Plan"] == "Smoke"
    assert facts["Self-healed"] == "2"
    assert "PR #42" in facts["Change"]
    assert card["actions"][0]["type"] == "Action.OpenUrl"
    assert "/projects/proj1/executions/exec_1" in card["actions"][0]["url"]


# --- fake db ---------------------------------------------------------------

def _apply_set(doc: dict, sets: dict) -> None:
    for k, v in sets.items():
        cur = doc
        parts = k.split(".")
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = v


class FakeColl:
    def __init__(self, docs=None):
        self.docs = [dict(d) for d in (docs or [])]

    def _match(self, q):
        for d in self.docs:
            if all(d.get(k) == v for k, v in q.items()):
                return d
        return None

    async def find_one(self, q, proj=None):
        d = self._match(q)
        return dict(d) if d else None

    async def update_one(self, q, update, upsert=False):
        d = self._match(q)
        if d is not None:
            _apply_set(d, update.get("$set", {}))
        elif upsert:
            doc = dict(q)
            _apply_set(doc, update.get("$set", {}))
            self.docs.append(doc)


class FakeDB:
    def __init__(self):
        self.agent_conversation_refs = FakeColl()
        self.agent_conversations = FakeColl()
        self.executions = FakeColl()
        self.projects = FakeColl()


# --- activity handler --------------------------------------------------------

async def test_conversation_update_bot_added_returns_welcome_and_saves_ref():
    db = FakeDB()
    activity = _activity(type="conversationUpdate", text=None,
                         membersAdded=[{"id": "28:bot"}])
    reply = await handle_bot_activity(db, activity)
    assert "link GL-XXXXXX" in reply["text"]
    assert db.agent_conversation_refs.docs[0]["conversation_id"] == "19:thread"


async def test_conversation_update_other_member_added_is_silent():
    db = FakeDB()
    activity = _activity(type="conversationUpdate", text=None,
                         membersAdded=[{"id": "29:someone"}])
    assert await handle_bot_activity(db, activity) is None


async def test_message_routes_card_submit_through_d1_brain(monkeypatch):
    import agent_chat
    seen = {}

    async def stub(db, routed):
        seen["text"] = routed.get("text")
        return "ok"

    monkeypatch.setattr(agent_chat, "handle_teams_activity", stub)
    db = FakeDB()
    reply = await handle_bot_activity(
        db, _activity(text=None, value={"gl_action": "approve"}),
    )
    assert seen["text"] == "approve"
    assert reply == {"type": "message", "text": "ok"}


async def test_message_upgrades_fresh_proposal_to_approval_card(monkeypatch):
    import agent_chat

    async def stub(db, routed):
        return "**Proposed:** run plan Smoke"

    monkeypatch.setattr(agent_chat, "handle_teams_activity", stub)
    db = FakeDB()
    # A pending approval "created" after the handler started (string ISO
    # compare — 9999 sorts after any real timestamp).
    db.agent_conversations.docs.append({
        "provider": "teams", "thread_id": "19:thread", "chat_user_id": "29:user",
        "pending_approval": {"created_at": "9999-01-01T00:00:00+00:00",
                             "project_id": "proj1"},
    })
    reply = await handle_bot_activity(db, _activity(text="run acme"))
    assert "attachments" in reply
    card = reply["attachments"][0]["content"]
    assert any(a.get("data", {}).get("gl_action") == "approve" for a in card["actions"])


async def test_message_with_stale_pending_stays_plain_text(monkeypatch):
    import agent_chat

    async def stub(db, routed):
        return "Latest run: PASSED"

    monkeypatch.setattr(agent_chat, "handle_teams_activity", stub)
    db = FakeDB()
    db.agent_conversations.docs.append({
        "provider": "teams", "thread_id": "19:thread", "chat_user_id": "29:user",
        "pending_approval": {"created_at": "2020-01-01T00:00:00+00:00"},
    })
    reply = await handle_bot_activity(db, _activity(text="status"))
    assert reply == {"type": "message", "text": "Latest run: PASSED"}


# --- proactive run-finished ---------------------------------------------------

def _configure_bot(monkeypatch):
    monkeypatch.setenv("MICROSOFT_APP_ID", APP_ID)
    monkeypatch.setenv("MICROSOFT_APP_PASSWORD", "s3cret")


async def test_notify_skips_when_bot_unconfigured(monkeypatch):
    monkeypatch.delenv("MICROSOFT_APP_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_APP_PASSWORD", raising=False)
    assert await notify_agent_thread_run_finished(FakeDB(), "exec_1") is False


async def test_notify_skips_execution_without_agent_thread(monkeypatch):
    _configure_bot(monkeypatch)
    db = FakeDB()
    db.executions.docs.append({"id": "exec_1", "project_id": "proj1", "status": "passed"})
    sent = []

    async def fake_send(*a, **k):
        sent.append(a)
        return True

    monkeypatch.setattr(agent_bot, "send_activity", fake_send)
    assert await notify_agent_thread_run_finished(db, "exec_1") is False
    assert sent == []


async def test_notify_posts_card_into_requesting_thread(monkeypatch):
    _configure_bot(monkeypatch)
    db = FakeDB()
    db.executions.docs.append({
        "id": "exec_1", "project_id": "proj1", "status": "failed",
        "passed": 7, "failed": 1, "total_cases": 8,
        "agent_thread": {"provider": "teams", "thread_id": "19:thread"},
    })
    db.projects.docs.append({"id": "proj1", "name": "Acme"})
    db.agent_conversation_refs.docs.append({
        "provider": "teams", "conversation_id": "19:thread",
        "service_url": SERVICE_URL,
    })
    sent = {}

    async def fake_send(service_url, conversation_id, activity, reply_to_id=None):
        sent.update(service_url=service_url, conversation_id=conversation_id,
                    activity=activity)
        return True

    monkeypatch.setattr(agent_bot, "send_activity", fake_send)
    assert await notify_agent_thread_run_finished(db, "exec_1") is True
    assert sent["service_url"] == SERVICE_URL
    assert sent["conversation_id"] == "19:thread"
    card = sent["activity"]["attachments"][0]["content"]
    assert "FAILED" in card["body"][0]["text"]
    # Delivery is recorded on the execution for observability.
    assert db.executions.docs[0]["agent_thread"]["notified"] is True


async def test_notify_skips_d1_only_thread_without_ref(monkeypatch):
    _configure_bot(monkeypatch)
    db = FakeDB()
    db.executions.docs.append({
        "id": "exec_1", "project_id": "proj1", "status": "passed",
        "agent_thread": {"provider": "teams", "thread_id": "19:thread"},
    })
    db.projects.docs.append({"id": "proj1", "name": "Acme"})
    assert await notify_agent_thread_run_finished(db, "exec_1") is False


# --- connector client (mocked HTTP) -------------------------------------------

@pytest.fixture(autouse=True)
def _reset_token_cache():
    agent_bot._token_cache.update(token=None, expires_at=0.0)
    yield
    agent_bot._token_cache.update(token=None, expires_at=0.0)


@pytest.mark.mocked_http
@respx.mock
async def test_connector_token_fetch_and_cache(monkeypatch):
    _configure_bot(monkeypatch)
    route = respx.post(
        "https://login.microsoftonline.com/botframework.com/oauth2/v2.0/token",
    ).mock(return_value=httpx.Response(
        200, json={"access_token": "tok-1", "expires_in": 3600},
    ))
    assert await agent_bot.get_connector_token() == "tok-1"
    assert await agent_bot.get_connector_token() == "tok-1"
    assert route.call_count == 1  # second call served from cache


@pytest.mark.mocked_http
@respx.mock
async def test_connector_token_returns_none_on_auth_failure(monkeypatch):
    _configure_bot(monkeypatch)
    respx.post(
        "https://login.microsoftonline.com/botframework.com/oauth2/v2.0/token",
    ).mock(return_value=httpx.Response(401, json={"error": "invalid_client"}))
    assert await agent_bot.get_connector_token() is None


@pytest.mark.mocked_http
@respx.mock
async def test_send_activity_posts_threaded_reply(monkeypatch):
    _configure_bot(monkeypatch)
    respx.post(
        "https://login.microsoftonline.com/botframework.com/oauth2/v2.0/token",
    ).mock(return_value=httpx.Response(
        200, json={"access_token": "tok-1", "expires_in": 3600},
    ))
    send = respx.post(
        f"{SERVICE_URL}v3/conversations/19%3Athread/activities/act-1",
    ).mock(return_value=httpx.Response(201, json={"id": "new-act"}))
    ok = await agent_bot.send_activity(
        SERVICE_URL, "19:thread", {"text": "hi"}, reply_to_id="act-1",
    )
    assert ok is True
    sent = send.calls[0].request
    assert sent.headers["authorization"] == "Bearer tok-1"


def test_single_tenant_token_endpoint(monkeypatch):
    monkeypatch.setenv("MICROSOFT_APP_TENANT_ID", "my-tenant")
    assert "my-tenant" in agent_bot._token_endpoint()
    monkeypatch.delenv("MICROSOFT_APP_TENANT_ID")
    assert "botframework.com" in agent_bot._token_endpoint()
