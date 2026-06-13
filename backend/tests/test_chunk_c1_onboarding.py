"""Chunk C1 — Onboarding wizard step persistence.

Three angles pinned:

1. PATCH/GET round-trip: a step write is reflected on the next read.
2. Status transitions: `in_progress` → `completed`, `in_progress` →
   `skipped`. Illegal status values are rejected with 400.
3. Cross-user isolation: user A's persisted wizard state must never
   leak into user B's GET response (the regression we'd actually
   ship in production if we wrote a global doc).
"""
from __future__ import annotations

import os

import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


@pytest.fixture(autouse=True)
def _reset_state(admin_client, user_client):
    """Clear onboarding fields on both users so each test starts
    from a known-empty slate. Best-effort — if PyMongo isn't
    available the tests still pass against a clean DB."""
    try:
        from pymongo import MongoClient
        client = MongoClient(os.environ["MONGO_URL"])
        db = client[os.environ["DB_NAME"]]
        for email in (os.environ.get("ADMIN_EMAIL"), os.environ.get("TEST_USER_EMAIL")):
            if not email:
                continue
            u = db.users.find_one({"email": email}, {"id": 1})
            if u:
                db.user_prefs.update_one(
                    {"user_id": u["id"]},
                    {
                        "$unset": {
                            "onboarding_step": "",
                            "onboarding_status": "",
                            "onboarding_updated_at": "",
                        },
                    },
                )
        client.close()
    except Exception:
        pass
    yield


class TestPatchGetRoundtrip:
    def test_patch_persists_and_get_returns_same_step(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 3, "status": "in_progress"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["step"] == 3
        assert body["status"] == "in_progress"

        r2 = admin_client.get(f"{BASE_URL}/api/me/onboarding", timeout=10)
        assert r2.status_code == 200, r2.text
        state = r2.json()
        assert state["step"] == 3
        assert state["status"] == "in_progress"
        assert state["updated_at"]

    def test_get_returns_empty_defaults_when_unset(self, admin_client):
        r = admin_client.get(f"{BASE_URL}/api/me/onboarding", timeout=10)
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["step"] == 0
        assert state["status"] in (None, "")


class TestStatusTransitions:
    def test_in_progress_to_completed(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 2, "status": "in_progress"},
            timeout=10,
        )
        r = admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 4, "status": "completed"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        state = admin_client.get(f"{BASE_URL}/api/me/onboarding", timeout=10).json()
        assert state["status"] == "completed"
        assert state["step"] == 4
        # `completed` also stamps onboarded_at — confirm via /api/user/prefs.
        prefs = admin_client.get(f"{BASE_URL}/api/user/prefs", timeout=10).json()
        assert prefs.get("onboarded_at")

    def test_in_progress_to_skipped(self, admin_client):
        admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 2, "status": "in_progress"},
            timeout=10,
        )
        r = admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 2, "status": "skipped"},
            timeout=10,
        )
        assert r.status_code == 200, r.text
        state = admin_client.get(f"{BASE_URL}/api/me/onboarding", timeout=10).json()
        assert state["status"] == "skipped"

    def test_invalid_status_rejected(self, admin_client):
        r = admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 1, "status": "bogus"},
            timeout=10,
        )
        assert r.status_code == 400, r.text


class TestCrossUserIsolation:
    def test_user_b_never_sees_user_as_progress(self, admin_client, user_client):
        # Admin advances to step 3.
        admin_client.patch(
            f"{BASE_URL}/api/me/onboarding",
            json={"step": 3, "status": "in_progress"},
            timeout=10,
        )
        # The non-admin test user's state must NOT reflect that write.
        r = user_client.get(f"{BASE_URL}/api/me/onboarding", timeout=10)
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["step"] == 0
        assert state["status"] in (None, "")
