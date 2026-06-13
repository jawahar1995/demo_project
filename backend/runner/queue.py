"""Phase H-3b — Mongo-backed execution queue + worker pool.

Two-tier deployment shape:

    API tier (FastAPI)            Worker tier (worker_main.py)
        |                                |
        |  POST /execute                 |  poll execution_queue
        |  → enqueue(eid)                |  → atomic claim
        |                                |  → execute_test_plan(...)
        |  SSE /events ←─── change-stream watcher ───→ execution_events
        |                                |
        +------- Mongo + ArtifactStore (shared) ------+

Default mode is `EMBEDDED_WORKER=true` — single-pod dev/preview: the
API process *itself* runs an in-process worker loop that drains the
queue, so the legacy behaviour (one container does everything) is
preserved bit-for-bit. Toggle off for multi-pod prod.

Collections:
  - execution_queue: {id, execution_id, project_id, claimed_by_worker_id,
                       claimed_at, heartbeat_at, status, retry_count, created_at}
  - workers:         {id, hostname, pid, started_at, last_heartbeat,
                       capabilities, parallelism, status}
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger("greenlight.queue")

# ---- knobs ----
HEARTBEAT_SEC = 15
LEASE_STALE_SEC = 90       # claims older than this can be reclaimed
POLL_INTERVAL_SEC = 1.0
FORCE_ABORT_POLL_SEC = 2.0  # workers check force_abort flag every 2s


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_embedded_worker_mode() -> bool:
    """Default TRUE so existing single-pod deployments keep working.
    Set EMBEDDED_WORKER=false in multi-pod prod to disable the
    in-process worker loop."""
    return (os.environ.get("EMBEDDED_WORKER") or "true").strip().lower() != "false"


# ============================================================
# Indexes — called from server.py startup
# ============================================================

async def ensure_indexes(db) -> None:
    await db.execution_queue.create_index("status")
    await db.execution_queue.create_index([("status", 1), ("created_at", 1)])
    # v1.1.0 — priority-aware claim path (PRO runs jump the line).
    await db.execution_queue.create_index(
        [("status", 1), ("priority", -1), ("created_at", 1)],
        name="claim_priority",
    )
    await db.execution_queue.create_index("execution_id", unique=True)
    await db.execution_queue.create_index("heartbeat_at")
    await db.workers.create_index("id", unique=True)
    await db.workers.create_index("last_heartbeat")


# v1.1.0 — queue priority. PRO subscribers' runs are claimed before
# free-tier runs when capacity is constrained; within a tier it stays
# strict FIFO. Mirrors `routes/billing._is_pro_prefs` (duplicated here
# because routes must stay importable without the runner and vice
# versa — keep the two in sync).
PRIORITY_FREE = 0
PRIORITY_PRO = 10
_PRO_ACTIVE_STATUSES = frozenset({"active", "trialing", "past_due", "canceling"})


async def resolve_queue_priority(db, execution_id: str) -> int:
    try:
        e = await db.executions.find_one(
            {"id": execution_id}, {"_id": 0, "owner_id": 1, "triggered_by": 1},
        ) or {}
        uid = e.get("owner_id") or e.get("triggered_by")
        if not uid:
            return PRIORITY_FREE
        prefs = await db.user_prefs.find_one(
            {"user_id": uid}, {"_id": 0, "plan": 1, "stripe_status": 1},
        ) or {}
        plan = (prefs.get("plan") or "free").strip().lower()
        status = (prefs.get("stripe_status") or "").strip().lower()
        return PRIORITY_PRO if (plan == "pro" and status in _PRO_ACTIVE_STATUSES) else PRIORITY_FREE
    except Exception:  # noqa: BLE001 — priority is best-effort, never block enqueue
        return PRIORITY_FREE


# ============================================================
# Enqueue (called from /execute)
# ============================================================

async def enqueue_execution(
    db,
    execution_id: str,
    project_id: str,
    plan_id: Optional[str] = None,
    parallelism: Optional[int] = None,
    requested_engines: Optional[list] = None,
    override_url: Optional[str] = None,
    payload: Optional[Dict[str, Any]] = None,
) -> dict:
    """Idempotent enqueue: returns the existing row if `execution_id`
    is already queued. The unique index on `execution_id` is the
    enforcement layer.

    Phase 7.5 — capture the caller's ``request_id`` ContextVar at
    enqueue time and persist it on the row. The worker rebinds it
    when the row is picked up so log lines emitted while running the
    queued job carry the same ``request_id`` as the HTTP request
    that enqueued it. ``request_id == "-"`` when enqueued outside
    request scope (e.g. cron/digest).
    """
    try:
        from logging_config import request_id_var
        rid = request_id_var.get()
    except Exception:  # noqa: BLE001
        rid = "-"
    priority = await resolve_queue_priority(db, execution_id)
    row = {
        "id": "q_" + uuid.uuid4().hex[:12],
        "execution_id": execution_id,
        "project_id": project_id,
        "plan_id": plan_id,
        "parallelism": parallelism,
        "requested_engines": requested_engines or [],
        "override_url": override_url,
        "payload": payload or {},
        "claimed_by_worker_id": None,
        "claimed_at": None,
        "heartbeat_at": None,
        "status": "queued",
        "priority": priority,
        "retry_count": 0,
        "created_at": _now_iso(),
        "request_id": rid,
    }
    try:
        await db.execution_queue.insert_one(dict(row))
    except Exception:  # noqa: BLE001
        # Duplicate execution_id → return the existing row.
        existing = await db.execution_queue.find_one(
            {"execution_id": execution_id}, {"_id": 0},
        )
        if existing:
            return existing
        raise
    row.pop("_id", None)
    return row


# ============================================================
# Atomic claim (called from worker loop)
# ============================================================

async def claim_next(db, worker_id: str) -> Optional[dict]:
    """Atomically claim the oldest queued OR stale-claimed row. Uses
    `find_one_and_update` with `claimed_by_worker_id IS NULL OR
    heartbeat older than LEASE_STALE_SEC`. Returns the claimed row
    or None if the queue is empty.
    """
    stale_cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=LEASE_STALE_SEC)
    ).isoformat()
    now_iso = _now_iso()
    row = await db.execution_queue.find_one_and_update(
        {
            "status": {"$in": ["queued", "claimed"]},
            "$or": [
                {"claimed_by_worker_id": None},
                {"heartbeat_at": {"$lt": stale_cutoff}},
            ],
        },
        {
            "$set": {
                "status": "claimed",
                "claimed_by_worker_id": worker_id,
                "claimed_at": now_iso,
                "heartbeat_at": now_iso,
            },
            "$inc": {"retry_count": 1},
        },
        # PRO first, then strict FIFO within a tier. Legacy rows with
        # no priority field sort as null (lowest) — same as free tier.
        sort=[("priority", -1), ("created_at", 1)],
        return_document=True,
        projection={"_id": 0},
    )
    return row


async def heartbeat_claim(db, queue_row_id: str) -> None:
    await db.execution_queue.update_one(
        {"id": queue_row_id},
        {"$set": {"heartbeat_at": _now_iso()}},
    )


async def complete_claim(db, queue_row_id: str, status: str = "completed", error: Optional[str] = None) -> None:
    update: Dict[str, Any] = {
        "status": status,
        "finished_at": _now_iso(),
    }
    if error:
        update["error"] = error
    await db.execution_queue.update_one(
        {"id": queue_row_id}, {"$set": update},
    )


# ============================================================
# Worker registration + heartbeat
# ============================================================

def make_worker_id() -> str:
    return f"wrk_{socket.gethostname()}_{os.getpid()}_{uuid.uuid4().hex[:6]}"


async def register_worker(
    db,
    worker_id: str,
    parallelism: int,
    capabilities: list,
    embedded: bool = False,
) -> dict:
    doc = {
        "id": worker_id,
        "hostname": socket.gethostname(),
        "pid": os.getpid(),
        "started_at": _now_iso(),
        "last_heartbeat": _now_iso(),
        "capabilities": capabilities,
        "parallelism": parallelism,
        "embedded": embedded,
        "status": "alive",
    }
    await db.workers.update_one(
        {"id": worker_id},
        {"$set": doc, "$setOnInsert": {"created_at": _now_iso()}},
        upsert=True,
    )
    return doc


async def worker_heartbeat(db, worker_id: str) -> None:
    await db.workers.update_one(
        {"id": worker_id},
        {"$set": {"last_heartbeat": _now_iso(), "status": "alive"}},
    )


async def deregister_worker(db, worker_id: str) -> None:
    await db.workers.update_one(
        {"id": worker_id}, {"$set": {"status": "stopped", "stopped_at": _now_iso()}},
    )


# ============================================================
# Force-abort propagation (called from API)
# ============================================================

async def signal_force_abort(db, execution_id: str, requested_by: Optional[str] = None) -> None:
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "force_abort": True,
            "force_abort_requested_at": _now_iso(),
            "force_abort_requested_by": requested_by,
        }},
    )


async def is_force_aborted(db, execution_id: str) -> bool:
    doc = await db.executions.find_one(
        {"id": execution_id}, {"_id": 0, "force_abort": 1},
    )
    return bool(doc and doc.get("force_abort"))


# ============================================================
# Worker pool health snapshot (Settings UI / admin endpoint)
# ============================================================

async def pool_snapshot(db) -> dict:
    alive_cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=LEASE_STALE_SEC)
    ).isoformat()
    alive = await db.workers.count_documents({"last_heartbeat": {"$gte": alive_cutoff}, "status": "alive"})
    total_workers = await db.workers.count_documents({})
    queue_depth = await db.execution_queue.count_documents({"status": "queued"})
    in_progress = await db.execution_queue.count_documents({"status": "claimed"})
    oldest = await db.execution_queue.find_one(
        {"status": "queued"}, sort=[("created_at", 1)], projection={"_id": 0, "created_at": 1, "execution_id": 1},
    )
    workers_list = []
    async for w in db.workers.find(
        {"status": "alive"},
        {"_id": 0, "id": 1, "hostname": 1, "pid": 1, "parallelism": 1,
         "capabilities": 1, "embedded": 1, "last_heartbeat": 1},
    ).sort([("last_heartbeat", -1)]).limit(50):
        workers_list.append(w)
    total_parallelism = sum(w.get("parallelism") or 0 for w in workers_list)
    return {
        "embedded_worker_mode": is_embedded_worker_mode(),
        "alive_worker_count": alive,
        "total_worker_count": total_workers,
        "queue_depth": queue_depth,
        "in_progress": in_progress,
        "oldest_queued_execution_id": oldest.get("execution_id") if oldest else None,
        "oldest_queued_at": oldest.get("created_at") if oldest else None,
        "total_parallelism": total_parallelism,
        "workers": workers_list,
    }


# ============================================================
# Worker main loop (used by both standalone worker_main.py and
# the embedded asyncio task in server.py)
# ============================================================

class WorkerLoop:
    """Single-process worker loop. Polls the queue, claims an
    execution, dispatches to `test_runner.execute_test_plan`, heart-
    beats, releases on completion/failure. Can run inside the API
    process (embedded mode) or in a dedicated `worker_main.py` pod.
    """

    def __init__(
        self,
        db,
        worker_id: Optional[str] = None,
        parallelism: int = 4,
        embedded: bool = False,
    ) -> None:
        self.db = db
        self.worker_id = worker_id or make_worker_id()
        self.parallelism = parallelism
        self.embedded = embedded
        self._stop = asyncio.Event()
        self._in_flight: Dict[str, asyncio.Task] = {}
        self._heartbeat_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        await register_worker(
            self.db, self.worker_id, self.parallelism,
            capabilities=["chromium", "firefox", "webkit"],
            embedded=self.embedded,
        )
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        logger.info(
            "WorkerLoop start: id=%s parallelism=%d embedded=%s",
            self.worker_id, self.parallelism, self.embedded,
        )
        try:
            await self._main_loop()
        finally:
            await deregister_worker(self.db, self.worker_id)
            if self._heartbeat_task:
                self._heartbeat_task.cancel()

    def stop(self) -> None:
        self._stop.set()

    async def _heartbeat_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await worker_heartbeat(self.db, self.worker_id)
                # Heartbeat in-flight claims so they don't go stale.
                for qrow_id in list(self._in_flight.keys()):
                    await heartbeat_claim(self.db, qrow_id)
            except Exception:  # noqa: BLE001
                logger.exception("heartbeat failed (continuing)")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=HEARTBEAT_SEC)
            except asyncio.TimeoutError:
                pass

    async def _main_loop(self) -> None:
        while not self._stop.is_set():
            try:
                if len(self._in_flight) >= self.parallelism:
                    await asyncio.sleep(POLL_INTERVAL_SEC)
                    self._reap_finished()
                    continue
                row = await claim_next(self.db, self.worker_id)
                if row is None:
                    await asyncio.sleep(POLL_INTERVAL_SEC)
                    continue
                self._dispatch(row)
            except Exception:  # noqa: BLE001
                logger.exception("main loop tick failed")
                await asyncio.sleep(POLL_INTERVAL_SEC)
            self._reap_finished()

    def _reap_finished(self) -> None:
        done_keys = [k for k, t in self._in_flight.items() if t.done()]
        for k in done_keys:
            self._in_flight.pop(k, None)

    def _dispatch(self, row: dict) -> None:
        task = asyncio.create_task(self._run_one(row))
        self._in_flight[row["id"]] = task

    async def _run_one(self, row: dict) -> None:
        eid = row["execution_id"]
        # Phase 7.5 — rebind the enqueuer's request_id so every log
        # line emitted while running this queued job carries the same
        # id as the HTTP request that originally enqueued it.
        rid = row.get("request_id") or "-"
        rid_token = None
        if rid and rid != "-":
            try:
                from logging_config import request_id_var
                rid_token = request_id_var.set(rid)
            except Exception:  # noqa: BLE001
                rid_token = None
        try:
            from test_runner import execute_test_plan
            project = await self.db.projects.find_one(
                {"id": row["project_id"]}, {"_id": 0},
            )
            if not project:
                await complete_claim(self.db, row["id"], "failed",
                                     error=f"project missing: {row['project_id']}")
                try:
                    await self.db.executions.update_one(
                        {"id": eid},
                        {"$set": {
                            "status": "failed",
                            "error": f"project missing: {row['project_id']}",
                            "finished_at": _now_iso(),
                        }},
                    )
                except Exception:
                    pass
                return
            plan_id = row.get("plan_id")
            plan = None
            if plan_id:
                plan = await self.db.test_plans.find_one({"id": plan_id}, {"_id": 0})
            if not plan:
                plan = project.get("test_plan") or {"modules": []}
            await execute_test_plan(
                self.db, eid, project, plan,
                parallelism=row.get("parallelism"),
                requested_engines=row.get("requested_engines") or None,
                override_url=row.get("override_url"),
            )
            await complete_claim(self.db, row["id"], "completed")
        except Exception as e:  # noqa: BLE001
            logger.exception("execution %s failed in worker loop", eid)
            await complete_claim(self.db, row["id"], "failed", error=str(e))
            try:
                await self.db.executions.update_one(
                    {"id": eid},
                    {"$set": {
                        "status": "failed",
                        "error": str(e)[:500],
                        "finished_at": _now_iso(),
                    }},
                )
            except Exception:
                pass
        finally:
            if rid_token is not None:
                try:
                    from logging_config import request_id_var
                    request_id_var.reset(rid_token)
                except Exception:  # noqa: BLE001
                    pass


# ============================================================
# v1.1.0 — in-process worker pool autoscaler
# ============================================================

# Pool knobs. Defaults preserve the previous one-loop behaviour at
# rest while letting the deployment absorb bursts: extra loops spin up
# only when the queue backs up, and idle loops above the floor retire
# after a cooldown. "Initially N=2 or 3" per product direction — cap
# via WORKER_POOL_MAX.
POOL_SUPERVISE_INTERVAL_SEC = 5.0
POOL_SCALE_DOWN_IDLE_SEC = 120.0


def _pool_env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(os.environ.get(name) or default)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


class WorkerPoolManager:
    """Maintains between `min_workers` and `max_workers` WorkerLoops in
    THIS process, scaling on queue pressure.

    Scale up: queued rows exist AND every running loop is at its
    parallelism cap. Scale down: queue empty AND a loop above the floor
    has been idle for POOL_SCALE_DOWN_IDLE_SEC.

    Each loop registers as its own row in `workers`, so the admin
    Workers panel shows the pool breathing. For multi-POD scaling use
    EMBEDDED_WORKER=false + worker_main.py replicas as before — this
    class is the single-deployment answer ("N ready browser workers
    without running k8s").
    """

    def __init__(
        self,
        db,
        min_workers: Optional[int] = None,
        max_workers: Optional[int] = None,
        parallelism: Optional[int] = None,
        embedded: bool = True,
    ) -> None:
        self.db = db
        self.min_workers = min_workers if min_workers is not None else _pool_env_int("WORKER_POOL_MIN", 1, 1, 8)
        self.max_workers = max_workers if max_workers is not None else _pool_env_int("WORKER_POOL_MAX", 3, 1, 8)
        if self.max_workers < self.min_workers:
            self.max_workers = self.min_workers
        self.parallelism = parallelism if parallelism is not None else _pool_env_int("WORKER_PARALLELISM", 4, 1, 16)
        self.embedded = embedded
        self._loops: list = []          # [(WorkerLoop, asyncio.Task)]
        self._idle_since: Dict[int, float] = {}  # id(loop) -> monotonic ts
        self._stop = asyncio.Event()
        self._supervisor_task: Optional[asyncio.Task] = None

    # -- lifecycle -------------------------------------------------------

    async def start(self) -> None:
        for _ in range(self.min_workers):
            self._spawn_loop()
        self._supervisor_task = asyncio.create_task(self._supervise())
        logger.info(
            "WorkerPoolManager start: min=%d max=%d parallelism=%d",
            self.min_workers, self.max_workers, self.parallelism,
        )

    def stop(self) -> None:
        self._stop.set()
        for loop, _task in self._loops:
            loop.stop()
        if self._supervisor_task:
            self._supervisor_task.cancel()

    # Back-compat with the old single-loop shutdown path.
    @property
    def worker_id(self) -> str:
        return ",".join(l.worker_id for l, _ in self._loops) or "pool-empty"

    def _spawn_loop(self) -> None:
        loop = WorkerLoop(
            self.db, parallelism=self.parallelism, embedded=self.embedded,
        )
        task = asyncio.create_task(loop.start())
        self._loops.append((loop, task))
        logger.info(
            "worker pool scale-up: %s (now %d loops)",
            loop.worker_id, len(self._loops),
        )

    # -- supervision -----------------------------------------------------

    async def _supervise(self) -> None:
        import time as _time

        while not self._stop.is_set():
            try:
                await asyncio.sleep(POOL_SUPERVISE_INTERVAL_SEC)
                # Reap crashed loops (task done while not stopping).
                self._loops = [
                    (l, t) for l, t in self._loops if not t.done()
                ]
                if len(self._loops) < self.min_workers:
                    for _ in range(self.min_workers - len(self._loops)):
                        self._spawn_loop()

                depth = await self.db.execution_queue.count_documents(
                    {"status": "queued"},
                )
                busy = sum(len(l._in_flight) for l, _ in self._loops)
                capacity = len(self._loops) * self.parallelism

                # Scale up — backlog with every slot occupied.
                if depth > 0 and busy >= capacity and len(self._loops) < self.max_workers:
                    self._spawn_loop()
                    continue

                # Scale down — track idleness per loop above the floor.
                now = _time.monotonic()
                for l, _t in self._loops:
                    key = id(l)
                    if len(l._in_flight) == 0:
                        self._idle_since.setdefault(key, now)
                    else:
                        self._idle_since.pop(key, None)
                if depth == 0 and len(self._loops) > self.min_workers:
                    for i in range(len(self._loops) - 1, -1, -1):
                        l, t = self._loops[i]
                        idle_for = now - self._idle_since.get(id(l), now)
                        if len(l._in_flight) == 0 and idle_for >= POOL_SCALE_DOWN_IDLE_SEC:
                            l.stop()
                            self._loops.pop(i)
                            self._idle_since.pop(id(l), None)
                            logger.info(
                                "worker pool scale-down: %s (now %d loops)",
                                l.worker_id, len(self._loops),
                            )
                            break  # one per tick — gentle drain
            except asyncio.CancelledError:
                return
            except Exception:  # noqa: BLE001
                logger.exception("worker pool supervisor tick failed")
