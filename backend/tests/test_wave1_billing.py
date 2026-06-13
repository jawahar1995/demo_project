"""Wave 1 — Stripe billing config (unit lane).

Loop hygiene (v1.1.0 flake fix): starlette's TestClient opens a NEW
anyio portal (= new event loop) per request when used without a
context manager. Motor binds to the loop of its first operation, so
the second DB-touching test in this file used to die with
"RuntimeError: Event loop is closed". The module-scoped lifespan
client below keeps ONE portal open for the whole file, so every
request — and therefore every motor call — runs on the same loop.
EMBEDDED_WORKER / BROWSER_POOL are disabled before startup so the
lifespan doesn't spawn worker loops or launch Chromium during tests.
"""
import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    saved = {
        k: os.environ.get(k)
        for k in ("EMBEDDED_WORKER", "BROWSER_POOL_ENABLED", "SEED_DEMO_USERS")
    }
    os.environ["EMBEDDED_WORKER"] = "false"
    os.environ["BROWSER_POOL_ENABLED"] = "false"
    os.environ.setdefault("SEED_DEMO_USERS", "false")
    try:
        from server import app

        with TestClient(app) as c:
            yield c
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@pytest.mark.unit
def test_billing_config_public_when_stripe_unconfigured(monkeypatch, client):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    monkeypatch.setenv("STRIPE_PRICE_ID", "")

    r = client.get("/api/billing/config")
    assert r.status_code == 200
    body = r.json()
    assert body.get("enabled") is False
    assert "price_label" in body


@pytest.mark.unit
def test_billing_subscription_requires_auth(client):
    r = client.get("/api/billing/subscription")
    assert r.status_code == 401


@pytest.mark.unit
def test_billing_subscription_free_default(monkeypatch, client):
    from auth import create_access_token, SESSION_COOKIE_NAME

    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    monkeypatch.setenv("STRIPE_PRICE_ID", "")

    token = create_access_token("u_free", "free@example.com", "user")
    r = client.get(
        "/api/billing/subscription",
        cookies={SESSION_COOKIE_NAME: token},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("plan") == "free"
    assert body.get("commercial_license") is False


@pytest.mark.unit
def test_checkout_session_requires_auth(client):
    r = client.post("/api/billing/checkout-session", json={})
    assert r.status_code == 401


@pytest.mark.unit
def test_checkout_session_uses_request_state_user_email(monkeypatch, client):
    """Regression: middleware sets user_id/user_email, not request.state.user."""
    import sys
    from unittest.mock import MagicMock

    from auth import create_access_token, csrf_token_for, SESSION_COOKIE_NAME

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_fake")
    monkeypatch.setenv("STRIPE_PRICE_ID", "price_fake")

    created = {}

    def _fake_create(**kwargs):
        created.update(kwargs)
        sess = MagicMock()
        sess.url = "https://checkout.stripe.test/sess"
        sess.id = "cs_test"
        return sess

    fake_stripe = MagicMock()
    fake_stripe.checkout.Session.create = _fake_create
    monkeypatch.setitem(sys.modules, "stripe", fake_stripe)

    token = create_access_token("u_test", "buyer@example.com", "user")
    r = client.post(
        "/api/billing/checkout-session",
        json={"seats": 2, "projects": 3},
        cookies={SESSION_COOKIE_NAME: token},
        headers={"X-CSRF-Token": csrf_token_for(token)},
    )
    assert r.status_code == 200, r.text
    assert created.get("customer_email") == "buyer@example.com"
    assert created.get("client_reference_id") == "u_test"
    assert created["line_items"][0]["quantity"] == 6
    assert created["metadata"]["billing_seats"] == "2"
    assert created["metadata"]["billing_projects"] == "3"


@pytest.mark.unit
def test_normalize_seats_projects():
    from routes.billing import _normalize_seats_projects

    assert _normalize_seats_projects(2, 3) == (2, 3, 6)
    assert _normalize_seats_projects(1, 1) == (1, 1, 1)


@pytest.mark.unit
def test_billing_dims_from_meta():
    from routes.billing import _billing_dims_from_meta

    assert _billing_dims_from_meta({"billing_seats": "3", "billing_projects": "2"}, 99) == (3, 2, 6)
    assert _billing_dims_from_meta({}, 4) == (1, 4, 4)


@pytest.mark.unit
def test_is_pro_prefs_states():
    from routes.billing import _is_pro_prefs

    assert _is_pro_prefs({"plan": "pro", "stripe_status": "active"})
    assert _is_pro_prefs({"plan": "pro", "stripe_status": "canceling"})
    assert not _is_pro_prefs({"plan": "pro", "stripe_status": "canceled"})
    assert not _is_pro_prefs({"plan": "free", "stripe_status": "active"})


@pytest.mark.unit
def test_user_id_from_checkout_metadata():
    from routes.billing import _user_id_from_object

    assert _user_id_from_object({"client_reference_id": "u_abc"}) == "u_abc"
    assert _user_id_from_object({"metadata": {"user_id": "u_meta"}}) == "u_meta"
    assert _user_id_from_object({}) is None


@pytest.mark.unit
def test_absolute_checkout_url_joins_relative_paths():
    from routes.billing import _absolute_checkout_url

    base = "http://localhost:3000"
    assert (
        _absolute_checkout_url("/pricing?success=1", base=base, default_path="/x")
        == "http://localhost:3000/pricing?success=1"
    )
    assert (
        _absolute_checkout_url(
            "http://localhost:3000/pricing?canceled=1",
            base=base,
            default_path="/x",
        )
        == "http://localhost:3000/pricing?canceled=1"
    )
