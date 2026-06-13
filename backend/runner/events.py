"""Phase B (v1.40) — Live execution event bus.

A small, in-process pub/sub keyed by execution_id. Workers + scheduler
publish typed events at each meaningful transition; SSE consumers
subscribe and stream to the browser. Events are also persisted to
`db.execution_events` (TTL: 30 days) so a late-joining client can replay
the full timeline of a finished run.

Public surface:
    EVENT_BUS                      — module-level singleton
    EVENT_BUS.publish(...)         — fire-and-forget; assigns monotonic seq
    EVENT_BUS.subscribe(execution_id) -> asyncio.Queue
    EVENT_BUS.unsubscribe(execution_id, queue)
    EVENT_BUS.start_persister(db)  — call once on app startup
    EVENT_BUS.flush_now(db)        — call on shutdown

Event shape (every event):
    {
      "execution_id": str,
      "seq": int,            # monotonic per execution
      "type": str,           # case_started | step_started | step_finished
                             # | case_finished | heal_attempt | narration
                             # | execution_started | execution_progress
                             # | execution_finished
      "ts": str,             # ISO-8601 UTC
      "payload": dict,       # type-specific fields
    }

Persistence batching: every PERSIST_INTERVAL_SECONDS (0.2 s) OR every
PERSIST_BATCH_SIZE (50) events, whichever first, the in-memory buffer
is flushed via insert_many to keep Mongo write pressure bounded.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger("greenlight.runner.events")

# Tunables
PERSIST_INTERVAL_SECONDS = 0.2
PERSIST_BATCH_SIZE = 50
SUBSCRIBER_QUEUE_MAX = 1000     # drop-oldest when slow consumer
HISTORY_REPLAY_DEFAULT = 200    # how many past events SSE replays on connect


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class _ExecutionStream:
    """Per-execution pub/sub state + monotonic seq counter."""

    def __init__(self, execution_id: str):
        self.execution_id = execution_id
        self.seq = 0
        self.subscribers: list[asyncio.Queue] = []

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq


class EventBus:
    def __init__(self) -> None:
        self._streams: Dict[str, _ExecutionStream] = {}
        self._buffer: deque = deque()      # pending Mongo writes
        self._buffer_lock = asyncio.Lock()
        self._persister_task: Optional[asyncio.Task] = None
        self._db = None  # type: ignore[assignment]
        self._shutting_down = False

    # ----- publish / subscribe -----

    def _stream(self, execution_id: str) -> _ExecutionStream:
        s = self._streams.get(execution_id)
        if s is None:
            s = _ExecutionStream(execution_id)
            self._streams[execution_id] = s
        return s

    def publish(
        self,
        execution_id: str,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Fan out an event to every live subscriber AND queue it for
        Mongo persistence. Returns the fully-formed event dict (handy
        for tests + log lines)."""
        s = self._stream(execution_id)
        now = datetime.now(timezone.utc)
        ev = {
            "execution_id": execution_id,
            "seq": s.next_seq(),
            "type": event_type,
            "ts": now.isoformat(),
            "ts_epoch": now,  # Date type — used by the 30-day TTL index
            "payload": dict(payload or {}),
        }
        # Live fan-out — never block on a slow consumer.
        for q in list(s.subscribers):
            try:
                if q.qsize() >= SUBSCRIBER_QUEUE_MAX:
                    # Slow consumer — drop oldest to make room
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(ev)
            except Exception as exc:  # noqa: BLE001
                logger.debug("subscriber drop: %s", exc)
        # Queue for persistence.
        self._buffer.append(ev)
        return ev

    async def subscribe(self, execution_id: str) -> asyncio.Queue:
        s = self._stream(execution_id)
        q: asyncio.Queue = asyncio.Queue(maxsize=SUBSCRIBER_QUEUE_MAX)
        s.subscribers.append(q)
        return q

    def unsubscribe(self, execution_id: str, q: asyncio.Queue) -> None:
        s = self._streams.get(execution_id)
        if not s:
            return
        try:
            s.subscribers.remove(q)
        except ValueError:
            pass
        # Garbage-collect empty streams once the run is finished AND no
        # one's listening.
        if not s.subscribers and s.seq > 0 and self._is_terminated(execution_id):
            self._streams.pop(execution_id, None)

    def _is_terminated(self, execution_id: str) -> bool:
        # We don't query Mongo here (sync context); the persister loop
        # handles cleanup. Cheap heuristic: caller invokes this only on
        # unsubscribe AFTER receiving execution_finished.
        return True

    # ----- persistence (background) -----

    async def start_persister(self, db) -> None:
        self._db = db
        if self._persister_task is None or self._persister_task.done():
            self._persister_task = asyncio.create_task(
                self._persister_loop(), name="event-bus-persister",
            )

    async def _persister_loop(self) -> None:
        while not self._shutting_down:
            try:
                await asyncio.sleep(PERSIST_INTERVAL_SECONDS)
                await self._flush()
            except asyncio.CancelledError:
                break
            except Exception:  # noqa: BLE001
                logger.exception("persister loop tick failed")

    async def _flush(self) -> int:
        if self._db is None or not self._buffer:
            return 0
        async with self._buffer_lock:
            batch = []
            while self._buffer and len(batch) < max(PERSIST_BATCH_SIZE * 2, 100):
                batch.append(self._buffer.popleft())
            if not batch:
                return 0
        try:
            await self._db.execution_events.insert_many(batch, ordered=False)
        except Exception:  # noqa: BLE001
            logger.exception("execution_events insert_many failed; dropped %d", len(batch))
        return len(batch)

    async def flush_now(self) -> int:
        """Force-flush remaining events. Call on app shutdown."""
        flushed = 0
        while self._buffer:
            n = await self._flush()
            flushed += n
            if n == 0:
                break
        return flushed

    async def stop(self) -> None:
        self._shutting_down = True
        if self._persister_task:
            self._persister_task.cancel()
            try:
                await self._persister_task
            except (asyncio.CancelledError, Exception):
                pass
        await self.flush_now()

    # ----- replay -----

    async def history(
        self,
        db,
        execution_id: str,
        *,
        limit: int = HISTORY_REPLAY_DEFAULT,
        after_seq: int = 0,
    ) -> list[Dict[str, Any]]:
        """Read the persisted timeline back. `after_seq` lets a client
        ask for only events newer than what they've already seen
        (resume after disconnect)."""
        q = {"execution_id": execution_id}
        if after_seq:
            q["seq"] = {"$gt": after_seq}  # type: ignore[assignment]
        # Sort by seq ascending so the client can render in order.
        # Project out `_id` AND `ts_epoch` (Date — not JSON-safe).
        cursor = db.execution_events.find(
            q, {"_id": 0, "ts_epoch": 0}
        ).sort("seq", 1)
        if limit:
            cursor = cursor.limit(limit)
        return await cursor.to_list(limit or 5000)


