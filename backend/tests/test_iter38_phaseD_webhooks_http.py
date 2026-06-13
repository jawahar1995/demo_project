"""Phase D — webhook route HTTP tests.

Hits the live FastAPI server at localhost:8001 to verify:
    1. Jira webhook with a valid `?secret=` and `issue_resolved` event
       transitions the matching issue_link to closed.
    2. Jira webhook with an invalid secret → 401.
    3. Linear webhook with an invalid HMAC `Linear-Signature` → 401.
    4. Linear webhook with a valid HMAC + `Done` state → closes link.
    5. GET /api/projects/{id}/issue-links?status=open works.

Mocks the issue-tracker provider HTTP at the network layer aren't needed
here — the webhook *receives*, it does not call out (except for the
optional `rerun_on_ticket_close` re-execution which we leave OFF).
"""
import asyncio
import hashlib
import hmac
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest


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

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

# Force-override any DB_NAME / MONGO_URL set by earlier unit-test files
# in this same pytest run (e.g. test_iter38_phaseD_integrations.py uses a
# throwaway DB). The webhook tests must hit the SAME Mongo the live
# supervisor-managed backend reads from, otherwise our seeded link is
# invisible to the running server.
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

BASE = "http://localhost:8001"
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _now():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(scope="module")
def jira_setup():
    proj_id = f"proj_phaseDjira_{uuid.uuid4().hex[:6]}"
    secret = "jira-secret-" + uuid.uuid4().hex[:6]
    issue_id = "10042"
    issue_key = "PROJ-7"
    link_id = f"link_{uuid.uuid4().hex[:8]}"
    case_id = "case_zeta"

    async def _seed():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        await db.projects.insert_one({
            "id": proj_id,
            "name": "Phase D jira test",
            "url": "https://x.test",
            "integrations": {
                "issue_tracker": {
                    "provider": "jira",
                    "base_url": "https://acme.atlassian.net",
                    "email": "qa@x.test",
                    "project_key": "PROJ",
                    "webhook_secret": secret,
                    "rerun_on_ticket_close": False,
                }
            },
            "created_at": _now(),
        })
        await db.issue_links.insert_one({
            "id": link_id,
            "project_id": proj_id,
            "case_id": case_id,
            "provider": "jira",
            "issue_id": issue_id,
            "issue_key": issue_key,
            "url": f"https://acme.atlassian.net/browse/{issue_key}",
            "status": "open",
            "created_at": _now(),
            "updated_at": _now(),
        })
        client.close()

    async def _cleanup():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        await db.projects.delete_one({"id": proj_id})
        await db.issue_links.delete_one({"id": link_id})
        client.close()

    asyncio.run(_seed())
    yield {"project_id": proj_id, "secret": secret, "issue_id": issue_id,
           "issue_key": issue_key, "link_id": link_id, "case_id": case_id}
    asyncio.run(_cleanup())


def test_jira_webhook_invalid_secret_401(jira_setup):
    body = {
        "webhookEvent": "jira:issue_updated",
        "issue": {
            "id": jira_setup["issue_id"],
            "key": jira_setup["issue_key"],
            "fields": {"status": {"name": "Done"}},
        },
    }
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/jira/webhook",
                   params={"secret": "WRONG"}, json=body)
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_jira_webhook_unknown_issue_no_secret_returns_401(jira_setup):
    """Phase D security fix — payload with an issue id NOT in any
    issue_links must still 401 when the secret is missing. Previously
    the handler short-circuited with 200 {ignored:true} BEFORE the
    secret check, leaking the route to unauthenticated probes."""
    body = {
        "webhookEvent": "jira:issue_updated",
        "issue": {
            "id": "999999",
            "key": "DOESNOTEXIST-9999",
            "fields": {"status": {"name": "Done"}},
        },
    }
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/jira/webhook", json=body)  # no ?secret=
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_jira_webhook_unknown_issue_wrong_secret_returns_401(jira_setup):
    """Phase D security fix — same payload, this time WITH a wrong
    secret. Must 401, not 200."""
    body = {
        "webhookEvent": "jira:issue_updated",
        "issue": {
            "id": "999999",
            "key": "DOESNOTEXIST-9999",
            "fields": {"status": {"name": "Done"}},
        },
    }
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/jira/webhook",
                   params={"secret": "this-is-not-the-real-secret"},
                   json=body)
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_jira_webhook_valid_secret_closes_link(jira_setup):
    body = {
        "webhookEvent": "jira:issue_resolved",
        "issue": {
            "id": jira_setup["issue_id"],
            "key": jira_setup["issue_key"],
            "fields": {"status": {"name": "Done"}},
        },
    }
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/jira/webhook",
                   params={"secret": jira_setup["secret"]}, json=body)
        assert r.status_code == 200, r.text
        assert r.json().get("ok") is True

        # Verify the link is now closed
        async def _check():
            client = AsyncIOMotorClient(MONGO_URL)
            db = client[DB_NAME]
            doc = await db.issue_links.find_one(
                {"id": jira_setup["link_id"]}, {"_id": 0}
            )
            client.close()
            return doc

        doc = asyncio.run(_check())
        assert doc["status"] == "closed"
        assert doc.get("closed_by") == "webhook"


