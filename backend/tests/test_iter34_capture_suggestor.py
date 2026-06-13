"""iter34 — Capture suggestor (Phase 2.5) + Top-N oldest open tickets.

Two features in one suite because they share the same iteration/release.

Capture suggestor:
  * Pure heuristic detection of hardcoded ids on consumer cases that
    earlier producer cases visit
  * `apply_suggestion_to_plan` mutates plan correctly (idempotent)
  * AI suggestion validation rejects bad case ids / bad sources
  * Merge keeps both heuristic + AI suggestions, AI rationale wins on
    overlap

Oldest open tickets:
  * `/api/admin/oldest-open-tickets` returns oldest-first, capped, with
    `age_seconds` populated
  * Closed/resolved tickets are excluded
"""
import asyncio
import os
import sys
import uuid
from datetime import datetime, timezone, timedelta

import pytest
import httpx


def _auth_headers(admin_client):
    """Phase-4: borrow admin_client's bearer + CSRF for inline httpx calls."""
    h = {"Content-Type": "application/json"}
    tok = getattr(admin_client, "auth_token", None)
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        h["X-CSRF-Token"] = csrf
    return h

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(BACKEND, ".env"))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

from capture_suggestor import (  # noqa: E402
    flatten_cases_for_suggestor,
    find_hardcoded_ids_in_step,
    heuristic_suggestions,
    apply_suggestion_to_plan,
    _is_valid_ai_suggestion,
    _merge_suggestions,
    _hint_from_path,
)


MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]
BASE = "http://localhost:8001"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _checkout_confirmation_plan() -> dict:
    """A real-shaped plan: Checkout case visits an order URL, Confirmation
    asserts on a hardcoded /orders/12345 — perfect capture candidate."""
    return {
        "id": "plan_test34",
        "project_id": "proj_test34",
        "name": "Iter 34",
        "shared_vars": {},
        "modules": [{
            "id": "mod_buy", "name": "Buy",
            "groups": [{
                "id": "grp_buy", "name": "Purchase flow",
                "cases": [
                    {
                        "id": "case_checkout", "name": "Checkout",
                        "steps": [
                            {"action": "navigate", "url": "https://x.test/checkout?id=12345"},
                            {"action": "click", "selector": "button#pay"},
                        ],
                    },
                    {
                        "id": "case_confirmation", "name": "Confirmation page loads",
                        "steps": [
                            {"action": "navigate", "url": "https://x.test/orders/12345"},
                            {"action": "assert_text", "text": "Order 12345 confirmed"},
                        ],
                    },
                ],
            }],
        }],
    }


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_hint_from_path_pluralises_correctly():
    assert _hint_from_path("orders/12345") == "order_id"
    assert _hint_from_path("entries/99") == "entry_id"
    assert _hint_from_path("users/u_ABC123") == "user_id"
    assert _hint_from_path("singleitem") == "id"


def test_find_hardcoded_ids_path_tail_and_query():
    step = {"action": "navigate", "url": "https://x.test/orders/12345?ref=abc"}
    found = find_hardcoded_ids_in_step(step)
    matches = {f["matched"] for f in found}
    assert "12345" in matches  # path tail


def test_find_hardcoded_ids_skips_already_substituted():
    step = {"action": "navigate", "url": "https://x.test/orders/{{shared.order_id}}"}
    assert find_hardcoded_ids_in_step(step) == []


def test_flatten_cases_preserves_order():
    cases = flatten_cases_for_suggestor(_checkout_confirmation_plan())
    assert [c["case_id"] for c in cases] == ["case_checkout", "case_confirmation"]


# ---------------------------------------------------------------------------
# Heuristic
# ---------------------------------------------------------------------------

def test_heuristic_finds_checkout_to_confirmation_capture():
    out = heuristic_suggestions(_checkout_confirmation_plan())
    # At least one suggestion linking checkout → confirmation
    assert any(
        s["producer_case_id"] == "case_checkout"
        and s["consumer_case_id"] == "case_confirmation"
        for s in out
    )
    s = next(s for s in out
             if s["producer_case_id"] == "case_checkout"
             and s["consumer_case_id"] == "case_confirmation")
    assert s["var_name"] == "order_id"
    assert s["source"] in ("url_query", "dom_text")
    assert s["confidence"] in ("high", "medium", "low")
    assert "{{shared.order_id}}" in s["consumer_replacement"]["to"]
    assert s["via"] == "heuristic"


