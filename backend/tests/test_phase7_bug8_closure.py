"""Phase 7.3 — Bug #8 closure regression suite.

Phase 7.2 forensics middleware traced the last live ObjectId-leak to
``GET /api/projects/{project_id}/plan``. Phase 7.3 wraps that route in
``serialize_mongo()`` (see ``backend/routes/projects/plans.py``).

This file pins that fix. Two angles:

  1. **Unit** — feed a synthetic plan dict containing a nested
     ``ObjectId`` through ``serialize_mongo`` and assert no
     ``ObjectId`` survives.
  2. **HTTP** — create a project, force-inject an ``ObjectId`` into the
     persisted plan doc, and assert the live route returns 200 with
     plain JSON (no ``ObjectId(...)`` substring).

If this test ever fails, the leak is back and the route layer needs a
new ``serialize_mongo()`` call — do not paper over by editing this
file.
"""
from __future__ import annotations

import os

import pytest
from bson import ObjectId

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")


# ---------------------------------------------------------------------------
# Unit — serializer covers the legacy nested-ObjectId plan shape.
# ---------------------------------------------------------------------------

class TestPlanSerializerUnit:
    def test_nested_objectid_in_case_step_is_stringified(self):
        from utils.mongo_serialize import serialize_mongo, _is_objectid_leaked
        legacy_plan = {
            "id": "plan_abc",
            "project_id": "proj_xyz",
            "name": "Default",
            "modules": [
                {
                    "id": "mod_1",
                    "_id": ObjectId(),  # legacy leak point
                    "groups": [
                        {
                            "id": "grp_1",
                            "cases": [
                                {
                                    "id": "case_1",
                                    "ref_id": ObjectId(),  # nested leak
                                    "steps": [
                                        {"action": "click", "selector": "#btn"},
                                    ],
                                },
                            ],
                        },
                    ],
                },
            ],
        }
        out = serialize_mongo(legacy_plan)
        assert not _is_objectid_leaked(out)
        # The legacy module `_id` got mapped to `_id_str` because the
        # dict already had a string `id`. Original `id` is preserved.
        assert out["modules"][0]["id"] == "mod_1"
        assert isinstance(out["modules"][0]["_id_str"], str)
        # Nested ref_id under cases became a string too.
        case = out["modules"][0]["groups"][0]["cases"][0]
        assert isinstance(case["ref_id"], str)


# ---------------------------------------------------------------------------
# HTTP — live route doesn't leak ObjectId.
# ---------------------------------------------------------------------------

