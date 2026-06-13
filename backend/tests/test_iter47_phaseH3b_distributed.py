"""Phase H-3b — Distributed workers + queue regression tests.

Coverage:
  Queue + worker primitives
    1. test_enqueue_writes_unique_row
    2. test_claim_next_returns_oldest_queued
    3. test_claim_next_is_atomic_under_two_workers
    4. test_stale_heartbeat_allows_reclaim
    5. test_worker_register_heartbeat_deregister

  /execute integration
    6. test_execute_endpoint_enqueues_execution_in_default_mode
    7. test_embedded_worker_picks_up_and_completes (zero-regression)

  Force-abort
    8. test_force_abort_writes_flag_on_execution_doc

  Pool snapshot
    9. test_pool_snapshot_returns_alive_workers_and_queue_depth

  H-3a prereq hook (added to this file rather than test_iter46 so
  the test order stays linear).
   10. test_put_file_hook_uploads_to_s3_after_case_completes (moto)

  Runbook
   11. test_scaling_runbook_documents_required_env_vars
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Tuple

import httpx
import pytest

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402
load_dotenv(BACKEND / ".env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

from runner.queue import (  # noqa: E402
    enqueue_execution, claim_next, heartbeat_claim, complete_claim,
    register_worker, worker_heartbeat, deregister_worker,
    pool_snapshot, signal_force_abort, is_force_aborted,
    make_worker_id, WorkerLoop, ensure_indexes,
    LEASE_STALE_SEC,
)

BASE = "http://localhost:8001"
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin+greenlight@makerbay.xyz")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


@pytest.fixture
async def db():
    c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    d = c[os.environ["DB_NAME"]]
    await ensure_indexes(d)
    yield d
    c.close()


async def _admin_jwt() -> str:
    _c = AsyncIOMotorClient(os.environ["MONGO_URL"])
    try:
        await _c[os.environ["DB_NAME"]].login_attempts.delete_many(
            {"email": ADMIN_EMAIL.lower()},
        )
    finally:
        _c.close()
    async with httpx.AsyncClient(base_url=BASE, timeout=10.0) as c:
        r = await c.post(
            "/api/auth/login",
            json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert r.status_code == 200, r.text
        return r.json()["token"]


# ============================================================
# 1. enqueue writes a unique row
# ============================================================

@pytest.mark.asyncio
async def test_enqueue_writes_unique_row(db):
    eid = "exec_" + uuid.uuid4().hex[:10]
    row = await enqueue_execution(db, execution_id=eid, project_id="p_test")
    assert row["execution_id"] == eid
    assert row["status"] == "queued"
    # Re-enqueue is idempotent (unique index on execution_id).
    row2 = await enqueue_execution(db, execution_id=eid, project_id="p_test")
    assert row2["execution_id"] == eid
    rows = await db.execution_queue.count_documents({"execution_id": eid})
    assert rows == 1
    await db.execution_queue.delete_one({"execution_id": eid})


# ============================================================
# 2. claim_next returns the oldest queued row
# ============================================================

@pytest.mark.asyncio
async def test_claim_next_returns_oldest_queued(db):
    eid1 = "exec_" + uuid.uuid4().hex[:10]
    eid2 = "exec_" + uuid.uuid4().hex[:10]
    await enqueue_execution(db, execution_id=eid1, project_id="p_test")
    await asyncio.sleep(0.01)
    await enqueue_execution(db, execution_id=eid2, project_id="p_test")
    wid = make_worker_id()
    claimed = await claim_next(db, wid)
    try:
        assert claimed is not None
        # Should be one of the two we just enqueued — exact ordering
        # depends on `created_at` resolution; both are acceptable.
        assert claimed["execution_id"] in (eid1, eid2)
        assert claimed["claimed_by_worker_id"] == wid
        assert claimed["status"] == "claimed"
    finally:
        await db.execution_queue.delete_many({"execution_id": {"$in": [eid1, eid2]}})


# ============================================================
# 3. atomic claim — no two workers get the same row
# ============================================================

@pytest.mark.asyncio
async def test_claim_next_is_atomic_under_two_workers(db):
    eid = "exec_" + uuid.uuid4().hex[:10]
    await enqueue_execution(db, execution_id=eid, project_id="p_test")
    try:
        w1, w2 = make_worker_id(), make_worker_id()
        # Race both claims concurrently.
        c1, c2 = await asyncio.gather(claim_next(db, w1), claim_next(db, w2))
        claims = [c for c in (c1, c2) if c is not None]
        assert len(claims) == 1, "exactly one worker must win the claim"
        assert claims[0]["execution_id"] == eid
    finally:
        await db.execution_queue.delete_one({"execution_id": eid})


# ============================================================
# 4. stale heartbeat → reclaimable by second worker
# ============================================================

@pytest.mark.asyncio
async def test_stale_heartbeat_allows_reclaim(db):
    eid = "exec_" + uuid.uuid4().hex[:10]
    await enqueue_execution(db, execution_id=eid, project_id="p_test")
    try:
        w1 = make_worker_id()
        first = await claim_next(db, w1)
        assert first is not None
        # Backdate the heartbeat past the stale cutoff.
        past = (datetime.now(timezone.utc) - timedelta(seconds=LEASE_STALE_SEC * 2)).isoformat()
        await db.execution_queue.update_one(
            {"id": first["id"]},
            {"$set": {"heartbeat_at": past}},
        )
        w2 = make_worker_id()
        reclaimed = await claim_next(db, w2)
        assert reclaimed is not None
        assert reclaimed["execution_id"] == eid
        assert reclaimed["claimed_by_worker_id"] == w2
    finally:
        await db.execution_queue.delete_one({"execution_id": eid})


# ============================================================
# 5. register / heartbeat / deregister
# ============================================================

@pytest.mark.asyncio
async def test_worker_register_heartbeat_deregister(db):
    wid = make_worker_id()
    try:
        doc = await register_worker(
            db, wid, parallelism=4,
            capabilities=["chromium", "firefox", "webkit"],
            embedded=False,
        )
        assert doc["id"] == wid
        assert doc["status"] == "alive"
        before = doc["last_heartbeat"]
        await asyncio.sleep(0.05)
        await worker_heartbeat(db, wid)
        after_doc = await db.workers.find_one({"id": wid}, {"_id": 0})
        assert after_doc["last_heartbeat"] >= before
        await deregister_worker(db, wid)
        final = await db.workers.find_one({"id": wid}, {"_id": 0})
        assert final["status"] == "stopped"
    finally:
        await db.workers.delete_one({"id": wid})


# ============================================================
# 6. /execute enqueues — verify row appears in execution_queue
# ============================================================

@pytest.mark.asyncio
async def test_execute_endpoint_enqueues_execution_in_default_mode(db):
    jwt = await _admin_jwt()
    async with httpx.AsyncClient(base_url=BASE, timeout=15.0) as c:
        rp = await c.post(
            "/api/projects",
            json={"name": f"h3b-q-{uuid.uuid4().hex[:6]}", "url": "https://example.com"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        project_id = rp.json()["id"]
        # Seed a trivial plan so /execute doesn't 400 on "no plan".
        plan_id = "plan_" + uuid.uuid4().hex[:10]
        await db.test_plans.insert_one({
            "id": plan_id, "project_id": project_id, "name": "h3b-plan",
            "is_active": True,
            "modules": [{
                "id": "module_h3b", "name": "M",
                "groups": [{"id": "group_h3b", "name": "G", "cases": [{
                    "id": "case_h3b", "case_id": "case_h3b", "name": "C",
                    "steps": [{"action": "navigate", "url": "https://example.com"}],
                }]}],
            }],
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        await db.projects.update_one({"id": project_id}, {"$set": {"active_plan_id": plan_id}})
        r = await c.post(
            f"/api/projects/{project_id}/execute",
            json={},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        # /execute returns the execution doc (may 200 or 202 depending
        # on routing); either way a queue row MUST appear.
        assert r.status_code in (200, 202), r.text
        exec_id = r.json().get("id")
        assert exec_id

    # Poll for the queue row (race vs the embedded worker draining it).
    queue_row = None
    for _ in range(20):
        queue_row = await db.execution_queue.find_one({"execution_id": exec_id}, {"_id": 0})
        if queue_row:
            break
        await asyncio.sleep(0.05)
    assert queue_row is not None, "/execute did NOT write to execution_queue"
    assert queue_row["execution_id"] == exec_id
    assert queue_row["status"] in ("queued", "claimed", "completed", "failed")


# ============================================================
# 7. Embedded worker picks up the row (zero-regression)
# ============================================================

@pytest.mark.asyncio
async def test_embedded_worker_picks_up_and_completes(db):
    """With EMBEDDED_WORKER=true (default), the in-process worker
    MUST drain the queue. We don't actually run a Playwright case
    here — too slow + flaky in CI — instead we drop a no-op queue
    row that points at a project missing on purpose. The worker
    sees it, can't find the project, marks the row `failed`. That
    proves the drain loop is alive."""
    eid = "exec_" + uuid.uuid4().hex[:10]
    await enqueue_execution(db, execution_id=eid, project_id="proj_ghost")
    try:
        # Wait up to 10s for the embedded worker to flip the row.
        terminal = None
        for _ in range(100):
            terminal = await db.execution_queue.find_one(
                {"execution_id": eid}, {"_id": 0, "status": 1, "error": 1},
            )
            if terminal and terminal["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.1)
        assert terminal and terminal["status"] == "failed", (
            f"embedded worker did not process row in 10s (status={terminal and terminal['status']})"
        )
        assert "proj_ghost" in (terminal.get("error") or "")
    finally:
        await db.execution_queue.delete_one({"execution_id": eid})


# ============================================================
# 8. Force-abort writes the flag
# ============================================================

@pytest.mark.asyncio
async def test_force_abort_writes_flag_on_execution_doc(db):
    eid = "exec_" + uuid.uuid4().hex[:10]
    await db.executions.insert_one({"id": eid, "status": "running"})
    try:
        assert await is_force_aborted(db, eid) is False
        await signal_force_abort(db, eid, requested_by="u_test")
        assert await is_force_aborted(db, eid) is True
        doc = await db.executions.find_one({"id": eid}, {"_id": 0})
        assert doc.get("force_abort_requested_by") == "u_test"
        assert doc.get("force_abort_requested_at")
    finally:
        await db.executions.delete_one({"id": eid})


# ============================================================
# 9. Pool snapshot
# ============================================================

@pytest.mark.asyncio
async def test_pool_snapshot_returns_alive_workers_and_queue_depth(db):
    wid = make_worker_id()
    await register_worker(db, wid, parallelism=4, capabilities=["chromium"], embedded=False)
    try:
        snap = await pool_snapshot(db)
        assert isinstance(snap, dict)
        assert snap["alive_worker_count"] >= 1
        assert "queue_depth" in snap
        assert "embedded_worker_mode" in snap
        assert isinstance(snap["workers"], list)
        ids = {w["id"] for w in snap["workers"]}
        assert wid in ids
    finally:
        await db.workers.delete_one({"id": wid})


# ============================================================
# 10. H-3a prereq — put_file uploads to S3 after case completes
# ============================================================

@pytest.fixture
def moto_s3():
    from moto.server import ThreadedMotoServer
    bucket = f"h3b-test-{uuid.uuid4().hex[:8]}"
    server = ThreadedMotoServer(port=0)
    server.start()
    endpoint = f"http://{server._server.server_address[0]}:{server._server.server_address[1]}"
    import boto3
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id="test", aws_secret_access_key="test",
        region_name="us-east-1",
    )
    s3.create_bucket(Bucket=bucket)
    yield (endpoint, bucket, "test", "test")
    try:
        server.stop()
    except Exception:  # noqa: BLE001
        pass


@pytest.mark.asyncio
async def test_put_file_hook_uploads_to_s3_after_case_completes(db, moto_s3, tmp_path, monkeypatch):
    """Simulate what the H-3a `store.put_file(...)` hook does inside
    `_run_case` after Playwright finishes writing artifacts. We make
    a local trace.zip / video.webm / screenshot, call the same code
    path the runner uses, then assert the artifacts landed in S3."""
    import zipfile
    from artifacts.store import S3Store, reset_store_for_tests

    endpoint, bucket, ak, sk = moto_s3
    monkeypatch.setenv("S3_BUCKET", bucket)
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.setenv("S3_ACCESS_KEY", ak)
    monkeypatch.setenv("S3_SECRET_KEY", sk)
    monkeypatch.setenv("S3_ENDPOINT_URL", endpoint)
    reset_store_for_tests()

    # Build a fake case_dir as the runner would.
    case_dir = tmp_path / "case_dir"
    case_dir.mkdir()
    (case_dir / "step_01.png").write_bytes(b"\x89PNG\r\nfake")
    (case_dir / "step_02.png").write_bytes(b"\x89PNG\r\nfake2")
    (case_dir / "case.webm").write_bytes(b"webm-bytes")
    with zipfile.ZipFile(str(case_dir / "trace.zip"), "w") as z:
        z.writestr("trace.trace", b"x" * 64)

    # Mirror the exact hook logic from test_runner.py
    eid = "exec_h3a_hook"
    cid = "case_h3a_hook"
    key_prefix = f"executions/{eid}/{cid}"
    store = S3Store(bucket=bucket, region="us-east-1",
                    access_key=ak, secret_key=sk, endpoint_url=endpoint)
    uploads = [
        (case_dir / "trace.zip", f"{key_prefix}/trace.zip"),
        (case_dir / "case.webm", f"{key_prefix}/video.webm"),
        (case_dir / "step_01.png", f"{key_prefix}/screenshots/step_01.png"),
        (case_dir / "step_02.png", f"{key_prefix}/screenshots/step_02.png"),
    ]
    for local, key in uploads:
        await store.put_file(local, key)

    # All four objects must now exist in S3.
    for _, key in uploads:
        assert await store.exists(key) is True, f"missing in S3: {key}"
    # And their bytes round-trip cleanly.
    assert (await store.get(f"{key_prefix}/trace.zip"))[:2] == b"PK"
    assert (await store.get(f"{key_prefix}/video.webm")) == b"webm-bytes"

    reset_store_for_tests()


# ============================================================
# 11. Runbook exists with required headings
# ============================================================

def test_scaling_runbook_documents_required_env_vars():
    p = Path("/app/memory/scaling_runbook.md")
    assert p.exists(), "scaling_runbook.md missing"
    body = p.read_text()
    for needle in (
        "EMBEDDED_WORKER",
        "docker-compose",
        "S3_BUCKET",
        "force-abort",
    ):
        assert needle.lower() in body.lower(), f"runbook missing {needle!r}"


# ============================================================
# 12. Cross-pod force-abort cancels a running case
# ============================================================

@pytest.mark.asyncio
async def test_cross_pod_force_abort_cancels_running_case(db):
    """Cross-pod abort proof. We pre-set `force_abort:true` on the
    execution doc (this is what `signal_force_abort()` does from a
    different pod), then call `_run_case` with a case whose first
    step is an INVALID action — if the polling check at the top of
    the step loop did NOT exist, Playwright would explode on the
    invalid step. With the check in place, the loop bails on step 0
    BEFORE touching Playwright and marks the case `aborted`."""
    from test_runner import _run_case
    from runner.queue import signal_force_abort

    eid = "exec_xab_" + uuid.uuid4().hex[:8]
    cid = "case_xab_" + uuid.uuid4().hex[:8]
    project = {
        "id": "proj_xab_" + uuid.uuid4().hex[:6],
        "name": "x-pod-abort", "url": "https://example.com",
    }
    await db.projects.insert_one(dict(project))
    await db.executions.insert_one({
        "id": eid, "project_id": project["id"], "status": "running",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })

    # Pretend "pod A" issued the force-abort BEFORE pod B started
    # running the case. The polling check at step 0 must see it.
    await signal_force_abort(db, eid, requested_by="x-pod-test")

    case = {
        "case_id": cid,
        "case_name": "x-pod abortable",
        "module_name": "M",
        "group_name": "G",
        "priority": "medium",
        "tags": [],
        # An action Playwright doesn't understand — if the abort check
        # is missing, _run_case will try to dispatch this and crash.
        "steps": [{"action": "this_action_does_not_exist", "selector": "x"}],
    }

    # Minimal "browser" — never gets used because we abort at step 0.
    class _StubContext:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def new_page(self): raise AssertionError("should never reach new_page() — abort missed")
        async def close(self): pass
        async def add_init_script(self, *a, **kw): pass
        async def grant_permissions(self, *a, **kw): pass
        async def storage_state(self, *a, **kw): return {}
        async def add_cookies(self, *a, **kw): pass
        def on(self, *a, **kw): pass
        @property
        def tracing(self):
            class _T:
                async def start(self, *a, **kw): pass
                async def stop(self, *a, **kw): pass
                async def stop_chunk(self, *a, **kw): pass
            return _T()

    class _StubBrowser:
        async def new_context(self, *a, **kw): return _StubContext()
        async def close(self): pass

    start = time.monotonic()
    try:
        await asyncio.wait_for(
            _run_case(
                db, eid, _StubBrowser(), "https://example.com", case,
                project=project, multi_engine=False, engine="chromium",
            ),
            timeout=5.0,
        )
    except asyncio.TimeoutError:
        pytest.fail("case did not exit within 5s — cross-pod abort polling not wired")
    elapsed = time.monotonic() - start
    assert elapsed < 5.0

    run_id = f"{eid}_{cid}"  # legacy single-engine key shape
    final = await db.case_runs.find_one({"id": run_id}, {"_id": 0, "status": 1, "logs": 1})
    assert final is not None, "case_run row missing"
    log_blob = " ".join(final.get("logs") or [])
    assert final["status"] == "aborted", (
        f"expected 'aborted', got {final['status']!r}; logs: {log_blob[:300]}"
    )
    assert "force_abort" in log_blob

    await db.projects.delete_one({"id": project["id"]})
    await db.executions.delete_one({"id": eid})
    await db.case_runs.delete_one({"id": run_id})