def test_heuristic_skips_when_already_wired():
    plan = _checkout_confirmation_plan()
    # Pretend the user already wired this manually
    plan["modules"][0]["groups"][0]["cases"][0]["produces"] = ["order_id"]
    plan["modules"][0]["groups"][0]["cases"][1]["consumes"] = ["order_id"]
    out = heuristic_suggestions(plan)
    assert all(s["var_name"] != "order_id" for s in out)


def test_heuristic_no_producer_returns_no_suggestion():
    """If there's no earlier case that visits the same URL shape, no
    capture is suggested — we don't conjure phantom producers."""
    plan = {
        "modules": [{
            "id": "m", "name": "m", "groups": [{
                "id": "g", "name": "g", "cases": [
                    {"id": "case_alone", "name": "Alone",
                     "steps": [{"action": "assert_text", "text": "Item 9999 found"}]},
                ],
            }],
        }],
    }
    assert heuristic_suggestions(plan) == []


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------

def test_apply_suggestion_mutates_plan_correctly():
    plan = _checkout_confirmation_plan()
    suggestions = heuristic_suggestions(plan)
    # Pick the checkout→confirmation order_id suggestion
    s = next(x for x in suggestions if x["var_name"] == "order_id")
    out = apply_suggestion_to_plan(plan, s)
    new_plan = out["plan"]
    diff = out["diff"]

    # shared_vars declared
    assert "order_id" in new_plan["shared_vars"]
    assert new_plan["shared_vars"]["order_id"]["source"] == "runtime"

    # producer wiring
    cases = {c["id"]: c
             for m in new_plan["modules"]
             for g in m["groups"]
             for c in g["cases"]}
    prod = cases["case_checkout"]
    cons = cases["case_confirmation"]
    assert "order_id" in prod["produces"]
    capture_steps = [s for s in prod["steps"] if s.get("action") == "capture"]
    assert len(capture_steps) == 1
    assert capture_steps[0]["name"] == "order_id"

    # consumer wiring
    assert "order_id" in cons["consumes"]
    assert "case_checkout" in cons["depends_on"]
    # First consumer step (navigate) had its url rewritten
    assert "{{shared.order_id}}" in cons["steps"][0]["url"]

    # diff log mentions everything
    assert any("declared shared.order_id" in a for a in diff["actions"])
    assert any("appended capture step" in a for a in diff["actions"])


def test_apply_suggestion_is_idempotent():
    plan = _checkout_confirmation_plan()
    suggestions = heuristic_suggestions(plan)
    s = next(x for x in suggestions if x["var_name"] == "order_id")
    once = apply_suggestion_to_plan(plan, s)["plan"]
    twice = apply_suggestion_to_plan(once, s)["plan"]
    # No second capture step should be appended
    cases = {c["id"]: c
             for m in twice["modules"]
             for g in m["groups"]
             for c in g["cases"]}
    capture_steps = [s for s in cases["case_checkout"]["steps"] if s.get("action") == "capture"]
    assert len(capture_steps) == 1


# ---------------------------------------------------------------------------
# AI input validation + merge
# ---------------------------------------------------------------------------

def test_is_valid_ai_suggestion_filters_bogus_ids():
    plan = _checkout_confirmation_plan()
    good = {
        "producer_case_id": "case_checkout",
        "consumer_case_id": "case_confirmation",
        "var_name": "order_id",
        "source": "url_query",
    }
    assert _is_valid_ai_suggestion(good, plan) is True

    bad_id = dict(good, producer_case_id="case_does_not_exist")
    assert _is_valid_ai_suggestion(bad_id, plan) is False

    same_case = dict(good, consumer_case_id="case_checkout")
    assert _is_valid_ai_suggestion(same_case, plan) is False

    bad_source = dict(good, source="telepathy")
    assert _is_valid_ai_suggestion(bad_source, plan) is False

    bad_var = dict(good, var_name="9bad-name")
    assert _is_valid_ai_suggestion(bad_var, plan) is False


