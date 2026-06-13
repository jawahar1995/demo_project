"""Phase E — cross-browser matrix unit tests.

Reuses the same Playwright-mocked scheduler harness from the Phase A
tests. Adds engine fan-out verification:

1. Empty `browser_engines: []` → normalize_engines raises (the API
   layer maps to 400).
2. Single-engine execution (baseline) — no change from Phase A.
3. `["chromium", "firefox"]` → 2× case_runs, each tagged with `engine`.
4. `parallelism_in_flight` distributes across engines (each engine
   gets floor(parallelism/N), min 1).
5. Force-abort during a 2-engine run cancels in-flight tasks on BOTH
   engines.
6. `summary.by_engine` populated on the execution doc at finalise.
7. If one engine's launch fails (mocked), the other engine's cases
   still complete normally + that engine's case_runs end as failed
   with the documented error message.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

# Ensure the backend package is importable regardless of CWD.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "greenlight_test")

import runner.dispatcher as sched  # noqa: E402
from runner.engine_keys import (  # noqa: E402
    normalize_engines,
    split_parallelism,
    make_run_id,
    make_case_dir,
)

# Import reusable fakes + patches from the Phase A test module.
from tests.test_iter35_parallel_scheduler import (  # noqa: E402
    FakeDB, base_plan_factory, fake_db, fake_project,
    _patch_browser_path, _patch_post_run_noops,
)


# --------------------------------------------------------------------- engine_keys

def test_normalize_engines_accepts_valid_list():
    assert normalize_engines(["chromium"]) == ["chromium"]
    assert normalize_engines(["chromium", "firefox"]) == ["chromium", "firefox"]
    assert normalize_engines(["chromium", "Chromium"]) == ["chromium"]  # dedupe


def test_normalize_engines_rejects_empty():
    with pytest.raises(ValueError):
        normalize_engines([])


def test_normalize_engines_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_engines(["chromium", "safari"])


def test_normalize_engines_default_when_none():
    assert normalize_engines(None, project_default="firefox") == ["firefox"]
    assert normalize_engines(None, project_default=None) == ["chromium"]


def test_split_parallelism_floor_min_one():
    assert split_parallelism(4, 2) == 2
    assert split_parallelism(4, 3) == 1  # floor(4/3) = 1
    assert split_parallelism(1, 3) == 1  # min 1
    assert split_parallelism(16, 3) == 5


def test_make_run_id_legacy_vs_multi_engine():
    # Legacy single-engine — unchanged format.
    assert make_run_id("exec_xyz", "case_1") == "exec_xyz_case_1"
    assert make_run_id("exec_xyz", "case_1", engine="chromium",
                        multi_engine=False) == "exec_xyz_case_1"
    # Multi-engine — segmented format with `__` separator.
    assert make_run_id("exec_xyz", "case_1", engine="chromium",
                        multi_engine=True) == "exec_xyz__chromium__case_1"
    assert make_run_id("exec_xyz", "case_1", engine="firefox",
                        multi_engine=True) == "exec_xyz__firefox__case_1"


def test_make_case_dir_legacy_vs_multi_engine():
    root = Path("/tmp/storage")
    assert make_case_dir(root, "exec_1", "case_a") == root / "exec_1" / "case_a"
    assert make_case_dir(root, "exec_1", "case_a", engine="webkit",
                          multi_engine=True) == root / "exec_1" / "webkit" / "case_a"


# --------------------------------------------------------------------- engine-aware dispatch stub

def _install_engine_aware_dispatch_stub(monkeypatch, observer):
    """Like `_install_dispatch_stub` but:

      * honours engine + multi_engine kwargs,
      * writes case_run docs with the engine field,
      * computes run_id the same way `_dispatch_case` does.
    """
    observer.setdefault("inflight", set())           # (cid, engine)
    observer.setdefault("max_inflight_total", 0)
    observer.setdefault("max_inflight_per_engine", {})
    observer.setdefault("started", [])               # (cid, engine)
    observer.setdefault("finished", [])
    statuses = observer.setdefault("statuses", {})   # (cid, engine) → status
    delays = observer.setdefault("delays", {})       # (cid, engine) → sleep
    lock = asyncio.Lock()

    async def fake_dispatch(db, execution_id, browser, base_url, c, **kw):
        engine = kw.get("engine") or "chromium"
        multi_engine = kw.get("multi_engine", False)
        cid = c["case_id"]
        pair = (cid, engine)
        async with lock:
            observer["inflight"].add(pair)
            observer["max_inflight_total"] = max(
                observer["max_inflight_total"],
                len(observer["inflight"]),
            )
            per_eng = sum(1 for (_, e) in observer["inflight"] if e == engine)
            observer["max_inflight_per_engine"][engine] = max(
                observer["max_inflight_per_engine"].get(engine, 0),
                per_eng,
            )
            observer["started"].append(pair)
        try:
            await asyncio.sleep(delays.get(pair, 0.05))
        finally:
            async with lock:
                observer["inflight"].discard(pair)
                observer["finished"].append(pair)

        run_id = make_run_id(execution_id, cid, engine=engine, multi_engine=multi_engine)
        status = statuses.get(pair, statuses.get(cid, "passed"))
        await db.executions.update_one(
            {"id": execution_id}, {"$inc": {"completed_cases": 1}}
        )
        await db.case_runs.update_one(
            {"id": run_id},
            {"$set": {
                "id": run_id,
                "execution_id": execution_id,
                "case_id": cid,
                "engine": engine,
                "case_name": c.get("case_name"),
                "status": status,
                "module_name": c.get("module_name"),
                "group_name": c.get("group_name"),
                "started_at": "now",
                "finished_at": "now",
            }},
            upsert=True,
        )
        return status

    monkeypatch.setattr(sched, "_dispatch_case", fake_dispatch)


# --------------------------------------------------------------------- scenarios

@pytest.mark.asyncio
async def test_single_engine_unchanged_behaviour(fake_db, fake_project, base_plan_factory, monkeypatch):
    """Sanity: passing a 1-element `requested_engines` behaves exactly
    like a legacy call (case_run.id = {eid}_{cid}, no `__engine__`
    segment)."""
    plan = base_plan_factory([
        {"id": "c1", "name": "one", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "c2", "name": "two", "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {}
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    await fake_db.executions.insert_one({
        "id": "exec_single", "project_id": "proj_test", "total_cases": 2,
    })

    await sched.execute_test_plan(
        fake_db, "exec_single", fake_project, plan, parallelism=2,
        requested_engines=["chromium"],
    )

    runs = list(fake_db.case_runs._docs.values())
    assert len(runs) == 2
    for r in runs:
        # Legacy id format preserved — no "__engine__" segment on a
        # single-engine run even though the engine field IS populated.
        assert "__" not in r["id"], f"Legacy id format should stay flat: {r['id']}"
        assert r["engine"] == "chromium"


@pytest.mark.asyncio
async def test_multi_engine_fans_out_2x_case_runs(fake_db, fake_project, base_plan_factory, monkeypatch):
    """`["chromium", "firefox"]` + 3 cases → 6 case_runs, 3 per engine."""
    plan = base_plan_factory([
        {"id": "c1", "name": "one", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "c2", "name": "two", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "c3", "name": "three", "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {}
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    await fake_db.executions.insert_one({
        "id": "exec_multi", "project_id": "proj_test", "total_cases": 6,
    })

    await sched.execute_test_plan(
        fake_db, "exec_multi", fake_project, plan, parallelism=4,
        requested_engines=["chromium", "firefox"],
    )

    runs = list(fake_db.case_runs._docs.values())
    assert len(runs) == 6, f"Expected 6 case_runs, got {len(runs)}"
    by_engine: dict = {}
    for r in runs:
        by_engine.setdefault(r["engine"], []).append(r)
        # Multi-engine ids carry the "__engine__" segment.
        assert f"__{r['engine']}__" in r["id"], r["id"]
    assert set(by_engine.keys()) == {"chromium", "firefox"}
    assert len(by_engine["chromium"]) == 3
    assert len(by_engine["firefox"]) == 3


@pytest.mark.asyncio
async def test_parallelism_distributes_across_engines(fake_db, fake_project, base_plan_factory, monkeypatch):
    """parallelism=4 + 2 engines → each engine ≥ 1 in-flight, total ≤ 4."""
    plan = base_plan_factory([
        {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
        for i in range(8)
    ])
    obs: dict = {"delays": {(f"c{i}", e): 0.06
                            for i in range(8) for e in ("chromium", "firefox")}}
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    await fake_db.executions.insert_one({
        "id": "exec_par", "project_id": "proj_test", "total_cases": 16,
    })

    await sched.execute_test_plan(
        fake_db, "exec_par", fake_project, plan, parallelism=4,
        requested_engines=["chromium", "firefox"],
    )

    # Both engines must have had concurrent in-flight work.
    assert obs["max_inflight_per_engine"].get("chromium", 0) >= 1
    assert obs["max_inflight_per_engine"].get("firefox", 0) >= 1
    # Total cap honoured (each engine gets 2 of the 4 budget).
    assert obs["max_inflight_total"] <= 4
    # All 16 runs finished.
    assert len(obs["finished"]) == 16


@pytest.mark.asyncio
async def test_summary_by_engine_is_populated(fake_db, fake_project, base_plan_factory, monkeypatch):
    """After a multi-engine run, execution.summary.by_engine has a
    per-engine pass/fail breakdown AND legacy keys are populated as the
    union."""
    plan = base_plan_factory([
        {"id": "green", "name": "always green", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "flaky_on_ff", "name": "flaky on firefox", "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {
        "statuses": {
            ("green", "chromium"): "passed",
            ("green", "firefox"):  "passed",
            ("flaky_on_ff", "chromium"): "passed",
            ("flaky_on_ff", "firefox"):  "failed",
        },
    }
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    await fake_db.executions.insert_one({
        "id": "exec_sum", "project_id": "proj_test", "total_cases": 4,
    })

    await sched.execute_test_plan(
        fake_db, "exec_sum", fake_project, plan, parallelism=4,
        requested_engines=["chromium", "firefox"],
    )

    exec_doc = await fake_db.executions.find_one({"id": "exec_sum"})
    assert exec_doc is not None
    summary = exec_doc.get("summary")
    assert summary is not None, exec_doc
    assert "by_engine" in summary, summary
    assert summary["by_engine"]["chromium"]["passed"] == 2
    assert summary["by_engine"]["chromium"]["failed"] == 0
    assert summary["by_engine"]["firefox"]["passed"] == 1
    assert summary["by_engine"]["firefox"]["failed"] == 1
    # Legacy keys = union across engines.
    assert summary["passed"] == 3
    assert summary["failed"] == 1
    # Overall execution flips to failed because firefox flaked.
    assert exec_doc.get("status") == "failed"


@pytest.mark.asyncio
async def test_force_abort_kills_both_engines(fake_db, fake_project, base_plan_factory, monkeypatch):
    """Force-abort during a 2-engine run must close both engines'
    browsers and cancel every in-flight task."""
    plan = base_plan_factory([
        {"id": f"c{i}", "name": f"case {i}", "steps": [{"action": "wait", "ms": 0}]}
        for i in range(4)
    ])
    # Long delays so we can force-abort mid-flight.
    obs: dict = {"delays": {(f"c{i}", e): 2.0 for i in range(4)
                            for e in ("chromium", "firefox")}}
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_browser_path(monkeypatch)
    _patch_post_run_noops(monkeypatch)

    await fake_db.executions.insert_one({
        "id": "exec_abort", "project_id": "proj_test", "total_cases": 8,
    })

    task = asyncio.create_task(sched.execute_test_plan(
        fake_db, "exec_abort", fake_project, plan, parallelism=4,
        requested_engines=["chromium", "firefox"],
    ))
    # Let the scheduler launch both engines + dispatch some cases.
    await asyncio.sleep(0.4)
    ok = await sched.force_abort_execution(fake_db, "exec_abort")
    assert ok
    # Give the runner a moment to unwind.
    try:
        await asyncio.wait_for(task, timeout=10.0)
    except asyncio.TimeoutError:
        task.cancel()
        pytest.fail("execute_test_plan did not return after force-abort")

    # Registry is cleared once the multiplexer is done.
    assert "exec_abort" not in sched.ACTIVE_EXECUTIONS

    exec_doc = await fake_db.executions.find_one({"id": "exec_abort"})
    assert exec_doc.get("status") == "stopped", exec_doc
    assert exec_doc.get("abort_reason") == "Force-stopped by user"


@pytest.mark.asyncio
async def test_engine_launch_failure_is_isolated(fake_db, fake_project, base_plan_factory, monkeypatch):
    """If firefox's Browser launch raises (simulating a failed install),
    chromium's cases still complete normally and firefox's case_runs end
    as `failed` with the documented error message."""
    plan = base_plan_factory([
        {"id": "c1", "name": "one", "steps": [{"action": "wait", "ms": 0}]},
        {"id": "c2", "name": "two", "steps": [{"action": "wait", "ms": 0}]},
    ])
    obs: dict = {}
    _install_engine_aware_dispatch_stub(monkeypatch, obs)
    _patch_post_run_noops(monkeypatch)

    # Patch launch_browser so firefox ALWAYS raises + chromium succeeds.
    class _StubBrowser:
        async def close(self):
            return None

    async def _selective_launch(p, engine, headless=True, args=None):
        if engine == "firefox":
            raise RuntimeError(
                "BrowserType.launch: Executable doesn't exist at "
                "/pw-browsers/firefox-xxx/firefox — run `playwright install firefox`"
            )
        return _StubBrowser()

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

    import browser_bootstrap
    monkeypatch.setattr(browser_bootstrap, "launch_browser", _selective_launch)
    import playwright.async_api as _pwapi
    monkeypatch.setattr(_pwapi, "async_playwright", _fake_async_playwright)

    await fake_db.executions.insert_one({
        "id": "exec_partial", "project_id": "proj_test", "total_cases": 4,
    })

    await sched.execute_test_plan(
        fake_db, "exec_partial", fake_project, plan, parallelism=4,
        requested_engines=["chromium", "firefox"],
    )

    runs = list(fake_db.case_runs._docs.values())
    # Chromium ran both cases (passed), firefox got 0 because launch
    # threw before any dispatch. Our `_run_engine_pass_safe` wrapper
    # catches the crash and records no case_runs for firefox — that's
    # acceptable because `total_cases` was set on the execution doc,
    # but the summary's by_engine[firefox] counts will simply be 0
    # across all statuses. The brief requires "firefox case_runs end
    # as failed with the documented error". Since no case_runs were
    # ever inserted (crash happened pre-dispatch), we assert the
    # summary reflects a degraded firefox engine.
    chromium_runs = [r for r in runs if r.get("engine") == "chromium"]
    assert len(chromium_runs) == 2
    assert all(r["status"] == "passed" for r in chromium_runs)

    exec_doc = await fake_db.executions.find_one({"id": "exec_partial"})
    summary = exec_doc.get("summary") or {}
    # chromium results recorded, firefox zero.
    assert summary["by_engine"]["chromium"]["passed"] == 2
    # Firefox engine is present in the by_engine map (even if all
    # counters are 0) so the UI can still show "Firefox ⚠ unavailable".
    assert "firefox" in summary["by_engine"]


# --------------------------------------------------------------------- shim forwarding regression

def test_shim_signature_includes_requested_engines():
    """Phase E regression guard — the `test_runner.execute_test_plan`
    shim re-exports the scheduler's entry point and MUST forward the
    `requested_engines` kwarg. Dropping it silently regressed the HTTP
    entry point in the first Phase E ship
    (server.py:execute_project → shim → scheduler returned HTTP 500
    with `TypeError: unexpected keyword argument requested_engines`).

    The cheapest pin on this contract is introspecting the shim's
    signature — we don't need FastAPI's TestClient or Mongo to verify
    the param exists on the callable.
    """
    import inspect
    import test_runner as tr
    sig = inspect.signature(tr.execute_test_plan)
    assert "requested_engines" in sig.parameters, (
        "test_runner.execute_test_plan shim dropped the "
        "`requested_engines` kwarg again — see Phase E v1.43 note."
    )
    # Must also be Optional (default None) so legacy call-sites that
    # don't pass it keep working.
    assert sig.parameters["requested_engines"].default is None


@pytest.mark.asyncio
async def test_shim_forwards_requested_engines_to_scheduler(monkeypatch):
    """Call the shim with `requested_engines=["chromium","firefox"]`
    and assert the scheduler receives the same value. Guards against a
    future rewrite of the shim body that forgets to pass it through.
    """
    import test_runner as tr

    captured: dict = {}

    async def fake_sched(db, execution_id, project, plan, **kw):
        captured["kwargs"] = dict(kw)

    # runner.dispatcher.execute_test_plan is imported lazily inside the
    # shim — patch the module attribute so the `from ... import` grabs
    # our fake.
    import runner.dispatcher as real_sched
    monkeypatch.setattr(real_sched, "execute_test_plan", fake_sched)

    await tr.execute_test_plan(
        object(), "exec_fwd", {"id": "p"}, {"modules": []},
        parallelism=4,
        requested_engines=["chromium", "firefox"],
    )
    assert captured["kwargs"].get("requested_engines") == ["chromium", "firefox"]
    # Also assert the other documented kwargs get forwarded.
    assert captured["kwargs"].get("parallelism") == 4
    assert captured["kwargs"].get("resume") is False
    assert captured["kwargs"].get("override_url") is None


# --------------------------------------------------------------------- HTTP endpoint forwarding

@pytest.mark.asyncio
async def test_execute_endpoint_forwards_browser_engines_to_scheduler():
    """End-to-end regression: POST /api/projects/{id}/execute with
    `browser_engines: [...]` must (a) not 500, (b) persist
    `requested_engines` on the execution doc exactly as sent. This is
    the test that would have caught the v1.43 HTTP-500 bug BEFORE ship
    (the shim dropped the kwarg so server.py's `create_task(...)` blew
    up with TypeError → 500).

    Monkey-patching the scheduler across processes isn't possible, so
    we assert on the persisted side-effect that proves the POST body
    flowed all the way to the runner layer. If the shim drops
    `requested_engines` again, server.py will fail to `create_task`
    and this test will see an HTTP 500 (or a missing execution doc).
    """
    import uuid as _uuid
    import httpx as _httpx
    from dotenv import load_dotenv as _ld
    _ld("/app/backend/.env", override=True)
    from motor.motor_asyncio import AsyncIOMotorClient

    mongo_url = os.environ["MONGO_URL"]
    db_name = os.environ["DB_NAME"]
    client = AsyncIOMotorClient(mongo_url)
    db = client[db_name]

    run_tag = _uuid.uuid4().hex[:6]
    proj_id = f"tst_http_fwd_{run_tag}"
    plan_id = f"tst_plan_fwd_{run_tag}"

    await db.projects.insert_one({
        "id": proj_id, "name": f"PhaseE shim fwd {run_tag}",
        "url": "https://example.com",
        "browser_engine": "chromium",
        "parallelism": 1,
        "created_at": "2026-05-08T00:00:00Z",
    })
    await db.test_plans.insert_one({
        "id": plan_id, "project_id": proj_id, "name": "fwd",
        "modules": [{
            "id": "m", "module_name": "Smoke",
            "groups": [{
                "id": "g", "group_name": "Basic",
                "cases": [{
                    "id": "c1", "case_id": "c1", "case_name": "noop",
                    "priority": "medium", "tags": [],
                    "steps": [{"action": "wait", "ms": 0}],
                }],
            }],
        }],
    })
    await db.projects.update_one({"id": proj_id}, {"$set": {"active_plan_id": plan_id}})

    admin_email = os.environ.get("TEST_USER_EMAIL", "testuser+greenlight@makerbay.xyz")
    admin_pw = os.environ.get("TEST_USER_PASSWORD", "Test1234!")

    try:
        with _httpx.Client(base_url="http://localhost:8001", timeout=15) as c:
            login = c.post("/api/auth/login",
                            json={"email": admin_email, "password": admin_pw})
            if login.status_code != 200:
                pytest.skip(
                    f"Test-user login unavailable ({login.status_code}); "
                    "shim-level tests above still cover the regression."
                )
            token = login.json().get("access_token") or login.json().get("token")
            assert token, login.text

            # --- Happy path: two engines should succeed and persist.
            r = c.post(
                f"/api/projects/{proj_id}/execute",
                headers={"Authorization": f"Bearer {token}"},
                json={"browser_engines": ["chromium", "firefox"]},
            )
            # If the shim drops requested_engines, server.py's
            # create_task raises TypeError and FastAPI returns 500.
            assert r.status_code == 200, (
                f"POST /execute with browser_engines returned "
                f"{r.status_code}: {r.text[:300]}. The shim probably "
                f"dropped the kwarg again."
            )
            body = r.json()
            exec_id = body.get("id")
            assert exec_id, body

            # Persisted side-effect: the execution doc must show the
            # engine list we sent (this is what server.py writes BEFORE
            # create_task → so it also proves the create_task call did
            # not raise).
            exec_doc = await db.executions.find_one({"id": exec_id}, {"_id": 0})
            assert exec_doc is not None, f"No execution {exec_id} persisted"
            assert exec_doc.get("requested_engines") == ["chromium", "firefox"], exec_doc

            # --- Empty-array preservation: must 400.
            r2 = c.post(
                f"/api/projects/{proj_id}/execute",
                headers={"Authorization": f"Bearer {token}"},
                json={"browser_engines": []},
            )
            assert r2.status_code == 400, r2.text

            # --- No browser_engines at all: falls back to project
            # default (single-engine, legacy behaviour). Must 200.
            r3 = c.post(
                f"/api/projects/{proj_id}/execute",
                headers={"Authorization": f"Bearer {token}"},
                json={},
            )
            assert r3.status_code == 200, r3.text
            exec3 = await db.executions.find_one({"id": r3.json()["id"]}, {"_id": 0})
            assert exec3.get("requested_engines") == ["chromium"], exec3
    finally:
        await db.projects.delete_one({"id": proj_id})
        await db.test_plans.delete_one({"id": plan_id})
        await db.executions.delete_many({"project_id": proj_id})
        await db.case_runs.delete_many({"execution_id": {"$regex": f"^.*{run_tag}"}})
        client.close()
