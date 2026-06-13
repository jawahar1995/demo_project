"""Phase G-1 — RBAC + cookie + CSRF + audit + API tokens regression tests.

8 tests covering the binary acceptance criteria. All hit the LIVE
FastAPI server at localhost:8001 (same pattern as F-1/F-2 tests).

Coverage:
  1. Migration is idempotent: every user has a default org, every
     project has org_id; running the migration twice writes nothing.
  2. Cross-org GET → 404 (NOT 403, NOT the project body).
  3. RBAC role hierarchy: viewer can GET, cannot POST /execute;
     editor CAN execute.
  4. Login sets HttpOnly Secure SameSite=Lax cookie + returns
     csrf_token in body.
  5. Cookie-auth POST without X-CSRF-Token → 403; with matching
     token → 200.
  6. Bearer PAT auth bypasses CSRF entirely.
  7. Audit log writes user.login + project.created rows; credentials
     never appear in audit `after`.
  8. Personal API token: create → use → revoke → 401.
"""
from __future__ import annotations

import os
import sys
import uuid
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

BASE = "http://localhost:8001"


# ---------------------------------------------------------------- fixtures


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    yield c[os.environ["DB_NAME"]]
    c.close()


async def _register(email: Optional[str] = None):  # noqa: F821
    pass

from typing import Optional, Tuple  # noqa: E402


async def _register_user(email_hint: str = "g1") -> Tuple[str, str, str, str]:
    """Returns (email, jwt, csrf_token, user_id)."""
    email = f"{email_hint}+{uuid.uuid4().hex[:8]}@example.com"
    pwd = "G1TestPwd!2026"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "name": email_hint},
        )
        assert r.status_code == 200, r.text
        body = r.json()
    return email, body["token"], body.get("csrf_token") or "", body["user"]["id"]


async def _login(email: str, password: str = "G1TestPwd!2026") -> Tuple[httpx.AsyncClient, dict, str, str]:
    """Returns (client_with_cookie_header_pinned, login_body, set_cookie_header, raw_cookie_value).

    NOTE: the cookie is `Secure`, so httpx won't auto-replay it over
    plain http://localhost:8001. We pin it manually as a header on
    the returned client for cookie-auth tests.
    """
    cli = httpx.AsyncClient(base_url=BASE, timeout=10.0)
    r = await cli.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    set_cookie = r.headers.get("set-cookie") or ""
    # Pull the greenlight_session value out of the Set-Cookie header.
    raw_cookie = ""
    for part in set_cookie.split(","):
        part = part.strip()
        if part.startswith("greenlight_session="):
            raw_cookie = part.split(";", 1)[0].split("=", 1)[1]
            break
    if raw_cookie:
        cli.headers["Cookie"] = f"greenlight_session={raw_cookie}"
    return cli, r.json(), set_cookie, raw_cookie


# ---------------------------------------------------------------- 1. Migration idempotent


async def test_migration_creates_default_org_and_is_idempotent(db):
    from tenancy import run_phaseG1_migration, ensure_indexes

    await ensure_indexes(db)
    # Run twice — second invocation must be a no-op.
    plan1 = await run_phaseG1_migration(db, dry_run=False)
    plan2 = await run_phaseG1_migration(db, dry_run=False)
    # All counts on second run must be 0 (no work to do).
    assert plan2["orgs_to_create"] == 0
    assert plan2["projects_to_assign"] == 0
    for v in plan2["by_collection"].values():
        assert v == 0

    # Every user has an owner membership somewhere.
    users = await db.users.count_documents({})
    owners = await db.org_members.count_documents({"role": "owner"})
    assert owners >= users, f"users={users} owners={owners}"

    # Every project has org_id stamped.
    no_org = await db.projects.count_documents({"org_id": {"$exists": False}})
    assert no_org == 0


# ---------------------------------------------------------------- 2. Cross-org → 404


