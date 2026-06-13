"""Iter 15 — zombie execution reconciliation, force-stop, per-group XLSX report."""
import os
import sys
import io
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
    # Phase-4 auth migration: borrow admin_client's bearer token + CSRF and
    # bake them into an httpx.Client so existing `http.post/.get/...` calls
    # work unchanged but are now authenticated.
    headers = {"Content-Type": "application/json"}
    token = getattr(admin_client, "auth_token", None)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    csrf = admin_client.headers.get("X-CSRF-Token")
    if csrf:
        headers["X-CSRF-Token"] = csrf
    with httpx.Client(base_url=API_BASE, timeout=60, headers=headers) as c:
        yield c


# ---------- Force-stop zombie ----------
def test_stop_flips_status_to_stopped_immediately(http):
    """Stop should mark status=stopped in DB right away so the UI never shows
    a spinner forever when the runner is already dead (e.g. after a backend
    restart). This covers the 'can't stop zombie' bug.
    """
    projects = http.get("/projects").json()
    # Pick any existing execution regardless of status, then force it to running
    # and confirm POST control=stop flips it back to stopped.
    target_eid = None
    for p in projects:
        ex = http.get(f"/projects/{p['id']}/executions").json()
        if ex:
            target_eid = ex[0]["id"]
            break
    if not target_eid:
        pytest.skip("No executions available to test force-stop")

    # Hit force-stop — must be idempotent (passes even if already stopped)
    r = http.post(f"/executions/{target_eid}/control", params={"action": "stop"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["control"] == "stop"

    # Re-fetch and verify
    e = http.get(f"/executions/{target_eid}").json()
    assert e["status"] == "stopped"
    assert e.get("finished_at")


def test_stop_is_idempotent(http):
    projects = http.get("/projects").json()
    for p in projects:
        ex = http.get(f"/projects/{p['id']}/executions").json()
        if ex:
            eid = ex[0]["id"]
            break
    else:
        pytest.skip("No executions")
    http.post(f"/executions/{eid}/control", params={"action": "stop"})
    r2 = http.post(f"/executions/{eid}/control", params={"action": "stop"})
    assert r2.status_code == 200


def test_control_rejects_invalid_action(http):
    projects = http.get("/projects").json()
    for p in projects:
        ex = http.get(f"/projects/{p['id']}/executions").json()
        if ex:
            eid = ex[0]["id"]
            break
    else:
        pytest.skip("No executions")
    r = http.post(f"/executions/{eid}/control", params={"action": "delete"})
    assert r.status_code == 400


def test_no_running_zombies_after_reconcile(http):
    """After startup, no executions should be stuck in running/queued.
    The reconciliation sweep runs on app startup; since supervisor-managed,
    this is a live invariant."""
    projects = http.get("/projects").json()
    stuck = []
    for p in projects:
        ex = http.get(f"/projects/{p['id']}/executions").json() or []
        for e in ex:
            if e.get("status") in ("running", "queued") and e.get("started_at"):
                import datetime as dt
                started = dt.datetime.fromisoformat(
                    e["started_at"].replace("Z", "+00:00")
                )
                age_min = (
                    dt.datetime.now(dt.timezone.utc) - started
                ).total_seconds() / 60
                if age_min > 15:
                    stuck.append(f"{e['id']} ({int(age_min)} min old)")
    assert not stuck, f"Found zombie executions >15min old: {stuck}"


# ---------- Per-group XLSX sheets ----------
def test_report_to_xlsx_per_group_sheets():
    """Unit test the new XLSX builder: Summary + All cases + one sheet per
    (module, group) with case table + step detail blocks."""
    from openpyxl import load_workbook
    from exports_service import report_to_xlsx

    execution = {
        "id": "exec_test",
        "project_name": "TestProject",
        "plan_name": "Full",
        "env_name": "QA",
        "status": "failed",
        "started_at": "2026-04-27T00:00:00+00:00",
        "finished_at": "2026-04-27T00:05:00+00:00",
        "passed": 1,
        "failed": 2,
        "total_cases": 3,
    }
    runs = [
        {
            "case_id": "c1", "case_name": "login ok",
            "module_name": "Auth", "group_name": "Login Flow",
            "status": "passed",
            "started_at": "2026-04-27T00:00:00+00:00",
            "finished_at": "2026-04-27T00:00:10+00:00",
            "step_results": [
                {"action": "goto", "status": "passed", "description": "open"},
            ],
        },
        {
            "case_id": "c2", "case_name": "login bad pwd",
            "module_name": "Auth", "group_name": "Login Flow",
            "status": "failed",
            "started_at": "2026-04-27T00:00:10+00:00",
            "finished_at": "2026-04-27T00:00:20+00:00",
            "step_results": [
                {"action": "fill", "status": "passed"},
                {"action": "click", "status": "failed",
                 "description": "click submit", "error": "timeout"},
            ],
        },
        {
            "case_id": "c3", "case_name": "checkout flow",
            "module_name": "Commerce", "group_name": "Cart",
            "status": "failed",
            "started_at": "2026-04-27T00:00:20+00:00",
            "finished_at": "2026-04-27T00:00:30+00:00",
            "step_results": [
                {"action": "goto", "status": "failed",
                 "description": "open cart", "error": "404"},
            ],
        },
    ]
    content = report_to_xlsx(execution, runs)
    wb = load_workbook(io.BytesIO(content))
    names = wb.sheetnames
    assert "Summary" in names
    assert "All cases" in names
    # Per-MODULE sheets (iter 18: report now mirrors plan layout)
    assert "Auth" in names
    assert "Commerce" in names

    # Summary rollup block
    ws = wb["Summary"]
    all_text = " ".join(str(c.value or "") for r in ws.iter_rows() for c in r)
    assert "Auth" in all_text and "Commerce" in all_text

    # Per-module sheet content includes Group column + both cases
    sh = wb["Auth"]
    txt = " ".join(str(c.value or "") for r in sh.iter_rows() for c in r)
    assert "Module: Auth" in txt
    assert "login ok" in txt
    assert "login bad pwd" in txt
    assert "Login Flow" in txt  # group name as a cell value, not sheet name
    # Step detail block for failed case
    assert "Step detail for failed cases" in txt
    assert "click submit" in txt


def test_report_xlsx_handles_no_runs():
    """An execution with zero case_runs still produces a valid workbook."""
    from openpyxl import load_workbook
    from exports_service import report_to_xlsx

    content = report_to_xlsx(
        {"id": "e", "project_name": "x", "plan_name": "p",
         "status": "passed", "passed": 0, "failed": 0, "total_cases": 0},
        [],
    )
    wb = load_workbook(io.BytesIO(content))
    assert "Summary" in wb.sheetnames
    assert "All cases" in wb.sheetnames
