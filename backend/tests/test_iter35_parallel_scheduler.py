"""Unit tests for runner.dispatcher — Phase A parallel execution.

These tests exercise the wave-dispatch / dependency-aware ordering
WITHOUT a real Playwright browser. We monkey-patch
`runner.worker.run_one_case` and `_dispatch_case` to be a fast stub
that just records the call order + concurrent in-flight count, then
assert on:

    1. Independent cases run concurrently (in_flight ≥ 2).
    2. A `consumes` case waits for its `produces` case.
    3. `serial: true` runs alone.
    4. Force-abort cancels in-flight tasks promptly.
    5. parallelism=1 falls back to strictly sequential behaviour.
    6. The scheduler clamps out-of-range parallelism into [1, 16].
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

# Chunk C2 — pytest tier split. All tests in this module are pure-Python
# (no Mongo, no HTTP, no live LLM) → safe for the fast unit lane.
pytestmark = pytest.mark.unit

# Ensure the backend package is importable regardless of CWD.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Make sure env vars expected by `server.py` exist when Playwright /
# Mongo aren't actually used. The scheduler module itself doesn't
# import server, so these are belt-and-braces.
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "greenlight_test")

import runner.dispatcher as sched  # noqa: E402


# --------------------------------------------------------------------- helpers
class _FakeUpdateResult:
    matched_count = 1
    modified_count = 1


class _FakeCursor:
    def __init__(self, items):
        self._items = items

    def sort(self, *a, **kw):
        return self

    async def to_list(self, n):
        return list(self._items)

    def __aiter__(self):
        return _FakeAsyncIter(list(self._items))


class _FakeAsyncIter:
    def __init__(self, items):
        self._iter = iter(items)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class FakeCollection:
    def __init__(self):
        self._docs = {}

    async def find_one(self, q, projection=None):
        for d in self._docs.values():
            if all(d.get(k) == v for k, v in q.items()):
                return dict(d)
        return None

    def find(self, q=None, projection=None):
        out = []
        for d in self._docs.values():
            if not q:
                out.append(dict(d))
                continue
            ok = True
            for k, v in q.items():
                if isinstance(v, dict) and "$in" in v:
                    if d.get(k) not in v["$in"]:
                        ok = False
                        break
                elif d.get(k) != v:
                    ok = False
                    break
            if ok:
                out.append(dict(d))
        return _FakeCursor(out)

    async def insert_one(self, doc):
        self._docs[doc.get("id") or doc.get("_id") or len(self._docs)] = dict(doc)

    async def update_one(self, q, update, upsert=False):
        target = None
        for k, d in self._docs.items():
            if all(d.get(qk) == qv for qk, qv in q.items()):
                target = k
                break
        if target is None:
            if upsert:
                target = q.get("id") or len(self._docs)
                self._docs[target] = dict(q)
            else:
                return _FakeUpdateResult()
        doc = self._docs[target]
        for op, payload in update.items():
            if op == "$set":
                for k, v in payload.items():
                    doc[k] = v
            elif op == "$inc":
                for k, v in payload.items():
                    doc[k] = (doc.get(k) or 0) + v
        return _FakeUpdateResult()

    async def update_many(self, q, update):
        for d in self._docs.values():
            ok = True
            for k, v in q.items():
                if isinstance(v, dict) and "$in" in v:
                    if d.get(k) not in v["$in"]:
                        ok = False
                        break
                elif d.get(k) != v:
                    ok = False
                    break
            if not ok:
                continue
            for op, payload in update.items():
                if op == "$set":
                    for k, v in payload.items():
                        d[k] = v
        return _FakeUpdateResult()


class FakeDB:
    def __init__(self):
        self.executions = FakeCollection()
        self.case_runs = FakeCollection()
        self.projects = FakeCollection()
        self.test_plans = FakeCollection()


# --------------------------------------------------------------------- shared fixtures

@pytest.fixture
def fake_db():
    return FakeDB()


@pytest.fixture
def base_plan_factory():
    """Return a factory that produces a plan with `n` independent cases
    in a single module/group. Override via callbacks for deps."""
    def _make(cases):
        return {
            "name": "test_plan",
            "shared_vars": {},
            "modules": [{
                "name": "Module A",
                "groups": [{
                    "name": "Group 1",
                    "cases": cases,
                }],
            }],
        }
    return _make


@pytest.fixture
def fake_project():
    return {
        "id": "proj_test",
        "name": "Test",
        "url": "https://example.test",
        "auth_type": "none",
        "browser_engine": "chromium",
        "parallelism": 4,
    }


# --------------------------------------------------------------------- patching helpers

class _StubBrowser:
    """Browser-shaped object that contexts can be opened against. Phase A
    tests don't drive Playwright — we patch the dispatch path so neither
    contexts nor pages are actually created."""
    async def close(self):
        return None


def _install_dispatch_stub(monkeypatch, observer: dict):
    """Replace `_dispatch_case` with a fast stub that records concurrency
    and returns a configurable status per case_id.

    `observer` is a mutable dict the test populates with `statuses`
    (case_id -> 'passed'/'failed'/...) and `delay` (per-case sleep).
    """
    observer.setdefault("inflight", set())
    observer.setdefault("max_inflight", 0)
    observer.setdefault("started", [])  # ordered list of (cid, t_start)
    observer.setdefault("finished", [])
    observer.setdefault("serial_with_others", [])  # serial cid -> count of others in flight
    statuses = observer.setdefault("statuses", {})
    delays = observer.setdefault("delays", {})
    case_serial = observer.setdefault("serial_set", set())
    lock = asyncio.Lock()

    async def fake_dispatch(db, execution_id, browser, base_url, c, **kw):
        cid = c["case_id"]
        async with lock:
            others = set(observer["inflight"])  # snapshot before we add
            observer["inflight"].add(cid)
            observer["max_inflight"] = max(
                observer["max_inflight"], len(observer["inflight"]),
            )
            observer["started"].append(cid)
            if cid in case_serial:
                observer["serial_with_others"].append(
                    (cid, len(others)),
                )
        try:
            await asyncio.sleep(delays.get(cid, 0.05))
        finally:
            async with lock:
                observer["inflight"].discard(cid)
                observer["finished"].append(cid)
        # Increment completed_cases (mimic real dispatch contract)
        await db.executions.update_one(
            {"id": execution_id}, {"$inc": {"completed_cases": 1}}
        )
        # Persist a case_run with the desired status so the scheduler's
        # "re-read status from DB" worker contract still works for cascade.
        run_id = f"{execution_id}_{cid}"
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {
                "id": run_id,
                "execution_id": execution_id,
                "case_id": cid,
                "case_name": c.get("case_name"),
                "status": statuses.get(cid, "passed"),
                "module_name": c.get("module_name"),
                "group_name": c.get("group_name"),
                "started_at": "now",
                "finished_at": "now",
            }},
            upsert=True,
        )
        return statuses.get(cid, "passed")

    monkeypatch.setattr(sched, "_dispatch_case", fake_dispatch)


def _patch_browser_path(monkeypatch):
    async def _fake_launch_browser(p, engine, headless=True, args=None):
        return _StubBrowser()

    async def _fake_async_playwright_aenter(self):
        return _AsyncPlaywrightStub()

    class _AsyncPlaywrightStub:
        chromium = None
        firefox = None
        webkit = None

    class _AsyncPlaywrightCM:
        async def __aenter__(self):
            return _AsyncPlaywrightStub()

        async def __aexit__(self, *a):
            return False

    def _fake_async_playwright():
        return _AsyncPlaywrightCM()

    # Patch the import-time symbols inside the scheduler. We patch the
    # module the scheduler imports lazily so the patch applies whether
    # the import has already happened or not.
    import browser_bootstrap
    monkeypatch.setattr(browser_bootstrap, "launch_browser", _fake_launch_browser)

    import playwright.async_api as _pwapi
    monkeypatch.setattr(_pwapi, "async_playwright", _fake_async_playwright)


def _patch_post_run_noops(monkeypatch):
    """Stub the helpers called after the wave loop so we don't depend on
    Slack / Resend / GitHub during unit tests."""
    import test_runner as legacy

    async def _noop(*a, **kw):
        return None

    async def _establish_no_auth(browser, project):
        return None, None, False

    monkeypatch.setattr(legacy, "_post_github_comment_if_needed", _noop)
    monkeypatch.setattr(legacy, "_self_heal_failed_cases", _noop)
    monkeypatch.setattr(legacy, "_notify_stuck_threshold_if_needed", _noop)
    monkeypatch.setattr(legacy, "_establish_auth_session", _establish_no_auth)


# --------------------------------------------------------------------- tests

@pytest.mark.asyncio
async def test_independent_cases_run_in_parallel(fake_db, fake_project, base_plan_factory, monkeypatch):
    plan = base_plan_factory([
        {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
        for i in range(8)
    ])
    obs: dict = {}
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    # Executions doc must exist before the scheduler updates it
    await fake_db.executions.insert_one({"id": "exec1", "project_id": "proj_test"})

    await sched.execute_test_plan(
        fake_db, "exec1", fake_project, plan, parallelism=4,
    )

    assert obs["max_inflight"] >= 2, (
        f"Expected concurrent in-flight cases, max was {obs['max_inflight']}"
    )
    assert len(obs["finished"]) == 8


@pytest.mark.asyncio
async def test_consumes_waits_for_produces(fake_db, fake_project, base_plan_factory, monkeypatch):
    """Case that consumes 'order_id' must complete AFTER the producer."""
    plan = base_plan_factory([
        {"id": "make", "name": "Create order",
         "produces": ["order_id"],
         "steps": [{"action": "wait", "ms": 0}]},
        {"id": "view", "name": "View order",
         "consumes": ["order_id"],
         "steps": [{"action": "wait", "ms": 0}]},
        {"id": "delete", "name": "Delete order",
         "consumes": ["order_id"],
         "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {"delays": {"make": 0.15}}  # producer slow → consumers must wait
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    await fake_db.executions.insert_one({"id": "exec2", "project_id": "proj_test"})

    await sched.execute_test_plan(
        fake_db, "exec2", fake_project, plan, parallelism=4,
    )

    # Producer must finish before either consumer starts
    finish_idx = {cid: i for i, cid in enumerate(obs["finished"])}
    start_idx = {cid: i for i, cid in enumerate(obs["started"])}
    assert finish_idx["make"] < start_idx["view"], obs
    assert finish_idx["make"] < start_idx["delete"], obs


@pytest.mark.asyncio
async def test_serial_case_runs_alone(fake_db, fake_project, base_plan_factory, monkeypatch):
    plan = base_plan_factory([
        {"id": "a", "name": "A", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "b", "name": "B", "steps": [{"action": "wait", "ms": 0}]},
        # serial case in the middle
        {"id": "purge", "name": "Delete all", "serial": True,
         "steps": [{"action": "wait", "ms": 0}]},
        {"id": "c", "name": "C", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "d", "name": "D", "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {
        "serial_set": {"purge"},
        "delays": {"a": 0.05, "b": 0.05, "purge": 0.05, "c": 0.05, "d": 0.05},
    }
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    await fake_db.executions.insert_one({"id": "exec3", "project_id": "proj_test"})

    await sched.execute_test_plan(
        fake_db, "exec3", fake_project, plan, parallelism=4,
    )

    # Every recorded "purge" start saw zero other cases in flight
    assert obs["serial_with_others"], "serial case never started"
    for cid, others_count in obs["serial_with_others"]:
        assert cid == "purge"
        assert others_count == 0, (
            f"serial case 'purge' started with {others_count} others in flight"
        )


@pytest.mark.asyncio
async def test_parallelism_one_is_sequential(fake_db, fake_project, base_plan_factory, monkeypatch):
    plan = base_plan_factory([
        {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
        for i in range(5)
    ])
    obs: dict = {}
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    await fake_db.executions.insert_one({"id": "exec4", "project_id": "proj_test"})

    await sched.execute_test_plan(
        fake_db, "exec4", fake_project, plan, parallelism=1,
    )

    # parallelism=1 → at no point should max_inflight exceed 1
    assert obs["max_inflight"] == 1, obs
    # Order should be exactly the authoring order
    assert obs["started"] == [f"c{i}" for i in range(5)], obs["started"]


@pytest.mark.asyncio
async def test_failure_cascades_skip_dependents(fake_db, fake_project, base_plan_factory, monkeypatch):
    plan = base_plan_factory([
        {"id": "signup", "name": "Sign up",
         "produces": ["user"], "steps": [{"action": "wait", "ms": 0}]},
        {"id": "signin", "name": "Sign in",
         "consumes": ["user"], "depends_on": ["signup"],
         "steps": [{"action": "wait", "ms": 0}]},
        {"id": "dash", "name": "Dashboard",
         "depends_on": ["signin"], "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {"statuses": {"signup": "failed"}}
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    await fake_db.executions.insert_one({"id": "exec5", "project_id": "proj_test"})

    await sched.execute_test_plan(
        fake_db, "exec5", fake_project, plan, parallelism=4,
    )

    # signin + dash should NEVER have been dispatched (cascade-skipped)
    assert "signup" in obs["finished"]
    assert "signin" not in obs["started"]
    assert "dash" not in obs["started"]
    # And both should have a 'skipped' case_run
    runs = await fake_db.case_runs.find({"execution_id": "exec5"}).to_list(100)
    skipped_ids = {r["case_id"] for r in runs if r.get("status") == "skipped"}
    assert {"signin", "dash"}.issubset(skipped_ids), runs


@pytest.mark.asyncio
async def test_parallelism_clamped_to_max(monkeypatch):
    # Anything over 16 → 16. Anything under 1 → 1.
    assert sched._clamp_parallelism(1) == 1
    assert sched._clamp_parallelism(0) == 1
    assert sched._clamp_parallelism(-3) == 1
    assert sched._clamp_parallelism(16) == 16
    assert sched._clamp_parallelism(17) == 16
    assert sched._clamp_parallelism(99) == 16
    assert sched._clamp_parallelism(None) == 1  # default lowered 4 -> 1 in v1.3.3 (small self-host instances)
    assert sched._clamp_parallelism("8") == 8
    assert sched._clamp_parallelism("garbage") == 1


@pytest.mark.asyncio
async def test_force_abort_cancels_inflight(fake_db, fake_project, base_plan_factory, monkeypatch):
    plan = base_plan_factory([
        {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
        for i in range(6)
    ])
    obs: dict = {"delays": {f"c{i}": 1.0 for i in range(6)}}  # slow cases
    _install_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)
    await fake_db.executions.insert_one({"id": "exec6", "project_id": "proj_test"})

    async def runner_task():
        await sched.execute_test_plan(
            fake_db, "exec6", fake_project, plan, parallelism=3,
        )

    t = asyncio.create_task(runner_task())
    await asyncio.sleep(0.3)  # let the wave dispatch a few

    killed = await sched.force_abort_execution(fake_db, "exec6")
    assert killed is True

    # Wait for runner to complete cleanup (with timeout)
    try:
        await asyncio.wait_for(t, timeout=5.0)
    except asyncio.TimeoutError:
        t.cancel()
        pytest.fail("Scheduler did not unwind after force_abort_execution")

    # Registry must be cleared
    assert "exec6" not in sched.ACTIVE_EXECUTIONS
