"""Phase B unit tests — event bus + SSE event publishing + force-abort polish.

Uses a real local Mongo (the container has it running on 27017) so we
don't have to fake `insert_many` / `$or` / `find().sort().limit()`. Each
test isolates its data via a unique execution_id.
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "greenlight_test_phaseB")

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
import runner.events as ev_mod  # noqa: E402
import runner.dispatcher as sched  # noqa: E402


@pytest.fixture
async def real_db():
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]
    yield db
    # Clean up the test DB so successive runs are isolated.
    try:
        await client.drop_database(os.environ["DB_NAME"])
    except Exception:
        pass
    client.close()


# ---------------------------------------------------------------- event bus

@pytest.mark.asyncio
async def test_event_bus_assigns_monotonic_seq_per_execution():
    bus = ev_mod.EventBus()
    e1 = bus.publish("exec_a", "case_started", {"case_run_id": "x"})
    e2 = bus.publish("exec_a", "step_started", {"step_index": 0})
    e3 = bus.publish("exec_b", "case_started", {"case_run_id": "y"})
    e4 = bus.publish("exec_a", "case_finished", {"status": "passed"})
    assert [e1["seq"], e2["seq"], e4["seq"]] == [1, 2, 3]
    assert e3["seq"] == 1


@pytest.mark.asyncio
async def test_event_bus_publish_fans_out_to_subscribers():
    bus = ev_mod.EventBus()
    q1 = await bus.subscribe("exec_fan")
    q2 = await bus.subscribe("exec_fan")
    bus.publish("exec_fan", "case_started", {"case_run_id": "x"})
    bus.publish("exec_fan", "case_finished", {"status": "passed"})
    e1 = await asyncio.wait_for(q1.get(), timeout=1.0)
    e2 = await asyncio.wait_for(q1.get(), timeout=1.0)
    e1b = await asyncio.wait_for(q2.get(), timeout=1.0)
    e2b = await asyncio.wait_for(q2.get(), timeout=1.0)
    assert [e1["type"], e2["type"]] == ["case_started", "case_finished"]
    assert e1 == e1b and e2 == e2b
    bus.unsubscribe("exec_fan", q1)
    bus.unsubscribe("exec_fan", q2)


@pytest.mark.asyncio
async def test_event_bus_history_returns_ascending_seq(real_db):
    bus = ev_mod.EventBus()
    await bus.start_persister(real_db)
    eid = f"exec_{uuid.uuid4().hex[:8]}"
    for i in range(10):
        bus.publish(eid, "step_started", {"step_index": i})
    await asyncio.sleep(0.4)
    hist = await bus.history(real_db, eid, limit=100)
    assert [e["seq"] for e in hist] == list(range(1, 11))
    await bus.stop()


@pytest.mark.asyncio
async def test_event_bus_history_filter_after_seq(real_db):
    bus = ev_mod.EventBus()
    await bus.start_persister(real_db)
    eid = f"exec_{uuid.uuid4().hex[:8]}"
    for i in range(5):
        bus.publish(eid, "step_started", {"i": i})
    await asyncio.sleep(0.4)
    hist = await bus.history(real_db, eid, after_seq=2, limit=10)
    assert [e["seq"] for e in hist] == [3, 4, 5]
    await bus.stop()


# ------------------------------------------------ force-abort polish

@pytest.mark.asyncio
async def test_force_abort_flips_running_AND_failed_no_error_to_aborted(real_db):
    """Closes the Phase A tester gap: 2/6 cases were ending as `failed`
    instead of `aborted` because the cancellation cascade hit them
    mid-step. Force-abort now sweeps both."""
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
        {"id": f"{eid}_c1", "execution_id": eid, "case_id": "c1", "status": "running"},
        {"id": f"{eid}_c2", "execution_id": eid, "case_id": "c2", "status": "running"},
        {"id": f"{eid}_c3", "execution_id": eid, "case_id": "c3", "status": "failed"},
        {"id": f"{eid}_c4", "execution_id": eid, "case_id": "c4", "status": "failed", "error": ""},
        {"id": f"{eid}_c5", "execution_id": eid, "case_id": "c5", "status": "failed", "error": "Real bug"},
    ]
    await real_db.case_runs.insert_many(seed)

    killed = await sched.force_abort_execution(real_db, eid)
    assert killed is True

    runs = await real_db.case_runs.find(
        {"execution_id": eid}, {"_id": 0}
    ).to_list(10)
    by_id = {r["case_id"]: r for r in runs}
    assert by_id["c1"]["status"] == "aborted"
    assert by_id["c2"]["status"] == "aborted"
    assert by_id["c3"]["status"] == "aborted"
    assert by_id["c4"]["status"] == "aborted"
    # Legit failure with a real error is left alone.
    assert by_id["c5"]["status"] == "failed"
    assert by_id["c5"]["error"] == "Real bug"


# ------------------------------------------- end-to-end events from runner

@pytest.mark.asyncio
async def test_scheduler_emits_full_lifecycle_via_real_eventbus(real_db, monkeypatch):
    """End-to-end: 4 independent cases at parallelism=4 produce the full
    Phase B event sequence — case_started × 4, case_finished × 4,
    execution_finished × 1, all with monotonic seq."""
    from tests.test_iter35_parallel_scheduler import (
        _patch_browser_path,
        _patch_post_run_noops,
    )

    plan = {
        "name": "p", "shared_vars": {},
        "modules": [{"name": "M", "groups": [{"name": "G", "cases": [
            {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
            for i in range(4)
        ]}]}],
    }
    project = {
        "id": "proj_phaseB", "name": "X", "url": "https://example.test",
        "auth_type": "none", "browser_engine": "chromium", "parallelism": 4,
    }
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    # Stub the per-case worker so no Playwright is needed. _dispatch_case
    # itself runs (and emits case_started / case_finished events).
    async def fake_run_one_case(db, exec_id, browser, base_url, c, **kw):
        # Persist a passed case_run so the final aggregator sees something.
        run_id = f"{exec_id}_{c['case_id']}"
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {
                "id": run_id,
                "execution_id": exec_id,
                "case_id": c["case_id"],
                "case_name": c.get("case_name") or c.get("name"),
                "status": "passed",
                "module_name": c.get("module_name"),
                "group_name": c.get("group_name"),
                "started_at": "now",
                "finished_at": "now",
            }},
            upsert=True,
        )
        return "passed"

    import runner.dispatcher as sched_mod
    monkeypatch.setattr(
        "runner.worker.run_one_case", fake_run_one_case,
    )
    # The scheduler imports run_one_case lazily inside _dispatch_case via
    # `from runner.worker import run_one_case` — patching the submodule
    # symbol is enough.
    # Disable narration LLM call.
    monkeypatch.setattr(sched_mod, "fire_and_forget_narrate",
                         lambda *a, **kw: None)

    eid = f"exec_{uuid.uuid4().hex[:8]}"
    await real_db.executions.insert_one({"id": eid, "project_id": "proj_phaseB"})
    await ev_mod.EVENT_BUS.start_persister(real_db)

    await sched.execute_test_plan(real_db, eid, project, plan, parallelism=4)
    await asyncio.sleep(0.5)

    history = await ev_mod.EVENT_BUS.history(real_db, eid, limit=500)
    types = [ev["type"] for ev in history]
    seqs = [ev["seq"] for ev in history]

    assert seqs == sorted(seqs)
    assert types.count("case_started") == 4
    assert types.count("case_finished") == 4
    assert types.count("execution_finished") == 1
    assert types[-1] == "execution_finished"
    summary = history[-1]["payload"]["summary"]
    assert summary.get("passed", 0) + summary.get("failed", 0) == 4


@pytest.mark.asyncio
@pytest.mark.unit
async def test_dispatch_case_timeout_marks_failed_and_advances_progress(monkeypatch):
    """A stuck worker should not leave the execution at 0/N forever."""
    import runner.dispatcher as sched_mod

    class _MemoryCollection:
        def __init__(self):
            self.docs = {}

        async def update_one(self, query, update, upsert=False):
            key = query.get("id") or query.get("_id")
            if key is None:
                key = next(
                    (
                        k for k, doc in self.docs.items()
                        if all(doc.get(qk) == qv for qk, qv in query.items())
                    ),
                    None,
                )
            if key is None:
                key = query.get("id") or query.get("_id") or uuid.uuid4().hex
            doc = self.docs.setdefault(key, dict(query))
            for field, value in (update.get("$set") or {}).items():
                doc[field] = value
            for field, value in (update.get("$inc") or {}).items():
                doc[field] = doc.get(field, 0) + value
            for field, value in (update.get("$push") or {}).items():
                doc.setdefault(field, []).append(value)

        async def find_one(self, query, projection=None):
            for doc in self.docs.values():
                if all(doc.get(k) == v for k, v in query.items()):
                    return dict(doc)
            return None

    class _MemoryDb:
        def __init__(self):
            self.executions = _MemoryCollection()
            self.case_runs = _MemoryCollection()

    db = _MemoryDb()

    async def stuck_run_one_case(*args, **kwargs):
        await asyncio.sleep(10)
        return "passed"

    monkeypatch.setattr("runner.worker.run_one_case", stuck_run_one_case)
    monkeypatch.setattr(sched_mod, "_case_timeout_seconds", lambda: 1)
    monkeypatch.setattr(sched_mod, "fire_and_forget_narrate", lambda *a, **kw: None)
    monkeypatch.setattr(
        sched_mod,
        "_maybe_fire_issue_tracker_hooks",
        lambda *a, **kw: asyncio.sleep(0),
    )

    eid = f"exec_{uuid.uuid4().hex[:8]}"
    case = {
        "case_id": "c_timeout",
        "case_name": "Case that hangs",
        "steps": [{"action": "click", "selector": "#never"}],
    }
    await db.executions.update_one(
        {"id": eid},
        {"$set": {"project_id": "proj_timeout", "completed_cases": 0}},
        upsert=True,
    )

    status = await sched._dispatch_case(
        db,
        eid,
        type("DummyBrowser", (), {"contexts": []})(),
        "https://example.test",
        case,
        project={"id": "proj_timeout"},
    )

    run = await db.case_runs.find_one({"execution_id": eid, "case_id": "c_timeout"})
    execution = await db.executions.find_one({"id": eid})
    assert status == "failed"
    assert run["status"] == "failed"
    assert "timed out" in run["error"]
    assert execution["completed_cases"] == 1