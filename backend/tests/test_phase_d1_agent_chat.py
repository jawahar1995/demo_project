"""Phase D1 — Teams chat agent unit tests.

Pure-Python lane (`unit` marker): HMAC verification, activity text
cleanup, deterministic intent routing, project-hint resolution, and
binding-code shape. No Mongo, no FastAPI, no network.
"""
import base64
import hashlib
import hmac

import pytest

from agent_chat import (
    clean_activity_text,
    parse_chat_identity,
    resolve_project_by_hint,
    route_intent_fast,
    verify_teams_hmac,
    _new_binding_code,
)

pytestmark = pytest.mark.unit


# --- HMAC -------------------------------------------------------------

def _sign(secret_b64: str, body: bytes) -> str:
    key = base64.b64decode(secret_b64)
    digest = base64.b64encode(hmac.new(key, body, hashlib.sha256).digest()).decode()
    return f"HMAC {digest}"


SECRET = base64.b64encode(b"super-secret-teams-token").decode()


def test_hmac_accepts_valid_signature():
    body = b'{"type":"message","text":"status"}'
    assert verify_teams_hmac([SECRET], body, _sign(SECRET, body)) is True


def test_hmac_rejects_wrong_secret():
    body = b'{"type":"message"}'
    other = base64.b64encode(b"different-token").decode()
    assert verify_teams_hmac([SECRET], body, _sign(other, body)) is False


def test_hmac_rejects_tampered_body():
    body = b'{"type":"message","text":"run"}'
    header = _sign(SECRET, body)
    assert verify_teams_hmac([SECRET], body + b"x", header) is False


def test_hmac_rejects_missing_or_malformed_header():
    body = b"{}"
    assert verify_teams_hmac([SECRET], body, None) is False
    assert verify_teams_hmac([SECRET], body, "Bearer abc") is False
    assert verify_teams_hmac([], body, _sign(SECRET, body)) is False


def test_hmac_accepts_any_of_multiple_secrets():
    body = b"{}"
    second = base64.b64encode(b"second-team-token").decode()
    assert verify_teams_hmac([SECRET, second], body, _sign(second, body)) is True


# --- activity parsing --------------------------------------------------

def test_clean_activity_text_strips_mention_and_html():
    raw = '<at>Greenlight</at> status for <b>Acme Billing</b> &amp; co'
    assert clean_activity_text(raw) == "status for Acme Billing & co"


def test_clean_activity_text_handles_empty():
    assert clean_activity_text(None) == ""
    assert clean_activity_text("  ") == ""


def test_parse_chat_identity_shape():
    activity = {
        "from": {"id": "29:abc", "name": "Jane Doe"},
        "conversation": {"id": "19:thread"},
        "channelData": {"tenant": {"id": "ten-1"}},
    }
    ident = parse_chat_identity(activity)
    assert ident == {
        "chat_user_id": "29:abc",
        "chat_user_name": "Jane Doe",
        "thread_id": "19:thread",
        "tenant_id": "ten-1",
    }


# --- deterministic intent routing ---------------------------------------

@pytest.mark.parametrize("text,intent", [
    ("help", "help"),
    ("hi", "help"),
    ("", "help"),
    ("projects", "projects"),
    ("list projects", "projects"),
    ("approve", "approve"),
    ("yes", "approve"),
    ("cancel", "cancel"),
    ("no", "cancel"),
    ("unlink", "unlink"),
])
def test_fast_router_session_intents(text, intent):
    assert route_intent_fast(text)["intent"] == intent


def test_fast_router_link_code():
    out = route_intent_fast("link gl-ABC234")
    assert out == {"intent": "link", "code": "GL-ABC234"}


def test_fast_router_use_project():
    out = route_intent_fast("use Acme Billing")
    assert out["intent"] == "use"
    assert out["project"] == "Acme Billing"


@pytest.mark.parametrize("text,intent,project", [
    ("status", "status", None),
    ("status for Acme Billing", "status", "Acme Billing"),
    ("report on Storefront", "report", "Storefront"),
    ("run Acme", "run", "Acme"),
    ("usage", "usage", None),
])
def test_fast_router_project_intents(text, intent, project):
    out = route_intent_fast(text)
    assert out["intent"] == intent
    assert out.get("project") == project


def test_fast_router_defers_ambiguous_to_llm():
    # NL phrasing the regex router shouldn't guess at.
    assert route_intent_fast("can you check whether yesterday's deploy broke checkout?") is None
    assert route_intent_fast("generate a test plan for the new signup flow") is None


# --- project hint resolution ----------------------------------------------

PROJECTS = [
    {"id": "p1", "name": "Acme Billing"},
    {"id": "p2", "name": "Acme Storefront"},
    {"id": "p3", "name": "Internal Tools"},
]


def test_resolve_exact_name():
    p, err = resolve_project_by_hint(PROJECTS, "acme billing")
    assert err is None and p["id"] == "p1"


def test_resolve_unique_partial():
    p, err = resolve_project_by_hint(PROJECTS, "internal")
    assert err is None and p["id"] == "p3"


def test_resolve_ambiguous_partial_asks_back():
    p, err = resolve_project_by_hint(PROJECTS, "acme")
    assert p is None and "several projects" in err


def test_resolve_unknown_hint_errors():
    p, err = resolve_project_by_hint(PROJECTS, "zzz")
    assert p is None and "couldn't find" in err


def test_resolve_falls_back_to_default():
    p, err = resolve_project_by_hint(PROJECTS, None, default_project_id="p2")
    assert err is None and p["id"] == "p2"


def test_resolve_single_project_auto_selects():
    p, err = resolve_project_by_hint([PROJECTS[0]], None)
    assert err is None and p["id"] == "p1"


def test_resolve_no_projects():
    p, err = resolve_project_by_hint([], None)
    assert p is None and "any projects" in err


def test_resolve_multiple_no_hint_asks_back():
    p, err = resolve_project_by_hint(PROJECTS, None)
    assert p is None and "Which project" in err


# --- binding codes -----------------------------------------------------------

def test_binding_code_shape_and_alphabet():
    for _ in range(50):
        code = _new_binding_code()
        assert code.startswith("GL-") and len(code) == 9
        # No ambiguous characters.
        assert not set(code[3:]) & set("01OI")
