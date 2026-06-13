"""Phase F-1 — Chrome extension recording lifecycle tests.

Five tests as specified in the brief:
  1. JWT issuance (`/api/auth/issue-extension-token`) + acceptance
     by the auth middleware on a follow-up extension call.
  2. Recording lifecycle: create → append → finalize → resulting
     case appears inside the target plan.
  3. Selector tuple derivation from a sample DOM-shaped event (pure
     unit test, no HTTP).
  4. Password masking — raw plaintext NEVER persisted, even when the
     extension forgets to set `masked: true`.
  5. 5-event session converts to a 5-step case with the documented
     step shape (action / selector / value / description / index).

Tests 1 / 2 / 4 hit the live FastAPI server at localhost:8001 (same
pattern as `test_iter38_phaseD_webhooks_http.py`) so we exercise the
real middleware + JWT decode + Motor on the right loop. Tests 3 / 5
are pure converter unit tests.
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

from extension.converter import convert_recording_to_case  # noqa: E402
from auth import hash_password  # noqa: E402

BASE = "http://localhost:8001"
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


# ---------------------------------------------------------------- fixtures


@pytest.fixture
async def db():
    client = AsyncIOMotorClient(MONGO_URL)
    yield client[DB_NAME]
    client.close()


@pytest.fixture
async def fresh_user(db):
    """Register a brand-new user via /api/auth/register so we get a
    real session JWT we can use to issue an extension token. Cleans up
    the row at the end."""
    email = f"recorder+{uuid.uuid4().hex[:8]}@example.com"
    pwd = "TestPwd!2026"
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/register",
            json={"email": email, "password": pwd, "name": "Recorder"},
        )
        if r.status_code == 409:
            r = await c.post(
                "/api/auth/login", json={"email": email, "password": pwd}
            )
        assert r.status_code == 200, r.text
        body = r.json()
    user = body["user"]
    user["session_token"] = body["token"]
    yield user
    await db.users.delete_one({"id": user["id"]})


@pytest.fixture
async def project_with_plan(db, fresh_user):
    proj_id = "proj_f1_" + uuid.uuid4().hex[:8]
    plan_id = "plan_f1_" + uuid.uuid4().hex[:8]
    await db.projects.insert_one(
        {
            "id": proj_id,
            "name": "F-1 test project",
            "url": "https://the-internet.herokuapp.com",
            "active_plan_id": plan_id,
            "user_id": fresh_user["id"],
            "browser_engine": "chromium",
            "parallelism": 1,
            "created_at": "2026-05-08T00:00:00+00:00",
        }
    )
    await db.test_plans.insert_one(
        {
            "id": plan_id,
            "project_id": proj_id,
            "name": "Default",
            "modules": [],
            "ai_generated": False,
            "created_at": "2026-05-08T00:00:00+00:00",
            "updated_at": "2026-05-08T00:00:00+00:00",
        }
    )
    yield {"project_id": proj_id, "plan_id": plan_id}
    await db.projects.delete_one({"id": proj_id})
    await db.test_plans.delete_one({"id": plan_id})
    await db.recordings.delete_many({"project_id": proj_id})


# ---------------------------------------------------------------- 1. JWT issuance


async def test_jwt_issuance_and_acceptance(fresh_user):
    """Issue an extension JWT for a real user, then use it to hit a
    real extension endpoint and confirm the middleware accepts it."""
    session_tok = fresh_user["session_token"]
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/issue-extension-token",
            headers={"Authorization": f"Bearer {session_tok}"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert "extension_token" in body and body["extension_token"]
        assert "expires_at" in body and body["expires_at"]

        ext_tok = body["extension_token"]

        # The `extension: True` claim must be set.
        import jwt as _jwt
        secret = os.environ.get("JWT_SECRET")
        assert secret, "JWT_SECRET not set in backend .env"
        payload = _jwt.decode(ext_tok, secret, algorithms=["HS256"])
        assert payload.get("extension") is True
        assert payload.get("sub") == fresh_user["id"]

        # The token must work as auth for an extension route.
        # We don't have a recording yet so we expect 404 — but NOT 401,
        # which is what the middleware would return if it rejected the
        # token.
        r2 = await c.get(
            "/api/extension/recordings/rec_does_not_exist",
            headers={"Authorization": f"Bearer {ext_tok}"},
        )
        assert r2.status_code == 404, r2.text
        assert "Not authenticated" not in r2.text


# ---------------------------------------------------------------- 2. Lifecycle


async def test_recording_lifecycle_create_append_finalize_appears_in_plan(
    db, fresh_user, project_with_plan
):
    proj_id = project_with_plan["project_id"]
    plan_id = project_with_plan["plan_id"]
    session_tok = fresh_user["session_token"]
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        # Issue an extension token
        r = await c.post(
            "/api/auth/issue-extension-token",
            headers={"Authorization": f"Bearer {session_tok}"},
        )
        ext_tok = r.json()["extension_token"]
        ext_h = {"Authorization": f"Bearer {ext_tok}"}

        # Create
        r = await c.post(
            "/api/extension/recordings",
            json={"project_id": proj_id, "plan_id": plan_id, "name": "the-internet login"},
            headers=ext_h,
        )
        assert r.status_code == 200, r.text
        rec_id = r.json()["recording_id"]
        assert rec_id.startswith("rec_")
        assert r.json()["plan_id"] == plan_id

        # Append (5 events — same as the smoke recipe)
        events = [
            {
                "type": "navigate",
                "ts": 1.0,
                "url": "https://the-internet.herokuapp.com/login",
            },
            {
                "type": "input",
                "ts": 2.0,
                "url": "https://the-internet.herokuapp.com/login",
                "selectors": {"css": "#username", "aria_label": "Username"},
                "value": "tomsmith",
                "tag": "input",
                "input_type": "text",
            },
            {
                "type": "input",
                "ts": 3.0,
                "url": "https://the-internet.herokuapp.com/login",
                "selectors": {"css": "#password", "aria_label": "Password"},
                "value": "<masked>",
                "masked": True,
                "tag": "input",
                "input_type": "password",
            },
            {
                "type": "click",
                "ts": 4.0,
                "url": "https://the-internet.herokuapp.com/login",
                "selectors": {
                    "role": {"role": "button", "name": "Login"},
                    "css": "button[type='submit']",
                },
                "tag": "button",
            },
            {
                "type": "assert_url",
                "ts": 5.5,
                "url": "https://the-internet.herokuapp.com/secure",
                "expected": "/secure",
                "op": "contains",
            },
        ]
        r = await c.post(
            f"/api/extension/recordings/{rec_id}/events",
            json={"events": events},
            headers=ext_h,
        )
        assert r.status_code == 200, r.text
        assert r.json()["appended"] == 5
        assert r.json()["total_events"] == 5

        # Finalize
        r = await c.post(
            f"/api/extension/recordings/{rec_id}/finalize",
            json={"case_name": "Login flow"},
            headers=ext_h,
        )
        assert r.status_code == 200, r.text
        fin = r.json()
        assert fin["ok"] is True
        case_id = fin["case_id"]
        assert case_id.startswith("case_")
        assert fin["plan_id"] == plan_id
        assert fin["step_count"] == 5

    # Confirm the case actually landed in the plan
    plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
    all_case_ids = [
        c.get("id")
        for m in (plan or {}).get("modules", [])
        for g in m.get("groups", [])
        for c in g.get("cases", [])
    ]
    assert case_id in all_case_ids, f"Recorded case_id {case_id} not found in plan modules"

    # ttl_at must have been removed (so finalized recordings persist)
    rec_doc = await db.recordings.find_one({"id": rec_id})
    assert rec_doc is not None
    assert "ttl_at" not in rec_doc, "ttl_at should be unset after finalize"
    assert rec_doc.get("status") == "finalized"


# ---------------------------------------------------------------- 3. Selector derivation


def test_selector_tuple_derivation_from_sample_dom():
    """Pure unit test — feed the converter synthetic DOM-shaped events
    and confirm priority order: role+name > aria-label > test_id >
    text > css."""
    rec = {
        "events": [
            {
                "type": "click",
                "ts": 1.0,
                "selectors": {
                    "role": {"role": "button", "name": "Sign in"},
                    "aria_label": "Sign in button",
                    "test_id": "login-submit",
                    "text": "Sign in",
                    "css": "form > button.btn-primary",
                },
                "tag": "button",
            },
            {
                "type": "click",
                "ts": 2.0,
                "selectors": {
                    "aria_label": "Close dialog",
                    "test_id": "close-modal",
                    "css": "div.modal > button",
                },
                "tag": "button",
            },
            {
                "type": "input",
                "ts": 3.0,
                "selectors": {
                    "test_id": "email-field",
                    "text": "Email",
                    "css": "form > input[name='email']",
                },
                "value": "qa@x.test",
                "tag": "input",
                "input_type": "email",
            },
            {
                "type": "click",
                "ts": 4.0,
                "selectors": {"css": "div.legacy > a"},
                "tag": "a",
            },
        ],
    }
    case = convert_recording_to_case(rec, case_name="selector test")
    steps = case["steps"]
    assert len(steps) == 4
    assert steps[0]["selector"] == "role=button[name='Sign in']"
    assert steps[1]["selector"] == "aria-label=Close dialog"
    assert steps[2]["selector"] == "test-id=email-field"
    assert steps[3]["selector"] == "div.legacy > a"
    for s in steps:
        if "fallback_selectors" in s:
            assert s["selector"] not in s["fallback_selectors"]


# ---------------------------------------------------------------- 4. Password masking


async def test_password_masking_raw_plaintext_never_persisted(
    db, fresh_user, project_with_plan
):
    """Even if the extension forgets to set `masked: true` on a
    password input, the backend's defensive masking layer MUST
    rewrite the value to "<masked>" before persistence."""
    proj_id = project_with_plan["project_id"]
    plan_id = project_with_plan["plan_id"]
    session_tok = fresh_user["session_token"]

    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/issue-extension-token",
            headers={"Authorization": f"Bearer {session_tok}"},
        )
        ext_tok = r.json()["extension_token"]
        ext_h = {"Authorization": f"Bearer {ext_tok}"}

        r = await c.post(
            "/api/extension/recordings",
            json={"project_id": proj_id, "plan_id": plan_id},
            headers=ext_h,
        )
        rec_id = r.json()["recording_id"]

        # Misbehaving extension — forgets `masked: true` AND sends plaintext.
        SECRET = "SuperSecretPassword!ZZ123"
        naive = [
            {
                "type": "input",
                "ts": 1.0,
                "selectors": {"css": "#password", "aria_label": "Password"},
                "value": SECRET,
                "tag": "input",
                "input_type": "password",
            },
        ]
        r = await c.post(
            f"/api/extension/recordings/{rec_id}/events",
            json={"events": naive},
            headers=ext_h,
        )
        assert r.status_code == 200

        # GET must redact too
        r2 = await c.get(f"/api/extension/recordings/{rec_id}", headers=ext_h)
        assert r2.status_code == 200
        assert SECRET not in r2.text, "Plaintext password leaked in GET response!"

    # Read raw Mongo doc — secret must not exist anywhere in it.
    rec_doc = await db.recordings.find_one({"id": rec_id}, {"_id": 0})
    assert rec_doc is not None
    assert SECRET not in str(rec_doc), (
        "Plaintext password leaked into the recording document!"
    )
    ev = rec_doc["events"][0]
    assert ev.get("value") == "<masked>"
    assert ev.get("masked") is True


# ---------------------------------------------------------------- 5. Step shape


def test_5_event_session_converts_to_5_step_case_with_documented_shape():
    """Documented step shape:
        - action: navigate | click | fill | select | assert_text |
                  assert_visible | assert_url
        - selector: present for everything except navigate / assert_url
        - value: present for fill / select (masked → "<masked>")
        - description: human-readable string
        - index: 0-based monotonic
    """
    rec = {
        "events": [
            {"type": "navigate", "ts": 1.0, "url": "https://the-internet.herokuapp.com/login"},
            {
                "type": "input",
                "ts": 2.0,
                "selectors": {"css": "#username"},
                "value": "tomsmith",
                "tag": "input",
                "input_type": "text",
            },
            {
                "type": "input",
                "ts": 3.0,
                "selectors": {"css": "#password"},
                "value": "<masked>",
                "masked": True,
                "tag": "input",
                "input_type": "password",
            },
            {
                "type": "click",
                "ts": 4.0,
                "selectors": {"role": {"role": "button", "name": "Login"}},
                "tag": "button",
            },
            {
                "type": "assert_url",
                "ts": 5.0,
                "url": "https://the-internet.herokuapp.com/secure",
                "expected": "/secure",
                "op": "contains",
            },
        ],
    }
    case = convert_recording_to_case(rec, case_name="Login")
    steps = case["steps"]
    assert len(steps) == 5

    actions = [s["action"] for s in steps]
    assert actions == ["navigate", "fill", "fill", "click", "assert_url"]

    assert [s["index"] for s in steps] == [0, 1, 2, 3, 4]
    assert all(isinstance(s.get("description"), str) and s["description"] for s in steps)

    assert "url" in steps[0]
    assert steps[1]["selector"] == "#username"
    assert steps[2]["selector"] == "#password"
    assert steps[3]["selector"].startswith("role=button")
    assert steps[2]["value"] == "<masked>"
    assert steps[2]["masked"] is True
    assert steps[1]["value"] == "tomsmith"
    assert steps[4]["expected_url_pattern"] == "/secure"
    assert steps[4]["op"] == "contains"

    assert case["name"] == "Login"
    assert case["tags"] == ["recorded"]
    assert case["metadata"]["source"] == "extension_recording"
    assert case["metadata"]["raw_event_count"] == 5
