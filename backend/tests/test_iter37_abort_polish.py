"""Phase C (v1.41) — Force-abort polish carry-over.

Closes the remaining edge: cases that the runner inserted but that
never made it past `status="queued"` (browser was still booting when
the abort fired) AND cases whose worker crashed with `error="Worker
crashed: …"` and zero step_results — both should end as `aborted`,
never lingering as `queued` or `failed`.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "greenlight_test_phaseC")

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
import runner.dispatcher as sched  # noqa: E402


@pytest.fixture
async def real_db():
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]
    yield db
    try:
        await client.drop_database(os.environ["DB_NAME"])
    except Exception:
        pass
    client.close()


@pytest.mark.asyncio
async def test_abort_flips_queued_AND_worker_crash_no_steps_to_aborted(real_db):
    eid = f"exec_{uuid.uuid4().hex[:8]}"

    class _StubBrowser:
        async def close(self):
            pass

    sched.ACTIVE_EXECUTIONS[eid] = {
        "browser": _StubBrowser(),
        "aborted": False,
        "tasks": set(),
        "contexts": set(),
        "parallelism": 4,
    }

    seed = [
        # 1: still queued — never picked up by a worker
        {"id": f"{eid}_q1", "execution_id": eid, "case_id": "q1", "status": "queued"},
        # 2: another queued
        {"id": f"{eid}_q2", "execution_id": eid, "case_id": "q2", "status": "queued"},
        # 3: still running mid-step
        {"id": f"{eid}_r1", "execution_id": eid, "case_id": "r1", "status": "running"},
        # 4: worker crashed before any step ran (zero step_results) — these
        # are the ones the user explicitly called out for Phase C polish.
        {
            "id": f"{eid}_wc1",
            "execution_id": eid,
            "case_id": "wc1",
            "status": "failed",
            "error": "Worker crashed: BrowserContext.new_page closed",
            "step_results": [],
        },
        # 5: worker crashed, but had run one step — keep as failed (it
        # actually ran something, the abort just hit between steps).
        {
            "id": f"{eid}_wc2",
            "execution_id": eid,
            "case_id": "wc2",
            "status": "failed",
            "error": "Worker crashed: cancelled",
            "step_results": [{"index": 0, "status": "passed"}],
        },
        # 6: failed legitimately (real selector error). MUST stay failed.
        {
            "id": f"{eid}_f1",
            "execution_id": eid,
            "case_id": "f1",
            "status": "failed",
            "error": "Selector #login not found.",
            "step_results": [{"index": 0, "status": "failed"}],
        },
    ]
    await real_db.case_runs.insert_many(seed)

    killed = await sched.force_abort_execution(real_db, eid)
    assert killed is True

    runs = await real_db.case_runs.find(
        {"execution_id": eid}, {"_id": 0}
    ).to_list(20)
    by_id = {r["case_id"]: r for r in runs}

    # Queued → aborted
    assert by_id["q1"]["status"] == "aborted"
    assert by_id["q1"]["abort_reason"] == "Force-stopped by user"
    assert by_id["q2"]["status"] == "aborted"

    # Running → aborted (Phase A behaviour, unchanged)
    assert by_id["r1"]["status"] == "aborted"

    # Worker crash with zero steps → aborted (Phase C polish)
    assert by_id["wc1"]["status"] == "aborted"
    assert by_id["wc1"]["abort_reason"] == "Force-stopped by user"

    # Worker crash with steps already executed → stay failed (defensive
    # — these ran at least one step, so the data is genuine)
    assert by_id["wc2"]["status"] == "failed"

    # Real failure with a real error → never touched
    assert by_id["f1"]["status"] == "failed"
    assert by_id["f1"]["error"] == "Selector #login not found."
