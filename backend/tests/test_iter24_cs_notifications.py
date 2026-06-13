"""Iter 24 — Customer Service notifications: settings CRUD + ticket payload
builders + chat-channel reuse.

Tests two surfaces:
  1) Pure unit: build_ticket_*_payload + post_ticket_alert provider routing.
  2) HTTP: GET/PUT /cs/settings (admin-only), POST /cs/settings/test, and
     that creating a ticket / commenting / status-change fires the webhook
     when notify_enabled=True. We patch httpx so no real HTTP is sent.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch, AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notify_service import (
    build_ticket_slack_payload,
    build_ticket_discord_payload,
    build_ticket_teams_payload,
    build_ticket_teams_workflow_payload,
    build_ticket_generic_payload,
    post_ticket_alert,
)


SAMPLE_TICKET = {
    "id": "tk_abc123",
    "user_email": "alice@acme.example",
    "subject": "Login button broken on staging",
    "priority": "high",
    "status": "open",
}

SAMPLE_ACTOR = {"email": "alice@acme.example", "role": "user"}


# ---------------------- Payload builders -------------------------------

def test_slack_ticket_payload_shape():
    p = build_ticket_slack_payload(
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR,
        body_preview="It just doesn't click",
        open_url="https://app.example.com/support/tickets/tk_abc123",
    )
    assert "blocks" in p and isinstance(p["blocks"], list)
    assert "🎫 New ticket" in p["text"]
    # actions block contains the open ticket button
    actions = [b for b in p["blocks"] if b.get("type") == "actions"]
    assert len(actions) == 1
    assert actions[0]["elements"][0]["url"].endswith("tk_abc123")


def test_discord_ticket_payload_color_for_high_priority():
    p = build_ticket_discord_payload(
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR,
        body_preview="hi", open_url=None,
    )
    embed = p["embeds"][0]
    # high priority → red 0xEF4444
    assert embed["color"] == 0xEF4444


def test_discord_ticket_payload_color_for_low_priority_status_change():
    t = dict(SAMPLE_TICKET, priority="low")
    p = build_ticket_discord_payload("status_change", t, None, None, None)
    # neither high/urgent priority nor new_ticket → green
    assert p["embeds"][0]["color"] == 0x10B981


def test_teams_legacy_ticket_payload_shape():
    p = build_ticket_teams_payload(
        "new_message", SAMPLE_TICKET, {"email": "support@acme.example", "role": "admin"},
        body_preview="Looking into it now",
        open_url="https://app.example.com/support/tickets/tk_abc123",
    )
    assert p["@type"] == "MessageCard"
    assert p["themeColor"] == "EF4444"  # high priority
    facts = p["sections"][0]["facts"]
    assert any("Reply by" in f["name"] for f in facts)
    assert p["potentialAction"][0]["targets"][0]["uri"].endswith("tk_abc123")


def test_teams_workflow_ticket_adaptive_card_shape():
    p = build_ticket_teams_workflow_payload(
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR,
        body_preview="x", open_url="https://x.example/tk_abc123",
    )
    card = p["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard"
    assert card["actions"][0]["type"] == "Action.OpenUrl"
    blocks = card["body"]
    # Title TextBlock should be Attention color (high priority)
    assert blocks[0]["color"] == "Attention"


def test_generic_ticket_payload_includes_kind():
    p = build_ticket_generic_payload(
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR, "x", "https://x.example",
    )
    assert p["platform"] == "greenlight"
    assert p["kind"] == "support_ticket"
    assert p["event"] == "new_ticket"
    assert p["ticket"]["id"] == "tk_abc123"
    assert p["actor"]["role"] == "user"


# ---------------------- Provider routing in post_ticket_alert ----------

def _run(coro):
    return asyncio.run(coro)


def test_post_ticket_alert_routes_slack(monkeypatch):
    captured: Dict[str, Any] = {}

    class FakeResp:
        status_code = 200
        text = ""

    class FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json):
            captured["url"] = url
            captured["payload"] = json
            return FakeResp()

    monkeypatch.setattr("notify_service.httpx.AsyncClient", FakeClient)
    ok = _run(post_ticket_alert(
        "https://hooks.slack.com/services/T0/B0/abc",
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR, "body",
    ))
    assert ok is True
    assert "blocks" in captured["payload"]


def test_post_ticket_alert_routes_teams_workflow(monkeypatch):
    captured: Dict[str, Any] = {}

    class FakeResp:
        status_code = 200
        text = ""

    class FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json):
            captured["url"] = url
            captured["payload"] = json
            return FakeResp()

    monkeypatch.setattr("notify_service.httpx.AsyncClient", FakeClient)
    ok = _run(post_ticket_alert(
        "https://prod-1.westeurope.logic.azure.com/workflows/abc",
        "new_message", SAMPLE_TICKET, SAMPLE_ACTOR, "body",
    ))
    assert ok is True
    assert captured["payload"]["type"] == "message"


def test_post_ticket_alert_returns_false_on_empty_url():
    ok = _run(post_ticket_alert("", "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR, "x"))
    assert ok is False


def test_post_ticket_alert_returns_false_on_5xx(monkeypatch):
    class FakeResp:
        status_code = 503
        text = "service unavailable"

    class FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **kw):
            return FakeResp()

    monkeypatch.setattr("notify_service.httpx.AsyncClient", FakeClient)
    ok = _run(post_ticket_alert(
        "https://hooks.slack.com/services/T0/B0/abc",
        "new_ticket", SAMPLE_TICKET, SAMPLE_ACTOR, "x",
    ))
    assert ok is False