async def test_cross_org_get_returns_404_not_project_body(db):
    _ea, jwt_a, _csrf_a, _ua = await _register_user("xa")
    _eb, jwt_b, _csrf_b, _ub = await _register_user("xb")
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={"name": "cross-org", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {jwt_a}"},
        )
        assert r.status_code == 200, r.text
        proj_id = r.json()["id"]

        # User B (different org) probes user A's project — must 404.
        r2 = await c.get(
            f"/api/projects/{proj_id}",
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        assert r2.status_code == 404
        body = r2.text
        assert "cross-org" not in body, "Project name leaked despite 404"
        assert "https://x.test" not in body


# ---------------------------------------------------------------- 3. RBAC viewer vs editor


async def test_viewer_blocked_editor_allowed(db):
    _ea, jwt_a, _csrf_a, ua = await _register_user("rv-owner")
    _eb, jwt_b, _csrf_b, ub = await _register_user("rv-viewer")

    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={"name": "rbac-proj", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {jwt_a}"},
        )
        proj_id = r.json()["id"]
        org_id = r.json()["org_id"]

    # Add B as VIEWER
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
        # GET works (viewer+)
        r1 = await c.get(
            f"/api/projects/{proj_id}",
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        assert r1.status_code == 200, r1.text

        # POST /execute fails (editor+)
        r2 = await c.post(
            f"/api/projects/{proj_id}/execute",
            json={},
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        assert r2.status_code == 403, r2.text
        assert "viewer" in r2.text.lower()

    # Promote B to EDITOR
    await db.org_members.update_one(
        {"org_id": org_id, "user_id": ub}, {"$set": {"role": "editor"}},
    )

    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r3 = await c.post(
            f"/api/projects/{proj_id}/execute",
            json={},
            headers={"Authorization": f"Bearer {jwt_b}"},
        )
        # 400 (no plan with cases) is fine — what matters is NOT 403.
        # 200 also fine if a plan happens to exist.
        assert r3.status_code != 403, f"Editor was rejected: {r3.text}"
        assert r3.status_code in (200, 400), r3.status_code


# ---------------------------------------------------------------- 4. Cookie attrs + csrf in body


async def test_login_sets_httponly_cookie_and_returns_csrf():
    email, _jwt, _csrf, _uid = await _register_user("ck")
    cli, body, set_cookie, _raw = await _login(email)
    try:
        # Body
        assert isinstance(body.get("csrf_token"), str) and body["csrf_token"]
        # Cookie attributes
        sc = set_cookie.lower()
        assert "greenlight_session=" in sc
        assert "httponly" in sc
        assert "secure" in sc
        assert "samesite=lax" in sc
    finally:
        await cli.aclose()


# ---------------------------------------------------------------- 5. CSRF gate


async def test_cookie_auth_post_requires_csrf_header():
    email, _jwt, _csrf_reg, _uid = await _register_user("csrf")
    cli, body, _set_cookie, _raw = await _login(email)
    csrf = body["csrf_token"]
    try:
        # No header → 403
        r1 = await cli.post(
            "/api/projects",
            json={"name": "no-csrf", "url": "https://x.test"},
        )
        assert r1.status_code == 403, r1.text
        assert "CSRF" in r1.text or "csrf" in r1.text.lower()

        # Wrong header → 403
        r2 = await cli.post(
            "/api/projects",
            json={"name": "wrong-csrf", "url": "https://x.test"},
            headers={"X-CSRF-Token": "glcsrf_WRONG"},
        )
        assert r2.status_code == 403

        # Right header → 200
        r3 = await cli.post(
            "/api/projects",
            json={"name": "right-csrf", "url": "https://x.test"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r3.status_code == 200, r3.text
    finally:
        await cli.aclose()


# ---------------------------------------------------------------- 6. Bearer bypasses CSRF


async def test_bearer_token_bypasses_csrf():
    """Header-bearer auth (whether JWT or PAT) is not vulnerable to
    CSRF and must NOT require the X-CSRF-Token header."""
    _email, jwt, _csrf, _uid = await _register_user("brb")
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={"name": "bearer-no-csrf", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r.status_code == 200, r.text


# ---------------------------------------------------------------- 7. Audit log


async def test_audit_log_writes_login_and_project_create_no_credentials(db):
    email, jwt, _csrf, uid = await _register_user("au")
    # Create a project (audit row written)
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/projects",
            json={"name": "audit-test", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r.status_code == 200
        proj_id = r.json()["id"]

    # login event
    cli, body, _, _ = await _login(email)
    await cli.aclose()

    # Verify audit rows
    rows = await db.audit_logs.find(
        {"actor_user_id": uid}, {"_id": 0},
    ).sort("ts_epoch", -1).to_list(20)
    actions = {r.get("action") for r in rows}
    assert "user.login" in actions
    assert "user.registered" in actions
    assert "project.created" in actions

    # No credentials in any audit row for this actor
    for row in rows:
        blob = str(row.get("after") or "") + str(row.get("before") or "")
        assert "G1TestPwd" not in blob, f"password leaked in audit row: {row}"


# ---------------------------------------------------------------- 8. PAT lifecycle


async def test_personal_api_token_create_use_revoke_round_trip(db):
    _email, jwt, _csrf, uid = await _register_user("pat")
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        # Create
        r = await c.post(
            "/api/me/api-tokens",
            json={"name": "pytest-pat", "scopes": ["read", "write"]},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        full = body["token"]
        prefix = body["prefix"]
        token_id = body["id"]
        assert full.startswith("gl_pat_")
        assert prefix == full[:15]  # "gl_pat_" + 8 hex chars

        # List — full token must NOT appear
        r2 = await c.get(
            "/api/me/api-tokens",
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r2.status_code == 200
        rows = r2.json()
        assert any(row["id"] == token_id for row in rows)
        for row in rows:
            assert "token" not in row
            assert "hash" not in row

        # Use the PAT — no CSRF required
        r3 = await c.post(
            "/api/projects",
            json={"name": "pat-created", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {full}"},
        )
        assert r3.status_code == 200, r3.text

        # Revoke
        r4 = await c.delete(
            f"/api/me/api-tokens/{token_id}",
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r4.status_code == 200

        # PAT now rejected with 401
        r5 = await c.post(
            "/api/projects",
            json={"name": "should-fail", "url": "https://x.test"},
            headers={"Authorization": f"Bearer {full}"},
        )
        assert r5.status_code == 401, r5.text
