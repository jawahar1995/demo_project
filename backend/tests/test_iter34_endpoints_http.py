"""iter34 — HTTP-level coverage for /suggest-captures and /apply-capture-suggestions.

Hits the live FastAPI server (supervisor on :8001) end-to-end:
seeds a project + plan with an obvious capture opportunity, calls
suggest-captures (heuristic-only mode), applies the suggestion, and
verifies the persisted plan now has the capture step + shared_var.
"""
import os
import sys
import asyncio
import httpx
import pytest
from datetime import datetime, timezone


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

BASE = "http://localhost:8001"
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _seed_plan_doc(plan_id, project_id):
    return {
        "id": plan_id,
        "project_id": project_id,
        "name": "iter34 e2e",
        "shared_vars": {},
        "modules": [{
            "id": "mod_a", "name": "Buy",
            "groups": [{
                "id": "grp_a", "name": "Flow",
                "cases": [
                    {"id": "case_checkout", "name": "Checkout",
                     "steps": [
                         {"action": "navigate", "url": "https://x.test/checkout?id=98765"},
                         {"action": "click", "selector": "button#pay"},
                     ]},
                    {"id": "case_confirm", "name": "Confirmation",
                     "steps": [
                         {"action": "navigate", "url": "https://x.test/orders/98765"},
                         {"action": "assert_text", "text": "Order 98765"},
                     ]},
                ],
            }],
        }],
        "created_at": _now(),
        "updated_at": _now(),
    }


@pytest.fixture(scope="module")
def seeded_plan():
    async def _seed():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        proj_id = "proj_iter34http"
        plan_id = "plan_iter34http"
        await db.projects.insert_one({"id": proj_id, "name": "iter34 http", "url": "https://x.test", "created_at": _now()})
        await db.test_plans.insert_one(_seed_plan_doc(plan_id, proj_id))
        client.close()
        return proj_id, plan_id

    async def _cleanup(proj_id, plan_id):
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        await db.projects.delete_one({"id": proj_id})
        await db.test_plans.delete_one({"id": plan_id})
        client.close()

    proj_id, plan_id = asyncio.run(_seed())
    yield proj_id, plan_id
    asyncio.run(_cleanup(proj_id, plan_id))


def test_suggest_captures_heuristic_only(seeded_plan):
    _proj_id, plan_id = seeded_plan
    with httpx.Client(base_url=BASE, timeout=15) as c:
        r = c.post(f"/api/plans/{plan_id}/suggest-captures", params={"use_ai": False})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["via"] == "heuristic"
        assert data["count"] >= 1
        s = data["suggestions"][0]
        for k in ("id", "producer_case_id", "consumer_case_id", "var_name",
                  "source", "params", "consumer_replacement", "confidence",
                  "rationale", "via"):
            assert k in s, f"missing key {k}"
        assert s["producer_case_id"] == "case_checkout"
        assert s["consumer_case_id"] == "case_confirm"
        assert "{{shared." in s["consumer_replacement"]["to"]


def test_apply_capture_suggestions_e2e(seeded_plan):
    _proj_id, plan_id = seeded_plan
    with httpx.Client(base_url=BASE, timeout=15) as c:
        r = c.post(f"/api/plans/{plan_id}/suggest-captures", params={"use_ai": False})
        assert r.status_code == 200
        s = r.json()["suggestions"][0]

        r2 = c.post(f"/api/plans/{plan_id}/apply-capture-suggestions",
                    json={"suggestions": [s]})
        assert r2.status_code == 200, r2.text
        body = r2.json()
        assert body["applied"] == 1

        # Re-fetch persisted plan, verify mutations
        r3 = c.get(f"/api/plans/{plan_id}")
        assert r3.status_code == 200
        plan = r3.json()
        assert s["var_name"] in plan["shared_vars"]
        assert plan["shared_vars"][s["var_name"]]["source"] == "runtime"
        cases = {cc["id"]: cc for m in plan["modules"]
                 for g in m["groups"] for cc in g["cases"]}
        prod = cases["case_checkout"]
        cons = cases["case_confirm"]
        cap_steps = [st for st in prod["steps"] if st.get("action") == "capture"]
        assert len(cap_steps) == 1
        assert s["var_name"] in prod.get("produces", [])
        assert s["var_name"] in cons.get("consumes", [])
        assert "case_checkout" in cons.get("depends_on", [])

        # Idempotent: applying again should NOT add a second capture step
        r4 = c.post(f"/api/plans/{plan_id}/apply-capture-suggestions",
                    json={"suggestions": [s]})
        assert r4.status_code == 200
        plan2 = c.get(f"/api/plans/{plan_id}").json()
        cases2 = {cc["id"]: cc for m in plan2["modules"]
                  for g in m["groups"] for cc in g["cases"]}
        cap2 = [st for st in cases2["case_checkout"]["steps"] if st.get("action") == "capture"]
        assert len(cap2) == 1, "apply should be idempotent"


def test_suggest_captures_404_on_missing_plan():
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/plans/plan_does_not_exist_iter34/suggest-captures",
                   params={"use_ai": False})
        assert r.status_code == 404
