"""iter27 — Surface execution-level failure reason in the API response.

When the runner crashes BEFORE any case can run, the runner stores a
top-level `error`, `auth_error`, or `abort_reason` on the execution doc.
The GET /executions/{id} endpoint MUST return those fields so the UI can
explain *why* an execution failed instead of showing a silent badge.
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

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL") or os.environ.get(
    "BACKEND_URL"
) or "http://localhost:8001"

MONGO = MongoClient(os.environ["MONGO_URL"])
DB = MONGO[os.environ["DB_NAME"]]


def _now():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture
def crashed_exec():
    """Insert a fake execution that mimics a runner-level crash, then yield
    the id so the test can fetch it via the API. Cleaned up afterwards."""
    eid = "exec_iter27_" + uuid.uuid4().hex[:8]
    pid = "proj_iter27_" + uuid.uuid4().hex[:8]
    DB.executions.insert_one(
        {
            "id": eid,
            "project_id": pid,
            "status": "failed",
            "error": "Browser crashed: net::ERR_CONNECTION_REFUSED at https://example.test",
            "started_at": _now(),
            "finished_at": _now(),
            "total_cases": 3,
            "completed_cases": 0,
            "passed": 0,
            "failed": 0,
        }
    )
    yield eid
    DB.executions.delete_one({"id": eid})
    DB.case_runs.delete_many({"execution_id": eid})


@pytest.fixture
def auth_failed_exec():
    eid = "exec_iter27a_" + uuid.uuid4().hex[:8]
    pid = "proj_iter27a_" + uuid.uuid4().hex[:8]
    DB.executions.insert_one(
        {
            "id": eid,
            "project_id": pid,
            "status": "failed",
            "auth_error": "Authentication failed before run",
            "started_at": _now(),
            "finished_at": _now(),
            "total_cases": 5,
            "completed_cases": 0,
            "passed": 0,
            "failed": 0,
        }
    )
    yield eid
    DB.executions.delete_one({"id": eid})


def test_get_execution_returns_runner_error_field(admin_client, crashed_exec):
    r = admin_client.get(f"{BASE_URL}/api/executions/{crashed_exec}", timeout=10)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["id"] == crashed_exec
    assert data["status"] == "failed"
    # The contract: the top-level `error` field must travel through to the
    # client so the banner can render it.
    assert (
        "error" in data and data["error"]
    ), f"`error` missing from API response — UI banner will be silent. Got keys: {sorted(data.keys())}"
    assert "ERR_CONNECTION_REFUSED" in data["error"]
    assert isinstance(data.get("case_runs"), list)


def test_get_execution_returns_auth_error_field(admin_client, auth_failed_exec):
    r = admin_client.get(f"{BASE_URL}/api/executions/{auth_failed_exec}", timeout=10)
    assert r.status_code == 200, r.text
    data = r.json()
    # The auth-failed branch is critical: this is the path the production
    # exec_238bdf53f6cd hit. UI banner relies on this exact field name.
    assert (
        "auth_error" in data and data["auth_error"]
    ), "auth_error missing — banner will fall back to silent failed badge."
