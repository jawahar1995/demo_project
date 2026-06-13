"""iter30 — Reconcile zombie case_runs after backend restart.

When the backend process dies mid-execution, `_reconcile_zombie_executions`
marks the parent execution failed on boot — but historically it left
individual case_runs stuck at "running" forever. This suite locks the
fix: both the startup reconciler AND the on-demand
`POST /api/executions/{id}/reconcile` endpoint must flip orphans to
failed and recompute the pass/fail counters.
"""
import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
import requests
from pymongo import MongoClient

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(BACKEND, ".env"))

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL") or "http://localhost:8001"
MONGO = MongoClient(os.environ["MONGO_URL"])
DB = MONGO[os.environ["DB_NAME"]]


def _now():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture
def zombie_execution():
    """Insert a failed execution with 2 orphaned running case_runs +
    1 passed case_run so the test can verify counter recomputation."""
    eid = "exec_iter30_" + uuid.uuid4().hex[:8]
    pid = "proj_iter30_" + uuid.uuid4().hex[:8]
    DB.executions.insert_one(
        {
            "id": eid,
            "project_id": pid,
            "status": "failed",
            "error": "Backend restarted during run — execution marked failed on reboot.",
            "started_at": _now(),
            "finished_at": _now(),
            "total_cases": 3,
            "completed_cases": 1,
            "passed": 1,
            "failed": 0,
            # Leftover from the crash — UI must clear these
            "current_case_id": "case_stuck1",
            "current_step_description": "clicking login",
        }
    )
    for i, (case_id, status) in enumerate(
        [("case_passed", "passed"), ("case_stuck1", "running"), ("case_stuck2", "queued")]
    ):
        DB.case_runs.insert_one(
            {
                "id": f"{eid}_{case_id}",
                "execution_id": eid,
                "case_id": case_id,
                "case_name": f"Case {i}",
                "status": status,
                "step_results": [
                    {"index": 0, "action": "navigate", "status": "passed"},
                    {"index": 1, "action": "click", "status": "running"}
                    if status == "running"
                    else {"index": 1, "action": "click", "status": "passed"},
                ],
            }
        )
    yield eid
    DB.executions.delete_one({"id": eid})
    DB.case_runs.delete_many({"execution_id": eid})


def test_reconcile_endpoint_flips_orphans_to_failed(admin_client, zombie_execution):
    eid = zombie_execution
    r = admin_client.post(f"{BASE_URL}/api/executions/{eid}/reconcile", timeout=15)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert data["reconciled_case_runs"] == 2

    # Assert case_runs flipped
    runs = list(DB.case_runs.find({"execution_id": eid}, {"_id": 0}))
    statuses = sorted(r["status"] for r in runs)
    assert statuses == ["failed", "failed", "passed"]

    # Orphan step_results must be flipped too so the replay UI doesn't
    # show a ghost step stuck at "running".
    for r in runs:
        if r["case_id"] != "case_passed":
            for s in r.get("step_results", []):
                assert s["status"] in {"passed", "failed"}

    # Parent execution counters must be recomputed
    e = DB.executions.find_one({"id": eid}, {"_id": 0})
    assert e["passed"] == 1
    assert e["failed"] == 2
    assert e["current_case_id"] is None
    assert e["current_step_description"] is None


def test_reconcile_endpoint_is_idempotent(admin_client, zombie_execution):
    eid = zombie_execution
    r1 = admin_client.post(f"{BASE_URL}/api/executions/{eid}/reconcile", timeout=15)
    r2 = admin_client.post(f"{BASE_URL}/api/executions/{eid}/reconcile", timeout=15)
    assert r1.status_code == 200
    assert r2.status_code == 200
    # Second call finds nothing to reconcile
    assert r2.json()["reconciled_case_runs"] == 0


def test_reconcile_refuses_live_execution(admin_client):
    """A live execution must not be reconciled — that would corrupt an
    in-flight run. Force the user to stop it first."""
    eid = "exec_iter30_live_" + uuid.uuid4().hex[:8]
    DB.executions.insert_one(
        {
            "id": eid,
            "project_id": "proj_live",
            "status": "running",
            "started_at": _now(),
        }
    )
    try:
        r = admin_client.post(f"{BASE_URL}/api/executions/{eid}/reconcile", timeout=15)
        assert r.status_code == 400
        assert "still live" in r.text.lower()
    finally:
        DB.executions.delete_one({"id": eid})


def test_reconcile_404_for_missing_execution(admin_client):
    r = admin_client.post(
        f"{BASE_URL}/api/executions/exec_does_not_exist/reconcile", timeout=15
    )
    assert r.status_code == 404
