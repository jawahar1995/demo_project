"""Iter 23 — Microsoft Teams notification payloads + realistic marketing copy.

Tests the new Teams provider detection, MessageCard payload (legacy connector)
and Adaptive Card payload (Power Automate Workflow) without making real network
calls. Pure unit tests — no DB / no HTTP.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Allow `import notify_service` when pytest is run from /app
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notify_service import (
    detect_provider,
    build_teams_payload,
    build_teams_workflow_payload,
)


PROJECT = {"id": "p_demo", "name": "Checkout flow"}
STUCK = [
    {
        "case_id": "c1",
        "case_name": "Login button click times out",
        "module_name": "Auth",
        "error": "Locator.click: Timeout 15000ms exceeded",
        "priority": "critical",
        "tags": ["smoke"],
    },
    {
        "case_id": "c2",
        "case_name": "Order confirmation missing",
        "module_name": "Checkout",
        "error": "Text 'Order confirmed' not found on page",
        "priority": "high",
        "tags": [],
    },
]


# -- Provider detection ---------------------------------------------------

def test_detect_teams_legacy_connector():
    url = "https://acme.webhook.office.com/webhookb2/abc-def@tenant/IncomingWebhook/xyz"
    assert detect_provider(url) == "teams"


def test_detect_teams_outlook_office_legacy():
    assert detect_provider("https://outlook.office.com/webhook/abcdef") == "teams"
    assert detect_provider("https://outlook.office365.com/webhook/abcdef") == "teams"


def test_detect_teams_workflow_logic_azure():
    url = (
        "https://prod-12.westeurope.logic.azure.com:443/workflows/abcd/triggers/"
        "manual/paths/invoke?api-version=2016-06-01"
    )
    assert detect_provider(url) == "teams_workflow"


def test_detect_existing_providers_still_work():
    assert detect_provider("https://hooks.slack.com/services/T0/B0/x") == "slack"
    assert detect_provider("https://discord.com/api/webhooks/123/abc") == "discord"
    assert detect_provider("https://example.com/hook") == "generic"
    assert detect_provider("") == "generic"


# -- Legacy MessageCard payload ------------------------------------------

def test_teams_messagecard_shape():
    p = build_teams_payload(PROJECT, "exec_1", STUCK, total_failures=4, threshold=2,
                            open_url="https://app.example.com/run/exec_1")
    assert p["@type"] == "MessageCard"
    assert p["@context"].endswith("schema.org/extensions")
    assert "Greenlight" in p["title"]
    assert "Checkout flow" in p["title"]
    assert "2" in p["text"] and "4" in p["text"]
    # Each stuck case becomes a fact line
    facts = p["sections"][0]["facts"]
    assert len(facts) == 2
    assert "[CRITICAL]" in facts[0]["name"]
    assert "[HIGH]" in facts[1]["name"]
    # OpenUri action
    assert p["potentialAction"][0]["@type"] == "OpenUri"
    assert p["potentialAction"][0]["targets"][0]["uri"].endswith("/exec_1")


def test_teams_messagecard_handles_overflow():
    many = [{"case_id": f"c{i}", "case_name": f"case {i}", "error": "x"} for i in range(12)]
    p = build_teams_payload(PROJECT, "exec_1", many, total_failures=12, threshold=5, open_url=None)
    facts = p["sections"][0]["facts"]
    # 5 sample + 1 "More" overflow row
    assert len(facts) == 6
    assert facts[-1]["name"] == "More"
    assert "7 more" in facts[-1]["value"]
    # No action when no open_url
    assert "potentialAction" not in p


def test_teams_messagecard_includes_mentions():
    p = build_teams_payload(PROJECT, "exec_1", STUCK, total_failures=2, threshold=2,
                            open_url=None, mentions="<at>oncall</at>")
    assert "<at>oncall</at>" in p["text"]


# -- Adaptive Card / Workflow payload ------------------------------------

def test_teams_workflow_adaptive_card_shape():
    p = build_teams_workflow_payload(PROJECT, "exec_1", STUCK, total_failures=2,
                                     threshold=2, open_url="https://app.example.com/run/exec_1")
    assert p["type"] == "message"
    att = p["attachments"][0]
    assert att["contentType"] == "application/vnd.microsoft.card.adaptive"
    card = att["content"]
    assert card["type"] == "AdaptiveCard"
    assert card["version"] == "1.4"
    # Title TextBlock + summary TextBlock + FactSet
    text_blocks = [b for b in card["body"] if b["type"] == "TextBlock"]
    fact_sets = [b for b in card["body"] if b["type"] == "FactSet"]
    assert any("Greenlight" in tb["text"] for tb in text_blocks)
    assert len(fact_sets) == 1
    assert len(fact_sets[0]["facts"]) == 2
    # Action.OpenUrl
    assert card["actions"][0]["type"] == "Action.OpenUrl"
    assert card["actions"][0]["url"].endswith("/exec_1")


def test_teams_workflow_no_open_url_skips_action():
    p = build_teams_workflow_payload(PROJECT, "exec_1", STUCK, total_failures=2,
                                     threshold=2, open_url=None)
    card = p["attachments"][0]["content"]
    assert "actions" not in card


def test_teams_workflow_includes_mentions_first():
    p = build_teams_workflow_payload(PROJECT, "exec_1", STUCK, total_failures=2,
                                     threshold=2, open_url=None,
                                     mentions="<at>oncall</at>")
    card = p["attachments"][0]["content"]
    # Mentions should be the first body block so Teams renders the @-tag at top
    assert card["body"][0]["text"] == "<at>oncall</at>"