# Process-global singleton. `server.py` calls `EVENT_BUS.start_persister(db)`
# from a startup hook; runner workers + the SSE endpoint use it directly.
EVENT_BUS = EventBus()


# ---------------------------------------------------------------------------
# Convenience helpers — keep call-sites readable.
# ---------------------------------------------------------------------------

def publish_execution_started(execution_id: str, message: str,
                              engine: Optional[str] = None) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "execution_started", {
        "message": message,
        "engine": engine,
    })


def publish_execution_progress(execution_id: str, message: str,
                               engine: Optional[str] = None,
                               phase: Optional[str] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "message": message,
        "engine": engine,
    }
    if phase:
        payload["phase"] = phase
    return EVENT_BUS.publish(execution_id, "execution_progress", payload)


def publish_case_started(execution_id: str, case_run_id: str, case_id: str,
                          name: str, lane_index: Optional[int] = None,
                          engine: Optional[str] = None) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "case_started", {
        "case_run_id": case_run_id,
        "case_id": case_id,
        "name": name,
        "lane_index": lane_index,
        "engine": engine,
    })


def publish_case_finished(execution_id: str, case_run_id: str, case_id: str,
                           status: str, duration_ms: Optional[int] = None,
                           name: Optional[str] = None,
                           engine: Optional[str] = None) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "case_finished", {
        "case_run_id": case_run_id,
        "case_id": case_id,
        "name": name,
        "status": status,
        "duration_ms": duration_ms,
        "engine": engine,
    })


def publish_step_started(execution_id: str, case_run_id: str, step_index: int,
                          action: str, description: str,
                          engine: Optional[str] = None) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "step_started", {
        "case_run_id": case_run_id,
        "step_index": step_index,
        "action": action,
        "description": description,
        "engine": engine,
    })


def publish_step_finished(execution_id: str, case_run_id: str, step_index: int,
                           status: str, duration_ms: Optional[int] = None,
                           screenshot_url: Optional[str] = None,
                           error: Optional[str] = None,
                           engine: Optional[str] = None,
                           timing_breakdown: Optional[dict] = None,
                           visual: Optional[dict] = None,
                           visual_diff: Optional[dict] = None,
                           accessibility_audit: Optional[dict] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "case_run_id": case_run_id,
        "step_index": step_index,
        "status": status,
        "duration_ms": duration_ms,
        "screenshot_url": screenshot_url,
        "error": error,
        "engine": engine,
    }
    if timing_breakdown is not None:
        payload["timing_breakdown"] = timing_breakdown
    if visual is not None:
        payload["visual"] = visual
    if visual_diff is not None:
        payload["visual_diff"] = visual_diff
    if accessibility_audit is not None:
        payload["accessibility_audit"] = accessibility_audit
    return EVENT_BUS.publish(execution_id, "step_finished", payload)


def publish_heal_attempt(execution_id: str, case_run_id: str, original_selector: str,
                          new_selector: str, success: bool,
                          engine: Optional[str] = None) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "heal_attempt", {
        "case_run_id": case_run_id,
        "original_selector": original_selector,
        "new_selector": new_selector,
        "success": success,
        "engine": engine,
    })


def publish_narration(execution_id: str, text: str, *,
                       case_run_id: Optional[str] = None,
                       level: str = "info") -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "narration", {
        "case_run_id": case_run_id,
        "text": text,
        "level": level,
    })


def publish_execution_finished(execution_id: str, summary: Dict[str, Any]) -> Dict[str, Any]:
    return EVENT_BUS.publish(execution_id, "execution_finished", {
        "summary": summary,
    })
