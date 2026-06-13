import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

BACKEND_ROOT = Path(__file__).resolve().parents[1]
for p in (BACKEND_ROOT, BACKEND_ROOT / "routes"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

pytestmark = pytest.mark.unit


class _Users:
    def __init__(self, user=None):
        self.user = dict(user or {})
        self.inserted = None

    async def find_one(self, query, projection=None):
        if query.get("email") and query["email"] == self.user.get("email"):
            return dict(self.user)
        return None

    async def insert_one(self, doc):
        self.inserted = dict(doc)
        self.user = dict(doc)

    async def update_one(self, query, update):
        self.last_update_query = dict(query)
        self.last_update = dict(update)
        self.user.update(update.get("$set", {}))


class _LoginAttempts:
    def __init__(self):
        self.rows = []
        self.last_count_query = None

    async def count_documents(self, query):
        self.last_count_query = dict(query)
        return 0

    async def insert_one(self, doc):
        self.rows.append(dict(doc))


class _AuthDb:
    def __init__(self, user=None):
        self.users = _Users(user)
        self.login_attempts = _LoginAttempts()


@pytest.mark.asyncio
async def test_register_user_does_not_issue_session_token():
    from auth import register_user
    from models.schemas import RegisterIn

    db = _AuthDb()
    out = await register_user(
        db,
        RegisterIn(email="new@example.com", password="Secret123!", name="New User"),
    )

    assert "token" not in out
    assert out["user"]["email"] == "new@example.com"
    assert out["user"]["email_verified"] is False


@pytest.mark.asyncio
async def test_login_rejects_unverified_password_account(monkeypatch):
    from auth import hash_password, login_user
    from models.schemas import LoginIn

    monkeypatch.setenv("JWT_SECRET", "test-secret-v192")
    db = _AuthDb({
        "id": "u_1",
        "email": "pending@example.com",
        "password_hash": hash_password("Secret123!"),
        "role": "user",
        "email_verified": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

    with pytest.raises(HTTPException) as exc:
        await login_user(db, LoginIn(email="pending@example.com", password="Secret123!"))

    assert exc.value.status_code == 403
    assert "Confirm your email" in str(exc.value.detail)
    assert db.login_attempts.last_count_query["blocked_reason"] == {"$ne": "email_unverified"}
    assert db.login_attempts.rows[-1]["ok"] is False
    assert db.login_attempts.rows[-1]["blocked_reason"] == "email_unverified"


class _Settings:
    async def find_one(self, query, projection=None):
        return {
            "id": "global",
            "resend_api_key": "re_TEST",
            "digest_from_email": "Bad Sender <onboarding@example.invalid>",
        }


class _EmailDb:
    settings = _Settings()


@pytest.mark.asyncio
async def test_send_digest_email_allows_transactional_from_override(monkeypatch):
    import digest_service

    sent = {}

    class _Emails:
        @staticmethod
        def send(params):
            sent.update(params)
            return {"id": "email_123"}

    monkeypatch.setitem(
        sys.modules,
        "resend",
        SimpleNamespace(api_key="", Emails=_Emails),
    )

    ok, message = await digest_service.send_digest_email(
        _EmailDb(),
        ["user@example.com"],
        "Confirm your Greenlight email",
        "<p>Confirm</p>",
        "Confirm",
        from_email="Greenlight <noreply@greenlightyourapp.com>",
    )

    assert ok is True
    assert message == "email_123"
    assert sent["from"] == "Greenlight <noreply@greenlightyourapp.com>"


@pytest.mark.asyncio
async def test_verification_email_uses_frontend_token_route(monkeypatch):
    import routes.auth_routes as auth_routes

    sent = {}

    async def fake_send_digest_email(db, recipients, subject, html, text, from_email=None):
        sent.update({"html": html, "text": text, "recipients": recipients})
        return True, "email_123"

    monkeypatch.setattr(auth_routes, "_frontend_url", lambda: "https://greenlightyourapp.com")
    monkeypatch.setitem(
        sys.modules,
        "digest_service",
        SimpleNamespace(send_digest_email=fake_send_digest_email),
    )

    db = _AuthDb({
        "id": "u_1",
        "email": "new@example.com",
        "name": "New User",
    })

    result = await auth_routes._send_verification_email(db, db.users.user)

    assert result["sent"] is True
    assert "https://greenlightyourapp.com/verify-email?token=" in sent["text"]
    assert "/api/auth/verify-email" not in sent["text"]
