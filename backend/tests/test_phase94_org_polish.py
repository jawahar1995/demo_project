"""Phase 9.4 — Org admin polish backend tests.

Covers:
1. Transfer ownership happy path — owner→admin member, roles swap.
2. Non-owner caller blocked (403).
3. Non-member target blocked (400).
4. Personal org transfer blocked (403).
5. Abandoned-invite cleanup flips pending+expired → expired.
"""
import asyncio
import os
import time
import uuid

import pytest
import requests


BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/")


# ---------- helpers (mirror Phase 9.1 fixture pattern) ---------------


def _login(email: str, password: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(
        f"{BASE_URL}/api/auth/login",
        json={"email": email, "password": password},
        timeout=30,
    )
    if r.status_code != 200:
        pytest.skip(f"login failed for {email}: {r.status_code} {r.text[:120]}")
    p = r.json()
    s.headers["Authorization"] = f"Bearer {p['token']}"
    if p.get("csrf_token"):
        s.headers["X-CSRF-Token"] = p["csrf_token"]
    s.user_id = p["user"]["id"]  # type: ignore[attr-defined]
    s.user_email = p["user"]["email"]  # type: ignore[attr-defined]
    return s


def _register(email: str, password: str = "Test1234!") -> requests.Session:
    r = requests.post(
        f"{BASE_URL}/api/auth/register",
        json={"email": email, "password": password, "name": email.split("@")[0]},
        timeout=30,
    )
    if r.status_code not in (200, 201):
        pytest.skip(f"register failed for {email}: {r.status_code} {r.text[:160]}")
    return _login(email, password)


def _unique_email(prefix: str) -> str:
    return f"{prefix}+{uuid.uuid4().hex[:8]}@phase94test.example.com"


@pytest.fixture(scope="module")
def alice():
    return _register(_unique_email("alice94"))


@pytest.fixture(scope="module")
def bob():
    return _register(_unique_email("bob94"))


def _create_shared_org_with_bob_as(role: str, alice, bob):
    """Helper: Alice creates a fresh shared org and adds Bob with the
    given role via invite+accept. Returns the org_id."""
    r = alice.post(
        f"{BASE_URL}/api/orgs",
        json={"name": f"P94 {uuid.uuid4().hex[:6]}"},
        timeout=30,
    )
    assert r.status_code == 200, r.text
    org_id = r.json()["id"]

    inv = alice.post(
        f"{BASE_URL}/api/orgs/{org_id}/invites",
        json={"email": bob.user_email, "role": role},
        timeout=30,
    ).json()
    r = bob.post(f"{BASE_URL}/api/orgs/invites/{inv['token']}/accept", timeout=30)
    assert r.status_code == 200, r.text
    return org_id


# ---------- transfer ownership ---------------------------------------


def test_transfer_ownership_happy_path(alice, bob):
    org_id = _create_shared_org_with_bob_as("admin", alice, bob)

    r = alice.post(
        f"{BASE_URL}/api/orgs/{org_id}/transfer-ownership/{bob.user_id}",
        timeout=30,
    )
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["previous_owner_user_id"] == alice.user_id
    assert payload["new_owner_user_id"] == bob.user_id

    # Verify member roles swapped
    r = alice.get(f"{BASE_URL}/api/orgs/{org_id}/members", timeout=30)
    assert r.status_code == 200, r.text
    members = {m["user_id"]: m for m in r.json()}
    assert members[alice.user_id]["role"] == "admin"
    assert members[bob.user_id]["role"] == "owner"

    # Cleanup — Bob (new owner) archives the org
    bob.delete(f"{BASE_URL}/api/orgs/{org_id}", timeout=30)


def test_transfer_ownership_non_owner_blocked(alice, bob):
    org_id = _create_shared_org_with_bob_as("admin", alice, bob)
    # Bob (admin, not owner) attempts to transfer back to himself
    r = bob.post(
        f"{BASE_URL}/api/orgs/{org_id}/transfer-ownership/{bob.user_id}",
        timeout=30,
    )
    assert r.status_code == 403, r.text
    # Cleanup
    alice.delete(f"{BASE_URL}/api/orgs/{org_id}", timeout=30)


def test_transfer_ownership_non_member_blocked(alice, bob):
    # Alice creates an org WITHOUT inviting Bob first; tries to transfer to him.
    r = alice.post(
        f"{BASE_URL}/api/orgs",
        json={"name": f"P94-Solo {uuid.uuid4().hex[:6]}"},
        timeout=30,
    )
    org_id = r.json()["id"]
    r = alice.post(
        f"{BASE_URL}/api/orgs/{org_id}/transfer-ownership/{bob.user_id}",
        timeout=30,
    )
    assert r.status_code == 400, r.text
    assert "member" in (r.json().get("detail") or "").lower()
    # Cleanup
    alice.delete(f"{BASE_URL}/api/orgs/{org_id}", timeout=30)


def test_transfer_ownership_personal_org_blocked(alice, bob):
    # Alice's personal org — surfaced from /me/orgs
    r = alice.get(f"{BASE_URL}/api/me/orgs", timeout=30)
    personal = next(
        (o for o in r.json()
         if o.get("role") == "owner"
         and ("personal" in (o.get("name") or "").lower()
              or o.get("name", "").startswith("Personal — "))),
        None,
    )
    if not personal:
        personal = next(o for o in r.json() if o.get("role") == "owner")
    r = alice.post(
        f"{BASE_URL}/api/orgs/{personal['org_id']}/transfer-ownership/{bob.user_id}",
        timeout=30,
    )
    assert r.status_code == 403, r.text


# ---------- abandoned invite cleanup ---------------------------------


def test_invite_cleanup_flips_expired(alice):
    """Insert a pending invite with `expires_at` in the past, run the
    cleanup function directly, assert status flips to ``expired``."""
    import asyncio as _asyncio
    from datetime import datetime, timedelta, timezone

    from motor.motor_asyncio import AsyncIOMotorClient

    # Create a fresh org to host the invite
    r = alice.post(
        f"{BASE_URL}/api/orgs",
        json={"name": f"P94-Cleanup {uuid.uuid4().hex[:6]}"},
        timeout=30,
    )
    org_id = r.json()["id"]
    invite_email = _unique_email("ghost94")
    r = alice.post(
        f"{BASE_URL}/api/orgs/{org_id}/invites",
        json={"email": invite_email, "role": "viewer"},
        timeout=30,
    )
    assert r.status_code == 200, r.text
    invite_id = r.json()["id"]

    # Backdate expires_at — pretend it expired yesterday
    yesterday_iso = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    async def _backdate_then_cleanup():
        cli = AsyncIOMotorClient(os.environ["MONGO_URL"])
        try:
            db = cli[os.environ["DB_NAME"]]
            await db.org_invites.update_one(
                {"id": invite_id}, {"$set": {"expires_at": yesterday_iso}},
            )
            # Import the cleanup function directly (no cron loop needed)
            import sys
            backend_dir = os.path.join(os.path.dirname(__file__), "..")
            sys.path.insert(0, os.path.abspath(backend_dir))
            from scheduler import cleanup_expired_invites
            flipped = await cleanup_expired_invites(db)
            after = await db.org_invites.find_one({"id": invite_id}, {"_id": 0})
            return flipped, after
        finally:
            cli.close()

    flipped, after = _asyncio.run(_backdate_then_cleanup())
    assert flipped >= 1
    assert after["status"] == "expired"
    assert after.get("expired_at")

    # Cleanup
    alice.delete(f"{BASE_URL}/api/orgs/{org_id}", timeout=30)