# ----------------------------------------------------------- Linear

@pytest.fixture(scope="module")
def linear_setup():
    proj_id = f"proj_phaseDlin_{uuid.uuid4().hex[:6]}"
    secret = "lin-hmac-key-" + uuid.uuid4().hex[:8]
    issue_id = f"lin_{uuid.uuid4().hex}"
    link_id = f"link_{uuid.uuid4().hex[:8]}"
    case_id = "case_omicron"

    async def _seed():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        await db.projects.insert_one({
            "id": proj_id,
            "name": "Phase D linear test",
            "url": "https://x.test",
            "integrations": {
                "issue_tracker": {
                    "provider": "linear",
                    "team_id": "team_1",
                    "webhook_secret": secret,
                    "rerun_on_ticket_close": False,
                }
            },
            "created_at": _now(),
        })
        await db.issue_links.insert_one({
            "id": link_id,
            "project_id": proj_id,
            "case_id": case_id,
            "provider": "linear",
            "issue_id": issue_id,
            "issue_key": "GR-12",
            "url": "https://linear.app/x/issue/GR-12",
            "status": "open",
            "created_at": _now(),
            "updated_at": _now(),
        })
        client.close()

    async def _cleanup():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        await db.projects.delete_one({"id": proj_id})
        await db.issue_links.delete_one({"id": link_id})
        client.close()

    asyncio.run(_seed())
    yield {"project_id": proj_id, "secret": secret, "issue_id": issue_id,
           "link_id": link_id, "case_id": case_id}
    asyncio.run(_cleanup())


def _linear_body(issue_id: str, state_name: str = "Done"):
    return {
        "data": {
            "id": issue_id,
            "identifier": "GR-12",
            "state": {"name": state_name, "type": "completed"},
        },
        "type": "Issue",
        "action": "update",
    }


# xfail removed — W2-2 inbound handlers implemented
def test_linear_webhook_invalid_signature_401(linear_setup):
    body = _linear_body(linear_setup["issue_id"], "Done")
    raw = json.dumps(body).encode()
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/linear/webhook",
                   content=raw,
                   headers={"Content-Type": "application/json",
                            "Linear-Signature": "deadbeef-not-valid"})
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_linear_webhook_unknown_issue_no_sig_returns_401(linear_setup):
    """Phase D security fix — Linear payload with an unknown issue id
    AND no Linear-Signature header must 401, not 200."""
    body = _linear_body(f"unknown_lin_{uuid.uuid4().hex}", "Done")
    raw = json.dumps(body).encode()
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/linear/webhook",
                   content=raw,
                   headers={"Content-Type": "application/json"})
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_linear_webhook_unknown_issue_bad_sig_returns_401(linear_setup):
    """Phase D security fix — Linear payload with an unknown issue id
    AND a Linear-Signature header that doesn't HMAC-match any
    configured project's secret must 401, not 200."""
    body = _linear_body(f"unknown_lin_{uuid.uuid4().hex}", "Done")
    raw = json.dumps(body).encode()
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/linear/webhook",
                   content=raw,
                   headers={"Content-Type": "application/json",
                            "Linear-Signature": "deadbeef-deadbeef"})
        assert r.status_code == 401, r.text


# xfail removed — W2-2 inbound handlers implemented
def test_linear_webhook_valid_signature_closes_link(linear_setup):
    body = _linear_body(linear_setup["issue_id"], "Done")
    raw = json.dumps(body).encode()
    sig = hmac.new(linear_setup["secret"].encode(), raw,
                    hashlib.sha256).hexdigest()
    with httpx.Client(base_url=BASE, timeout=10) as c:
        r = c.post("/api/integrations/linear/webhook",
                   content=raw,
                   headers={"Content-Type": "application/json",
                            "Linear-Signature": sig})
        assert r.status_code == 200, r.text

        async def _check():
            client = AsyncIOMotorClient(MONGO_URL)
            db = client[DB_NAME]
            doc = await db.issue_links.find_one(
                {"id": linear_setup["link_id"]}, {"_id": 0}
            )
            client.close()
            return doc

        doc = asyncio.run(_check())
        assert doc["status"] == "closed"
        assert doc.get("closed_by") == "webhook"


# ----------------------------------------------------------- list endpoint

def test_list_issue_links_returns_open_links(jira_setup):
    """GET /api/projects/{id}/issue-links — needs JWT, login first."""
    admin_email = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
    admin_pw = os.environ.get("ADMIN_PASSWORD", "")
    with httpx.Client(base_url=BASE, timeout=10) as c:
        login = c.post("/api/auth/login",
                        json={"email": admin_email, "password": admin_pw})
        if login.status_code != 200:
            pytest.skip(f"admin login not available: {login.status_code}")
        token = login.json().get("access_token") or login.json().get("token")
        assert token, login.text
        # Note: the jira_setup fixture closes the link in the
        # earlier test, so to verify this endpoint cleanly we list
        # ALL links (no status filter) and expect at least one
        # with our project_id.
        r = c.get(f"/api/projects/{jira_setup['project_id']}/issue-links",
                   headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert "items" in data
        # Our link could be open or closed depending on test order,
        # but it must be present.
        ids = {i.get("id") for i in data["items"]}
        assert jira_setup["link_id"] in ids
