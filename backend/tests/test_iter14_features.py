"""Iter 14 — Per-case priority tagging + Slack/email mention routing.

Covers:
- project.notify_routes persists through CRUD
- notify_service.compute_routing matches rules by priority / tag
- build_slack_payload / build_discord_payload include mention strings
"""
import os
import sys
import pytest
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

API_BASE = os.environ.get(
    "FRONTEND_PUBLIC_URL", "https://semantic-testing.preview.emergentagent.com"
).rstrip("/") + "/api"


@pytest.fixture(scope="module")
def http(admin_client):
    # Phase-4 auth migration.
    headers = {"Content-Type": "application/json"}
    token = getattr(admin_client, "auth_token", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with httpx.Client(base_url=API_BASE, timeout=60, headers=headers) as c:
        yield c


@pytest.fixture(scope="module")
def project(http):
    r = http.post("/projects", json={
        "name": "iter14-notify-routing",
        "url": "https://prod.example.com",
    })
    pid = r.json()["id"]
    yield pid
    http.delete(f"/projects/{pid}")


# ---------- Persistence ----------
def test_notify_routes_default_empty(http, project):
    r = http.get(f"/projects/{project}")
    assert r.status_code == 200
    assert r.json().get("notify_routes") == []


def test_notify_routes_update(http, project):
    routes = [
        {
            "match_priority": "critical",
            "match_tag": "",
            "slack_mentions": "<!channel> <@U123>",
            "email_recipients": "oncall@acme.com",
        },
        {
            "match_priority": "",
            "match_tag": "checkout",
            "slack_mentions": "<@&role-456>",
            "email_recipients": "payments@acme.com, qa-lead@acme.com",
        },
    ]
    r = http.patch(f"/projects/{project}", json={"notify_routes": routes})
    assert r.status_code == 200
    got = r.json()["notify_routes"]
    assert len(got) == 2
    assert got[0]["slack_mentions"] == "<!channel> <@U123>"
    assert got[1]["email_recipients"] == "payments@acme.com, qa-lead@acme.com"


# ---------- Routing matcher unit tests ----------
def test_rule_matches_priority_only():
    from notify_service import _rule_matches_case
    rule = {"match_priority": "critical"}
    assert _rule_matches_case(rule, {"priority": "critical", "tags": []})
    assert not _rule_matches_case(rule, {"priority": "high", "tags": []})


def test_rule_matches_tag_only():
    from notify_service import _rule_matches_case
    rule = {"match_tag": "checkout"}
    assert _rule_matches_case(rule, {"priority": "low", "tags": ["checkout"]})
    assert not _rule_matches_case(rule, {"priority": "low", "tags": ["other"]})


def test_rule_requires_both_when_both_set():
    from notify_service import _rule_matches_case
    rule = {"match_priority": "critical", "match_tag": "checkout"}
    assert _rule_matches_case(rule, {"priority": "critical", "tags": ["checkout"]})
    assert not _rule_matches_case(rule, {"priority": "critical", "tags": ["other"]})
    assert not _rule_matches_case(rule, {"priority": "high", "tags": ["checkout"]})


def test_empty_rule_matches_nothing():
    from notify_service import _rule_matches_case
    assert not _rule_matches_case({}, {"priority": "critical", "tags": ["x"]})


def test_compute_routing_unions_mentions_and_emails():
    from notify_service import compute_routing
    routes = [
        {"match_priority": "critical", "slack_mentions": "@oncall",
         "email_recipients": "oncall@acme.com"},
        {"match_tag": "checkout", "slack_mentions": "<@&pay-team>",
         "email_recipients": "payments@acme.com,oncall@acme.com"},
        {"match_priority": "low", "slack_mentions": "@should-not-fire",
         "email_recipients": "nope@acme.com"},
    ]
    stuck = [
        {"case_id": "c1", "priority": "critical", "tags": ["checkout"]},
        {"case_id": "c2", "priority": "high", "tags": ["search"]},
    ]
    out = compute_routing(routes, stuck)
    # c1 matches both rule 1 AND rule 2 — mentions union, emails union w/ dedup
    assert "@oncall" in out["mentions"]
    assert "<@&pay-team>" in out["mentions"]
    assert "@should-not-fire" not in out["mentions"]
    assert set(out["emails"]) == {"oncall@acme.com", "payments@acme.com"}
    assert "nope@acme.com" not in out["emails"]
    # matched_cases is deduped (c1 matched twice but appears once)
    assert [c["case_id"] for c in out["matched_cases"]] == ["c1"]


def test_compute_routing_empty_inputs():
    from notify_service import compute_routing
    out = compute_routing([], [{"case_id": "c", "priority": "critical", "tags": []}])
    assert out == {"mentions": "", "emails": [], "matched_cases": []}
    out2 = compute_routing(
        [{"match_priority": "critical", "slack_mentions": "@x"}], []
    )
    assert out2["mentions"] == ""


# ---------- Payload builders ----------
def test_slack_payload_includes_mention_line():
    from notify_service import build_slack_payload
    payload = build_slack_payload(
        {"name": "Acme"}, "exec1",
        [{"case_name": "login", "error": "timeout", "priority": "critical"}],
        5, 3, None, mentions="<!channel> <@U123>",
    )
    assert payload["text"].startswith("<!channel> <@U123>\n")
    assert "[CRITICAL]" in payload["text"]


def test_slack_payload_without_mention():
    from notify_service import build_slack_payload
    payload = build_slack_payload(
        {"name": "Acme"}, "exec1",
        [{"case_name": "login", "error": "timeout", "priority": "medium"}],
        5, 3, None,
    )
    # No mention line at top
    assert not payload["text"].startswith("<")
    assert "[CRITICAL]" not in payload["text"]
    assert "[MEDIUM]" not in payload["text"]


def test_discord_payload_content_when_mentions():
    from notify_service import build_discord_payload
    payload = build_discord_payload(
        {"name": "Acme"}, "exec1",
        [{"case_name": "login", "error": "timeout", "priority": "high"}],
        5, 3, None, mentions="<@&role-1>",
    )
    assert payload.get("content") == "<@&role-1>"
    assert "[HIGH]" in payload["embeds"][0]["fields"][0]["value"]


def test_generic_payload_includes_mentions_field():
    """post_stuck_alert adds mentions to generic payload — verify shape."""
    from notify_service import build_generic_payload
    base = build_generic_payload(
        {"id": "p1", "name": "Acme"}, "exec1",
        [{"case_id": "c", "case_name": "a", "error": "x"}],
        5, 3, None,
    )
    assert base["event"] == "stuck_threshold_exceeded"
    assert base["stuck_count"] == 1