def test_merge_suggestions_prefers_ai_rationale_on_overlap():
    h = [{
        "consumer_case_id": "c2", "producer_case_id": "c1",
        "var_name": "order_id", "source": "url_query",
        "rationale": "heuristic", "confidence": "high", "via": "heuristic",
        "params": {"param": "id"},
    }]
    a = [{
        "consumer_case_id": "c2", "producer_case_id": "c1",
        "var_name": "order_id", "source": "url_query",
        "rationale": "AI rationale", "confidence": "medium", "via": "ai",
        "params": {"param": "orderId"},
    }]
    merged = _merge_suggestions(h, a)
    assert len(merged) == 1
    assert merged[0]["rationale"] == "AI rationale"
    assert merged[0]["via"] == "ai+heuristic"
    assert merged[0]["params"] == {"param": "orderId"}


def test_merge_keeps_distinct_ai_only_suggestion():
    h = []
    a = [{
        "consumer_case_id": "c2", "producer_case_id": "c1",
        "var_name": "csrf", "source": "cookie",
        "rationale": "ai", "confidence": "low", "via": "ai",
    }]
    merged = _merge_suggestions(h, a)
    assert len(merged) == 1
    assert merged[0]["var_name"] == "csrf"


# ---------------------------------------------------------------------------
# /admin/oldest-open-tickets endpoint
# ---------------------------------------------------------------------------

def _login_admin(client: httpx.Client) -> str:
    r = client.post(
        "/api/auth/login",
        json={"email": os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz"),
              "password": os.environ.get("ADMIN_PASSWORD", "")},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["token"]


def test_oldest_open_tickets_returns_oldest_first_with_age():
    """Seed three tickets with different created_at + statuses, hit the
    endpoint, assert the oldest open ones come back first."""
    asyncio.run(_run_oldest_open_tickets())


async def _run_oldest_open_tickets():
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]

    now = datetime.now(timezone.utc)
    tag = "iter34_" + uuid.uuid4().hex[:8]
    docs = [
        {
            "id": f"tk_{tag}_old",
            "user_id": "u_test", "user_email": "old@x.test",
            "subject": f"{tag} OLD", "body": "...", "priority": "high",
            "status": "open",
            "created_at": (now - timedelta(days=10)).isoformat(),
            "updated_at": (now - timedelta(days=10)).isoformat(),
            "comments": [],
        },
        {
            "id": f"tk_{tag}_mid",
            "user_id": "u_test", "user_email": "mid@x.test",
            "subject": f"{tag} MID", "body": "...", "priority": "medium",
            "status": "in_progress",
            "created_at": (now - timedelta(days=3)).isoformat(),
            "updated_at": now.isoformat(),
            "comments": [],
        },
        {
            "id": f"tk_{tag}_new",
            "user_id": "u_test", "user_email": "new@x.test",
            "subject": f"{tag} NEW", "body": "...", "priority": "low",
            "status": "open",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "comments": [],
        },
        {
            "id": f"tk_{tag}_closed",
            "user_id": "u_test", "user_email": "old@x.test",
            "subject": f"{tag} closed but oldest", "body": "...",
            "priority": "low", "status": "closed",
            "created_at": (now - timedelta(days=99)).isoformat(),
            "updated_at": now.isoformat(),
            "comments": [],
        },
    ]
    for d in docs:
        await db.tickets.insert_one(dict(d))
    try:
        with httpx.Client(base_url=BASE, timeout=10) as c:
            token = _login_admin(c)
            r = c.get(
                "/api/admin/oldest-open-tickets",
                params={"limit": 5},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r.status_code == 200, r.text
            data = r.json()
            ours = [t for t in data["tickets"] if t["subject"].startswith(tag)]
            assert [t["id"] for t in ours] == [
                f"tk_{tag}_old",
                f"tk_{tag}_mid",
                f"tk_{tag}_new",
            ]
            ages = [t["age_seconds"] for t in ours]
            assert all(isinstance(a, int) for a in ages)
            assert ages == sorted(ages, reverse=True)
            ids = {t["id"] for t in data["tickets"]}
            assert f"tk_{tag}_closed" not in ids
    finally:
        await db.tickets.delete_many({"subject": {"$regex": f"^{tag}"}})
        client.close()


def test_oldest_open_tickets_requires_admin():
    """Non-admin users get 403."""
    with httpx.Client(base_url=BASE, timeout=10) as c:
        # Login as testuser (non-admin)
        r = c.post(
            "/api/auth/login",
            json={"email": os.environ.get("TEST_USER_EMAIL", "testuser+greenlight@makerbay.xyz"),
                  "password": os.environ.get("TEST_USER_PASSWORD", "Test1234!")},
        )
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        r2 = c.get(
            "/api/admin/oldest-open-tickets",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r2.status_code == 403, r2.text
