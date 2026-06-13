"""Iter 16 — Force-abort (hard kill Playwright browser mid-step)."""
import asyncio
import os
import sys
import pytest
import httpx
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

API_BASE = os.environ.get(
    "FRONTEND_PUBLIC_URL", "https://semantic-testing.preview.emergentagent.com"
).rstrip("/") + "/api"


@pytest.fixture(scope="module")
def http(admin_client):
    # Phase-4 auth migration.
    headers = {"Content-Type": "application/json"}
    token = getattr(admin_client, "auth_token", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with httpx.Client(base_url=API_BASE, timeout=60, headers=headers) as c:
        yield c


# ---------- API contract ----------
def _any_exec_id(http):
    for p in http.get("/projects").json():
        ex = http.get(f"/projects/{p['id']}/executions").json() or []
        if ex:
            return ex[0]["id"]
    pytest.skip("no executions")


def test_stop_accepts_force_param(http):
    eid = _any_exec_id(http)
    r = http.post(
        f"/executions/{eid}/control", params={"action": "stop", "force": "true"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["force"] is True
    # `killed` is False when there's no live runner (the common case for
    # post-hoc force-abort requests in tests). True only when we actually
    # closed a live Playwright browser.
    assert "killed" in body


def test_stop_force_on_already_stopped_is_ok(http):
    eid = _any_exec_id(http)
    # First stop (force)
    http.post(
        f"/executions/{eid}/control", params={"action": "stop", "force": "true"}
    )
    # Second stop (force) — idempotent
    r = http.post(
        f"/executions/{eid}/control", params={"action": "stop", "force": "true"}
    )
    assert r.status_code == 200


def test_stop_force_sets_abort_reason(http):
    eid = _any_exec_id(http)
    http.post(
        f"/executions/{eid}/control", params={"action": "stop", "force": "true"}
    )
    e = http.get(f"/executions/{eid}").json()
    assert e["status"] == "stopped"
    # abort_reason is only set when force=true
    assert e.get("abort_reason") == "Force-stopped by user"


# ---------- Runtime behavior (unit, in-process) ----------
def test_force_abort_no_op_when_no_live_runner():
    """When no browser is registered for this execution, force_abort returns
    False and doesn't crash."""
    from test_runner import force_abort_execution

    class FakeDB:
        class _Coll:
            async def update_many(self, *a, **kw):
                return None
        case_runs = _Coll()

    ok = asyncio.get_event_loop().run_until_complete(
        force_abort_execution(FakeDB(), "exec_does_not_exist")
    )
    assert ok is False


def test_force_abort_closes_browser_and_aborts_running_case():
    """When a browser IS registered, force_abort closes it and updates
    running case_runs to status=aborted."""
    from test_runner import ACTIVE_EXECUTIONS, force_abort_execution

    class FakeBrowser:
        closed = False
        async def close(self):
            self.closed = True

    updates = []

    class FakeCaseRuns:
        async def update_many(self, filt, update):
            updates.append((filt, update))

    class FakeDB:
        case_runs = FakeCaseRuns()

    eid = "exec_force_test"
    fb = FakeBrowser()
    ACTIVE_EXECUTIONS[eid] = {"browser": fb, "aborted": False}

    ok = asyncio.new_event_loop().run_until_complete(
        force_abort_execution(FakeDB(), eid)
    )
    assert ok is True
    assert fb.closed is True
    assert ACTIVE_EXECUTIONS[eid]["aborted"] is True
    assert updates, "case_runs.update_many was not called"
    filt, update = updates[0]
    assert filt == {"execution_id": eid, "status": "running"}
    set_part = update["$set"]
    assert set_part["status"] == "aborted"
    assert set_part["abort_reason"] == "Force-stopped by user"

    # cleanup registry
    ACTIVE_EXECUTIONS.pop(eid, None)
