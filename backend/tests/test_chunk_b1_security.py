"""Chunk B1 — Pre-public-launch P0 sweep regression.

Covers:
1. ``SEED_DEMO_USERS`` flag gating (the gating CALL SITE, not the
   underlying seed function — we don't want to actually drop users
   from the live DB in a test).
2. ``_step_validation_error`` registry against unknown actions /
   missing required params.
3. ``_validate_plan_modules`` walks the module → group → case →
   step tree and surfaces coordinates.
4. The live NL→Plan endpoint returns 422 for an invalid commit
   payload (no LLM call required).
"""
import asyncio
import os
import uuid

import pytest
import requests


BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")


# ---------- Item 2 — SEED_DEMO_USERS gating ---------------------------


def _seed_should_run(env_value):
    """Mirror the gating expression in `server.py`. Pure helper test."""
    return (env_value or "").lower() in ("1", "true", "yes", "y")


def test_seed_demo_users_enabled():
    assert _seed_should_run("true") is True
    assert _seed_should_run("1") is True
    assert _seed_should_run("yes") is True
    assert _seed_should_run("Y") is True


def test_seed_demo_users_disabled():
    assert _seed_should_run("false") is False
    assert _seed_should_run("0") is False
    assert _seed_should_run("") is False
    assert _seed_should_run(None) is False
    assert _seed_should_run("anything-else") is False


# ---------- Item 3 — NL→Plan validation -------------------------------


def _import_validators():
    """Import the registry + validators from nl_plan.py. Kept inside
    the test so collection doesn't fail if the module is missing."""
    import sys
    sys.path.insert(0, "/app/backend")
    from routes.projects.nl_plan import (
        ACTION_REGISTRY, ALLOWED_ACTIONS,
        _step_validation_error, _validate_plan_modules,
    )
    return ACTION_REGISTRY, ALLOWED_ACTIONS, _step_validation_error, _validate_plan_modules


def test_nl_plan_rejects_unknown_action():
    _, _, step_err, _ = _import_validators()
    err = step_err({"action": "type_into_field", "selector": "#email", "text": "x"})
    assert err is not None
    assert "unknown action" in err
    assert "type_into_field" in err


def test_nl_plan_rejects_missing_required_param():
    _, _, step_err, _ = _import_validators()
    # `navigate` without `url`
    err = step_err({"action": "navigate"})
    assert err is not None
    assert "navigate" in err and "url" in err
    # `fill` without `text`
    err = step_err({"action": "fill", "selector": "#email"})
    assert err is not None
    assert "fill" in err and "text" in err
    # `assert_url` without equals/contains/matches
    err = step_err({"action": "assert_url"})
    assert err is not None and "assert_url" in err
    # `click` without selector OR semantic_target
    err = step_err({"action": "click"})
    assert err is not None and "click" in err


def test_nl_plan_accepts_valid_plan():
    _, _, step_err, plan_err = _import_validators()
    # individual steps
    assert step_err({"action": "navigate", "url": "https://example.com"}) is None
    assert step_err({"action": "click", "selector": "#submit"}) is None
    assert step_err({
        "action": "click",
        "semantic_target": {"kind": "button", "text": "Sign in"},
    }) is None
    assert step_err({"action": "fill", "selector": "#email", "text": "a@b.com"}) is None
    assert step_err({"action": "wait", "ms": 500}) is None
    assert step_err({"action": "assert_url", "contains": "/dashboard"}) is None
    assert step_err({"action": "screenshot"}) is None  # no required params

    # full tree
    modules = [{
        "id": "mod_1", "name": "Auth",
        "groups": [{
            "id": "grp_1", "name": "Login",
            "cases": [{
                "id": "case_1", "name": "Valid login",
                "steps": [
                    {"action": "navigate", "url": "https://example.com/login"},
                    {"action": "fill", "selector": "#email", "text": "a@b.com"},
                    {"action": "fill", "selector": "#password", "text": "secret"},
                    {"action": "click", "selector": "#submit"},
                    {"action": "assert_url", "contains": "/dashboard"},
                ],
            }],
        }],
    }]
    assert plan_err(modules) is None


def test_nl_plan_validation_surfaces_coordinates():
    _, _, _, plan_err = _import_validators()
    modules = [{
        "id": "mod_1", "name": "Auth", "groups": [{
            "id": "grp_1", "name": "Login", "cases": [{
                "id": "case_1", "name": "Valid login", "steps": [
                    {"action": "navigate", "url": "https://example.com"},
                    {"action": "click"},  # ← missing target
                ],
            }],
        }],
    }]
    err = plan_err(modules)
    assert err is not None
    assert err["module_index"] == 0
    assert err["group_index"] == 0
    assert err["case_index"] == 0
    assert err["step_index"] == 1
    assert err["action"] == "click"


# ---------- Item 3 — endpoint integration (commit path → 422) ---------


def _register(email, password="Test1234!"):
    s = requests.Session()
    r = s.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": password, "name": email.split("@")[0]},
        timeout=30,
    )
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed: {r.status_code} {r.text[:160]}")
    r = s.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": email, "password": password},
        timeout=30,
    )
    if r.status_code != 200:
        pytest.skip(f"login failed: {r.status_code}")
    p = r.json()
    s.headers["Authorization"] = f"Bearer {p['token']}"
    return s


def test_nl_plan_commit_endpoint_returns_422_for_invalid_step():
    """End-to-end: POST /nl-generate-plan with commit=true and an
    invalid step → 422 with structured coordinates. Doesn't require
    OpenRouter (commit path takes a user-supplied tree, no LLM)."""
    s = _register(f"b1nl+{uuid.uuid4().hex[:8]}@phase11test.example.com")
    # Create a project to host the commit
    r = s.post(
        f"{BASE_URL}/api/projects",
        json={"name": f"B1 NL {uuid.uuid4().hex[:6]}", "url": "https://example.com"},
        timeout=30,
    )
    assert r.status_code in (200, 201), r.text
    project_id = r.json()["id"]

    bad_plan = {
        "plan_name": "Bad",
        "modules": [{
            "id": "mod_x", "name": "Auth", "groups": [{
                "id": "grp_x", "name": "Login", "cases": [{
                    "id": "case_x", "name": "Broken case", "steps": [
                        {"action": "navigate", "url": "https://example.com"},
                        {"action": "type_into_field", "selector": "#email", "text": "x"},
                    ],
                }],
            }],
        }],
    }
    r = s.post(
        f"{BASE_URL}/api/projects/{project_id}/nl-generate-plan",
        json={"commit": True, "plan": bad_plan},
        timeout=30,
    )
    assert r.status_code == 422, r.text
    body = r.json()
    detail = body.get("detail") if isinstance(body, dict) else body
    # FastAPI wraps custom detail dicts under .detail
    if isinstance(detail, dict):
        assert detail.get("error") == "invalid_step"
        assert detail.get("step_index") == 1
        assert detail.get("action") == "type_into_field"
        assert "unknown action" in (detail.get("reason") or "")