class TestPlanRouteNoObjectIdLeak:
    @pytest.fixture
    def fresh_project(self, admin_client):
        payload = {
            "name": "TEST_bug8_closure_plan_leak",
            "description": "Phase 7.3 regression project",
            "url": "https://example.com",
            "tech_stack": "HTML",
            "auth_creds": "",
            "notes": "TEST_ data — auto-cleanup",
        }
        r = admin_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
        if r.status_code != 200:
            pytest.skip(f"project setup failed: {r.status_code} {r.text[:160]}")
        proj = r.json()
        yield proj
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
        except Exception:
            pass

    def test_get_plan_no_objectid_in_body(self, admin_client, fresh_project):
        """The default-plan response must be valid JSON with no
        ``ObjectId(...)`` repr substring."""
        pid = fresh_project["id"]
        r = admin_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        assert r.status_code == 200, r.text[:200]
        assert "ObjectId(" not in r.text, (
            f"GET /api/projects/{pid}/plan leaked an ObjectId: {r.text[:300]}"
        )
        body = r.json()
        # Sanity — the response is a plan-shaped dict.
        assert isinstance(body, dict)
        # The serializer surfaces `id` (string), never raw `_id`.
        assert "_id" not in body or isinstance(body["_id"], str)

    def test_get_plan_with_injected_legacy_objectid(self, admin_client, fresh_project):
        """Reproduce the original failure mode: monkey-patch the
        persisted plan to carry a raw ``ObjectId`` deep in
        ``modules.groups.cases`` (as some legacy plans do), then GET
        the plan and assert the response is still clean JSON 200."""
        import asyncio
        from motor.motor_asyncio import AsyncIOMotorClient

        pid = fresh_project["id"]
        # Make sure the default plan exists by fetching once.
        r0 = admin_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        assert r0.status_code == 200

        mongo_url = os.environ.get("MONGO_URL")
        db_name = os.environ.get("DB_NAME")
        if not mongo_url or not db_name:
            pytest.skip("MONGO_URL/DB_NAME not configured")

        async def _inject():
            client = AsyncIOMotorClient(mongo_url)
            db = client[db_name]
            plan = await db.test_plans.find_one({"project_id": pid})
            assert plan, "default plan was not created on GET /plan"
            modules = plan.get("modules") or [
                {"id": "mod_x", "groups": [{"id": "grp_x", "cases": [{"id": "case_x"}]}]}
            ]
            # Inject ObjectId at module + nested case level.
            modules[0]["_legacy_oid"] = ObjectId()
            for g in modules[0].get("groups", []):
                for c in g.get("cases", []):
                    c["_legacy_oid"] = ObjectId()
            await db.test_plans.update_one(
                {"id": plan["id"]},
                {"$set": {"modules": modules}},
            )
            client.close()

        asyncio.run(_inject())

        r = admin_client.get(f"{BASE_URL}/api/projects/{pid}/plan", timeout=15)
        assert r.status_code == 200, (
            f"Bug #8 regression — /plan 500'd on a legacy ObjectId-bearing "
            f"plan: {r.status_code} {r.text[:300]}"
        )
        assert "ObjectId(" not in r.text, (
            f"Bug #8 regression — /plan response still leaks an ObjectId: "
            f"{r.text[:300]}"
        )
        body = r.json()
        # The injected legacy OIDs became strings.
        mod = body["modules"][0]
        assert isinstance(mod["_legacy_oid"], str)
        case = mod["groups"][0]["cases"][0]
        assert isinstance(case["_legacy_oid"], str)



# ---------------------------------------------------------------------------
# Phase 7.3 UX #7 — executions list status + limit filters
# ---------------------------------------------------------------------------

class TestExecutionsListFilters:
    """The new ``status`` and ``limit`` query params on
    ``GET /api/projects/{id}/executions`` power the LiveStatusPill on
    /projects/:id. Validate them as a route contract."""

    @pytest.fixture
    def fresh_project(self, admin_client):
        payload = {
            "name": "TEST_phase73_executions_filters",
            "description": "phase 7.3 test",
            "url": "https://example.com",
            "tech_stack": "HTML",
            "auth_creds": "",
            "notes": "TEST_ data",
        }
        r = admin_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=30)
        if r.status_code != 200:
            pytest.skip(f"project setup failed: {r.status_code}")
        proj = r.json()
        yield proj
        try:
            admin_client.delete(f"{BASE_URL}/api/projects/{proj['id']}", timeout=30)
        except Exception:
            pass

    def test_status_filter_returns_200_and_list(self, admin_client, fresh_project):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/executions",
            params={"status": "running", "limit": 1},
            timeout=15,
        )
        assert r.status_code == 200, r.text[:200]
        body = r.json()
        assert isinstance(body, list)
        # New project, no runs — must be empty even if other projects have
        # in-flight executions.
        assert body == []

    def test_status_csv_filter_accepted(self, admin_client, fresh_project):
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/executions",
            params={"status": "running,paused,queued", "limit": 10},
            timeout=15,
        )
        assert r.status_code == 200, r.text[:200]
        assert isinstance(r.json(), list)

    def test_limit_caps_response_size(self, admin_client, fresh_project):
        # Even ridiculous limits must not 500.
        r = admin_client.get(
            f"{BASE_URL}/api/projects/{fresh_project['id']}/executions",
            params={"limit": 9999},
            timeout=15,
        )
        assert r.status_code == 200
