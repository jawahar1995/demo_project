"""Phase G-2 — SSO + Org Admin regression tests.

Hits the LIVE FastAPI server at localhost:8001 (same pattern as
G-1 tests). For SSO callback flows we monkeypatch httpx.AsyncClient
so we never call live Google/GitHub.

Coverage:
  1. /api/auth/sso/google/start returns 200 (mounted), shape
     includes `configured` + `redirect_url` keys.
  2. /api/auth/sso/github/start returns 200, same shape.
  3. When env vars are present, google start returns
     configured=True + a real accounts.google.com URL with PKCE.
  4. When env vars are present, github start returns configured=True
     + github.com/login/oauth/authorize URL.
  5. Org-admin POST /api/orgs/{id}/invites without auth → 401
     (mounted, NOT 404).
  6. Org-admin PATCH /api/orgs/{id}/members/{u} without auth → 401.
  7. /api/me/orgs lists the auth'd user's orgs.
  8. Admin can create an invite for their default org → row in
     org_invites + audit log row written.
  9. Public GET /api/orgs/invites/{token} returns invite metadata
     without auth.
  10. Non-admin (viewer/editor) cannot create invites → 403.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Tuple

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

BASE = "http://localhost:8001"


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


async def _register_user(email_hint: str = "g2") -> Tuple[str, str, str]:
    """Returns (email, jwt, user_id)."""
    email = f"{email_hint}+{uuid.uuid4().hex[:8]}@example.com"
    pwd = "G2TestPwd!2026"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "name": email_hint},
        )
        assert r.status_code == 200, r.text
        body = r.json()
    return email, body["token"], body["user"]["id"]


# ============================================================
# 1. Google SSO start route is mounted
# ============================================================

async def test_sso_google_start_mounted_returns_200():
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.get("/api/auth/sso/google/start")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["provider"] == "google"
    assert "configured" in j
    assert "redirect_url" in j


# ============================================================
# 2. GitHub SSO start route is mounted
# ============================================================

async def test_sso_github_start_mounted_returns_200():
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.get("/api/auth/sso/github/start")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["provider"] == "github"
    assert "configured" in j
    assert "redirect_url" in j


# ============================================================
# 3. When configured, Google start returns a real auth URL with PKCE
# ============================================================

def test_sso_google_helper_builds_pkce_url(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")
    import importlib
    import sso as sso_mod
    importlib.reload(sso_mod)
    assert sso_mod.google_configured() is True
    url, state, verifier = sso_mod.google_start_url()
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "client_id=test-client-id" in url
    assert "code_challenge=" in url
    assert "code_challenge_method=S256" in url
    assert "scope=openid+email+profile" in url
    assert state and verifier and len(state) >= 24 and len(verifier) >= 40


# ============================================================
# 4. When configured, GitHub start returns a real auth URL
# ============================================================

def test_sso_github_helper_builds_oauth_url(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "Iv1.test123")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-secret")
    import importlib
    import sso as sso_mod
    importlib.reload(sso_mod)
    assert sso_mod.github_configured() is True
    url, state = sso_mod.github_start_url()
    assert url.startswith("https://github.com/login/oauth/authorize?")
    assert "client_id=Iv1.test123" in url
    assert "scope=read%3Auser+user%3Aemail" in url
    assert state and len(state) >= 24


# ============================================================
# 5. Org admin POST /invites without auth → 401 (mounted, NOT 404)
# ============================================================

async def test_orgs_invites_post_unauthenticated_returns_401():
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/orgs/foo/invites",
            json={"email": "x@y.test", "role": "viewer"},
        )
    assert r.status_code == 401, (
        f"Expected 401 (auth required) — route MUST be mounted; got "
        f"{r.status_code}: {r.text[:200]}"
    )


# ============================================================
# 6. Org admin PATCH /members/{u} without auth → 401
# ============================================================

async def test_orgs_members_patch_unauthenticated_returns_401():
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.patch(
            "/api/orgs/foo/members/bar",
            json={"role": "editor"},
        )
    assert r.status_code == 401, (
        f"Expected 401 (auth required); got {r.status_code}: {r.text[:200]}"
    )


# ============================================================
# 7. GET /api/me/orgs lists current user's orgs
# ============================================================

async def test_me_orgs_lists_default_org(db):
    _email, jwt, _uid = await _register_user("orgs-list")
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.get(
            "/api/me/orgs",
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    rows = r.json()
    assert isinstance(rows, list)
    assert len(rows) >= 1
    # Owner of default org
    roles = {row["role"] for row in rows}
    assert "owner" in roles


# ============================================================
# 8. Admin can create an invite → row in DB + audit log
# ============================================================

async def test_admin_creates_invite_writes_db_and_audit(db):
    _email, jwt, uid = await _register_user("inv-admin")
    # Find the default org
    member = await db.org_members.find_one({"user_id": uid}, {"_id": 0})
    assert member, "default org membership missing"
    org_id = member["org_id"]
    invitee = f"invitee+{uuid.uuid4().hex[:8]}@example.com"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            f"/api/orgs/{org_id}/invites",
            json={"email": invitee, "role": "viewer"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["org_id"] == org_id
    assert body["email"] == invitee.lower()
    assert body["role"] == "viewer"
    assert body["status"] == "pending"
    assert body.get("token")
    # DB row exists
    row = await db.org_invites.find_one({"id": body["id"]}, {"_id": 0})
    assert row and row["org_id"] == org_id
    # Audit log row written
    audit = await db.audit_logs.find_one(
        {"action": "invite.created", "org_id": org_id, "actor_user_id": uid},
        {"_id": 0},
    )
    assert audit, "invite.created audit row not written"


# ============================================================
# 9. Public GET /api/orgs/invites/{token} returns metadata
# ============================================================

async def test_public_invite_lookup_does_not_require_auth(db):
    _email, jwt, uid = await _register_user("inv-pub")
    member = await db.org_members.find_one({"user_id": uid}, {"_id": 0})
    org_id = member["org_id"]
    invitee = f"pubinv+{uuid.uuid4().hex[:8]}@example.com"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            f"/api/orgs/{org_id}/invites",
            json={"email": invitee, "role": "editor"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r.status_code == 200
        token = r.json()["token"]
        # NO auth header — must be public
        r2 = await c.get(f"/api/orgs/invites/{token}")
    assert r2.status_code == 200, r2.text
    j = r2.json()
    assert j["role"] == "editor"
    assert j["email"] == invitee.lower()


# ============================================================
# 10. Viewer cannot create invites (403, not 200/401)
# ============================================================

async def test_viewer_cannot_create_invites(db):
    _ea, jwt_a, ua = await _register_user("inv-owner")
    _eb, jwt_b, ub = await _register_user("inv-viewer")
    # Make B a viewer in A's default org
    member_a = await db.org_members.find_one({"user_id": ua}, {"_id": 0})
    org_id = member_a["org_id"]
    await db.org_members.update_one(
        {"org_id": org_id, "user_id": ub},
        {"$set": {
            "id": "mem_" + uuid.uuid4().hex[:10],
            "org_id": org_id, "user_id": ub,
            "role": "viewer", "created_at": "2026-05-08T00:00:00+00:00",
        }},
        upsert=True,
    )
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            f"/api/orgs/{org_id}/invites",
            json={"email": "spam@example.com", "role": "viewer"},
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
    assert r.status_code == 403, r.text
    assert "admin" in r.text.lower()
