"""Phase 8 — Onboarding wizard backend tests.

Two angles pinned here:

  1. **Skip is idempotent.** Calling /onboarding/skip once sets
     ``user_prefs.onboarded_at`` to an ISO timestamp. Calling it again
     is harmless (no error, no counter bump).

  2. **Free-run cap.** /onboarding/start-first-run can only be called
     once per user_id; the second call returns 409 with a clear
     message. The first call requires a valid project with a
     non-empty plan, so we set that up via /nl-generate-plan in
     commit-only mode (no LLM hit).
"""
from __future__ import annotations

import os
import uuid

import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


SYNTH_PLAN = {
    "plan_name": "Smoke plan",
    "modules": [
        {
            "name": "Smoke",
            "groups": [
                {
                    "name": "Public",
                    "cases": [
                        {
                            "name": "Visit landing",
                            "steps": [
                                {"action": "navigate", "url": "https://example.com"},
                                {"action": "assert_url", "contains": "/"},
                            ],
                        },
                    ],
                },
            ],
        },
    ],
}


@pytest.fixture
def fresh_project(admin_client):
    """Create a project AND seed it with a non-empty plan."""
    payload = {
        "name": f"TEST_phase8_{uuid.uuid4().hex[:6]}",
        "description": "phase 8 onboarding test",
        "url": "https://example.com",
        "tech_stack": "HTML",
        "auth_creds": "",
        "notes": "TEST_ data",
    }
    r = admin_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=60)
    if r.status_code != 200:
        pytest.skip(f"project setup failed: {r.status_code}")
    proj = r.json()
    # Commit a synthetic plan via the Phase 7.4 commit-only path so the
    # auto-execute step has something to dispatch.
    r2 = admin_client.post(
        f"{BASE_URL}/api/projects/{proj['id']}/nl-generate-plan",
        json={"commit": True, "plan": SYNTH_PLAN},
        timeout=15,
    )
    if r2.status_code != 200:
        pytest.skip(f"plan seed failed: {r2.status_code}")
    yield proj
    try:
        admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _reset_onboarding_state():
    """Each test starts with a clean onboarding slate so the
    /start-first-run cap is fresh. We delete the admin's user_prefs
    doc directly via PyMongo (sync — pytest-asyncio mode=AUTO
    deadlocks if we asyncio.run inside a fixture).
    """
    import os as _os
    try:
        from pymongo import MongoClient
        mongo_url = _os.environ.get("MONGO_URL")
        db_name = _os.environ.get("DB_NAME")
        if mongo_url and db_name:
            client = MongoClient(mongo_url)
            db = client[db_name]
            admin = db.users.find_one(
                {"email": "admin+greenlight@makerbay.xyz"}, {"id": 1},
            )
            if admin:
                db.user_prefs.delete_one({"user_id": admin["id"]})
            client.close()
    except Exception:
        pass
    yield


class TestOnboardingSkip:
    def test_skip_sets_onboarded_at_and_is_idempotent(self, admin_client):
        # First skip.
        r1 = admin_client.post(f"{BASE_URL}/api/onboarding/skip", timeout=10)
        assert r1.status_code == 200, r1.text
        prefs = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
        assert prefs.get("onboarded_at"), "onboarded_at not set after skip"
        first = prefs["onboarded_at"]

        # Second skip — overwrites timestamp (acceptable) but doesn't
        # error and doesn't touch onboarding_runs_used.
        r2 = admin_client.post(f"{BASE_URL}/api/onboarding/skip", timeout=10)
        assert r2.status_code == 200
        prefs2 = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
        assert prefs2.get("onboarded_at")
        assert prefs2.get("onboarding_runs_used", 0) == 0, (
            "skip must not bump the free-run counter"
        )
        # Timestamp likely advanced; that's fine — what matters is
        # it's still set.
        assert prefs2["onboarded_at"] >= first or prefs2["onboarded_at"] == first


class TestOnboardingFirstRunCap:
    def test_first_run_succeeds_then_second_returns_409(self, admin_client, fresh_project):
        r1 = admin_client.post(
            f"{BASE_URL}/api/onboarding/start-first-run",
            json={"project_id": fresh_project["id"]},
            timeout=30,
        )
        assert r1.status_code == 200, r1.text[:200]
        body = r1.json()
        assert body.get("execution_id", "").startswith("exec_")
        assert body["project_id"] == fresh_project["id"]

        # Counter bumped + onboarded_at set.
        prefs = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
        assert prefs.get("onboarding_runs_used") == 1
        assert prefs.get("onboarded_at")

        # Second call — same user, even different project — should
        # 409 with the "free run used" message.
        r2 = admin_client.post(
            f"{BASE_URL}/api/onboarding/start-first-run",
            json={"project_id": fresh_project["id"]},
            timeout=10,
        )
        assert r2.status_code == 409, r2.text
        msg = (r2.json().get("detail") or "").lower()
        assert "free first run" in msg or "first run" in msg, (
            f"expected free-run message, got: {r2.json()}"
        )

    def test_first_run_rejects_project_without_plan(self, admin_client):
        # Create a fresh project but DO NOT seed a plan.
        r = admin_client.post(
            f"{BASE_URL}/api/projects",
            json={
                "name": f"TEST_no_plan_{uuid.uuid4().hex[:6]}",
                "url": "https://example.com",
                "description": "",
                "tech_stack": "",
                "auth_creds": "",
                "notes": "",
            },
            timeout=30,
        )
        if r.status_code != 200:
            pytest.skip(f"project setup failed: {r.status_code}")
        proj = r.json()
        try:
            rr = admin_client.post(
                f"{BASE_URL}/api/onboarding/start-first-run",
                json={"project_id": proj["id"]},
                timeout=10,
            )
            # No plan → 400. (We DON'T burn the free run on this.)
            assert rr.status_code == 400, rr.text
            prefs = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
            assert (prefs.get("onboarding_runs_used") or 0) == 0
        finally:
            admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)


class TestOnboardingReset:
    def test_reset_clears_onboarded_at_but_preserves_run_counter(
        self, admin_client, fresh_project,
    ):
        # Burn the free run first.
        r1 = admin_client.post(
            f"{BASE_URL}/api/onboarding/start-first-run",
            json={"project_id": fresh_project["id"]},
            timeout=30,
        )
        assert r1.status_code == 200
        # Reset.
        r2 = admin_client.post(f"{BASE_URL}/api/onboarding/reset", timeout=10)
        assert r2.status_code == 200
        prefs = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
        assert not prefs.get("onboarded_at"), "reset must clear onboarded_at"
        # But the free-run counter is preserved — replay is a UX
        # affordance, not a "give me another free run" lever.
        assert prefs.get("onboarding_runs_used") == 1, (
            "reset must NOT zero the free-run counter"
        )
        # And confirm: a subsequent start-first-run still 409s.
        r3 = admin_client.post(
            f"{BASE_URL}/api/onboarding/start-first-run",
            json={"project_id": fresh_project["id"]},
            timeout=10,
        )
        assert r3.status_code == 409
