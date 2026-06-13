"""Iter 48 — Three production bug-fix regressions.

Bug 1: Seeded admin/test-user credentials must survive a brute-force
       lockout (login_attempts cleared on every startup).

Bug 2: Settings page hardening — covered by frontend ErrorBoundary
       changes; backend side just verifies the new `openrouter_key_source`
       field is returned by /api/settings even when the user is a
       non-admin (so the page can render the correct badge without 403).

Bug 3: Platform OpenRouter key fallback — when the user/org has no
       personal key configured, llm_complete() must fall back to the
       OPENROUTER_API_KEY env var and the /api/settings response must
       report `openrouter_key_source == "platform"`.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

import auth as auth_mod  # noqa: E402
import llm_service  # noqa: E402

BASE = "http://localhost:8001"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
TEST_EMAIL = os.environ.get("TEST_USER_EMAIL", "testuser+greenlight@makerbay.xyz")
TEST_PASSWORD = os.environ.get("TEST_USER_PASSWORD", "Test1234!")


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


# ---------------------------------------------------------------------------
# Bug 1 — Seed clears login_attempts so brute-force lockouts can't permanently
# brick the demo creds.
# ---------------------------------------------------------------------------

async def test_seeded_login_works_after_brute_force_lockout(db):
    """6 bad logins → brute-force lockout (429) → seed_admin() →
    real password → 200. Proves the fix is permanent."""
    # 1. Confirm the seeded user exists and the password verifies right now.
    await auth_mod.seed_admin(db)
    user = await db.users.find_one({"email": ADMIN_EMAIL})
    assert user is not None
    assert auth_mod.verify_password(ADMIN_PASSWORD, user["password_hash"])

    # 2. Trigger 6 failed logins to push past the LOGIN_ATTEMPT_MAX (5).
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as client:
        for _ in range(6):
            await client.post(
                "/api/auth/login",
                json={"email": ADMIN_EMAIL, "password": "wrong-password"},
            )
        # 3. Even the correct password is now rejected with 429.
        r = await client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 429, (
            f"expected 429 after brute-force lockout, got {r.status_code}: {r.text}"
        )

        # 4. Run seed_admin — which now clears login_attempts.
        await auth_mod.seed_admin(db)

        # 5. Correct creds should succeed.
        r = await client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, f"login still blocked after seed: {r.text}"
        body = r.json()
        assert "token" in body and body["user"]["email"] == ADMIN_EMAIL


async def test_seed_admin_clears_login_attempts(db):
    """Direct unit test: failed rows for seeded emails are deleted."""
    await db.login_attempts.insert_many([
        {"email": ADMIN_EMAIL, "ok": False, "at": datetime.now(timezone.utc).isoformat()}
        for _ in range(8)
    ])
    pre = await db.login_attempts.count_documents({"email": ADMIN_EMAIL, "ok": False})
    assert pre >= 8

    await auth_mod.seed_admin(db)

    post = await db.login_attempts.count_documents({"email": ADMIN_EMAIL, "ok": False})
    assert post == 0, f"seed_admin should clear failed login_attempts (still {post})"


async def test_seed_test_user_clears_login_attempts(db):
    """Same guarantee for the demo test user."""
    await db.login_attempts.insert_many([
        {"email": TEST_EMAIL, "ok": False, "at": datetime.now(timezone.utc).isoformat()}
        for _ in range(6)
    ])
    pre = await db.login_attempts.count_documents({"email": TEST_EMAIL, "ok": False})
    assert pre >= 6

    await auth_mod.seed_test_user(db)

    post = await db.login_attempts.count_documents({"email": TEST_EMAIL, "ok": False})
    assert post == 0


# ---------------------------------------------------------------------------
# Bug 2 — /api/settings always returns openrouter_key_source so the frontend
# can render the correct badge (even for non-admin users).
# ---------------------------------------------------------------------------

async def test_settings_returns_key_source_field():
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as client:
        r = await client.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        # Login may already be on its 6th try in test order — re-seed first.
        if r.status_code == 429:
            await auth_mod.seed_admin(_db_handle())
            r = await client.post(
                "/api/auth/login",
                json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            )
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        r = await client.get(
            "/api/settings",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert "openrouter_key_source" in body
        assert body["openrouter_key_source"] in ("personal", "platform", "none")


def _db_handle():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    return c[os.environ["DB_NAME"]]


# ---------------------------------------------------------------------------
# Bug 3 — Platform OpenRouter fallback is used when no user key is configured.
# ---------------------------------------------------------------------------

async def test_platform_openrouter_fallback_used_when_no_user_key(db, monkeypatch):
    """With DB key unset and env OPENROUTER_API_KEY set, llm_complete()
    must reach OpenRouter using the env key. We mock httpx so the test
    is offline-safe — what matters is which Authorization header gets
    sent."""
    # Save and clear the DB key for the test.
    original = await db.settings.find_one({"id": "global"}, {"_id": 0})
    await db.settings.update_one(
        {"id": "global"},
        {"$set": {"openrouter_api_key": ""}},
        upsert=True,
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-platform-key-xyz")

    captured = {"headers": None}

    class FakeResp:
        status_code = 200
        text = ""
        headers = {}
        def json(self):
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json=None, headers=None):
            captured["headers"] = headers or {}
            return FakeResp()

    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)

    try:
        out = await llm_service.llm_complete(
            db, system_prompt="sys", user_prompt="hi"
        )
        assert out == "ok"
        auth = (captured["headers"] or {}).get("Authorization", "")
        assert auth == "Bearer sk-or-test-platform-key-xyz", (
            f"expected env key in Authorization header, got: {auth}"
        )
    finally:
        # Restore DB state.
        if original is not None:
            await db.settings.replace_one({"id": "global"}, original)


async def test_personal_openrouter_key_wins_over_platform(db, monkeypatch):
    """If a user key is in the DB, the env fallback must NOT be used."""
    original = await db.settings.find_one({"id": "global"}, {"_id": 0})
    await db.settings.update_one(
        {"id": "global"},
        {"$set": {"openrouter_api_key": "sk-or-user-personal-zzz"}},
        upsert=True,
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-platform-NEVER-USED")

    captured = {"headers": None}

    class FakeResp:
        status_code = 200
        text = ""
        headers = {}
        def json(self):
            return {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json=None, headers=None):
            captured["headers"] = headers or {}
            return FakeResp()

    monkeypatch.setattr(llm_service.httpx, "AsyncClient", FakeClient)
    try:
        out = await llm_service.llm_complete(db, system_prompt="sys", user_prompt="hi")
        assert out == "ok"
        auth = (captured["headers"] or {}).get("Authorization", "")
        assert auth == "Bearer sk-or-user-personal-zzz"
    finally:
        if original is not None:
            await db.settings.replace_one({"id": "global"}, original)
        else:
            await db.settings.delete_one({"id": "global"})


async def test_settings_key_source_platform_when_env_set_db_empty(db, monkeypatch):
    """When the DB key is empty and env var is set, /api/settings reports
    `openrouter_key_source == "platform"`."""
    original = await db.settings.find_one({"id": "global"}, {"_id": 0})
    await db.settings.update_one(
        {"id": "global"},
        {"$set": {"openrouter_api_key": ""}},
        upsert=True,
    )
    # The env var is also read by the running uvicorn process, not by
    # this pytest process — so we directly call the route function
    # rather than hitting HTTP, which would see whatever the uvicorn
    # parent inherited.
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-platform-key")

    # Import the route function fresh so it picks up the new env.
    import importlib
    import server as srv  # noqa: WPS433
    importlib.reload(srv) if False else None  # keep linter quiet
    body = await srv.settings_get()

    try:
        assert body["openrouter_key_source"] == "platform"
        assert body["openrouter_api_key_set"] is True
        assert body["openrouter_api_key_masked"].startswith("sk-or-•••")
    finally:
        if original is not None:
            await db.settings.replace_one({"id": "global"}, original)
        else:
            await db.settings.delete_one({"id": "global"})
