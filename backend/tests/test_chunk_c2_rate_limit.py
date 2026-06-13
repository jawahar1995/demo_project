"""Chunk C2 — Rate limiter unit tests.

Pure-Python; exercises `backend/rate_limit.py` against a tiny
in-memory Mongo shim so the sliding-window algorithm is validated
without spinning the real driver.
"""
from __future__ import annotations

import time

import pytest

# Chunk C2 — fast unit lane.
pytestmark = pytest.mark.unit

from rate_limit import (
    check_rate_limit,
    parse_limit_from_env,
    RateLimitDecision,
)


# ─────────────────────────────────────────────────────────────────────
# Tiny async Mongo shim — only the surface we actually call.
# ─────────────────────────────────────────────────────────────────────

class FakeColl:
    def __init__(self):
        self.docs: dict = {}  # keyed by (user_id, bucket) tuple

    def _key(self, q):
        return (q["user_id"], q["bucket"])

    async def find_one_and_update(
        self, query, pipeline, *, upsert=False, return_document=True, projection=None,
    ):
        key = self._key(query)
        doc = self.docs.get(key)
        if doc is None and upsert:
            doc = {"user_id": query["user_id"], "bucket": query["bucket"], "events": []}
            self.docs[key] = doc
        if doc is None:
            return None
        # Pipeline form: list of {"$set": {"events": {"$filter": ...}}}
        # We only emit one $filter pipeline so honour it literally.
        for stage in pipeline:
            if "$set" in stage:
                for field, expr in stage["$set"].items():
                    if isinstance(expr, dict) and "$filter" in expr:
                        flt = expr["$filter"]
                        # `$ifNull: [<events>, []]` resolves to current array.
                        events = doc.get("events") or []
                        cond = flt["cond"]
                        # cond is `{"$gte": ["$$t", cutoff]}` — extract cutoff.
                        cutoff = cond["$gte"][1]
                        doc[field] = [t for t in events if t >= cutoff]
                    else:
                        doc[field] = expr
        return dict(doc) if return_document else None

    async def update_one(self, query, update):
        key = self._key(query)
        doc = self.docs.setdefault(
            key, {"user_id": query["user_id"], "bucket": query["bucket"], "events": []},
        )
        if "$push" in update:
            for f, v in update["$push"].items():
                doc.setdefault(f, []).append(v)
        if "$set" in update:
            for f, v in update["$set"].items():
                doc[f] = v


class FakeDB:
    def __init__(self):
        self.rate_limits = FakeColl()


# ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_first_call_inside_limit_is_allowed():
    db = FakeDB()
    d = await check_rate_limit(
        db, user_id="u1", bucket="nl_plan", limit=10, window_seconds=60,
    )
    assert d.allowed is True
    assert d.current == 1
    assert d.retry_after_seconds == 0


@pytest.mark.asyncio
async def test_eleventh_call_in_window_is_blocked():
    db = FakeDB()
    for i in range(10):
        d = await check_rate_limit(
            db, user_id="u1", bucket="nl_plan", limit=10, window_seconds=60,
        )
        assert d.allowed, f"call {i+1} should still be allowed"
    blocked = await check_rate_limit(
        db, user_id="u1", bucket="nl_plan", limit=10, window_seconds=60,
    )
    assert blocked.allowed is False
    assert blocked.retry_after_seconds >= 1
    assert blocked.limit == 10
    assert blocked.window_seconds == 60


@pytest.mark.asyncio
async def test_separate_users_have_separate_buckets():
    db = FakeDB()
    for _ in range(10):
        await check_rate_limit(db, user_id="u1", bucket="nl_plan", limit=10, window_seconds=60)
    # u2 should NOT be affected by u1 burning their cap.
    d = await check_rate_limit(
        db, user_id="u2", bucket="nl_plan", limit=10, window_seconds=60,
    )
    assert d.allowed is True


@pytest.mark.asyncio
async def test_limit_zero_means_disabled():
    """Admin escape hatch + dev / test override."""
    db = FakeDB()
    for _ in range(100):
        d = await check_rate_limit(
            db, user_id="u1", bucket="nl_plan", limit=0, window_seconds=60,
        )
        assert d.allowed is True


@pytest.mark.asyncio
async def test_window_slides_so_old_events_drop_off():
    db = FakeDB()
    # Plant 10 stale events well outside the window.
    coll = db.rate_limits
    coll.docs[("u1", "nl_plan")] = {
        "user_id": "u1", "bucket": "nl_plan",
        "events": [time.time() - 3600 for _ in range(10)],
    }
    # New call should be allowed — every prior event is outside 60s.
    d = await check_rate_limit(
        db, user_id="u1", bucket="nl_plan", limit=10, window_seconds=60,
    )
    assert d.allowed is True
    assert d.current == 1


def test_parse_limit_from_env_defaults_on_garbage():
    assert parse_limit_from_env(None, 10) == 10
    assert parse_limit_from_env("", 10) == 10
    assert parse_limit_from_env("not-a-number", 10) == 10
    assert parse_limit_from_env("-1", 10) == 10
    assert parse_limit_from_env("0", 10) == 0  # explicit disable allowed
    assert parse_limit_from_env("25", 10) == 25


def test_rate_limit_decision_is_a_simple_dataclass():
    d = RateLimitDecision(
        allowed=False, retry_after_seconds=42, limit=10,
        window_seconds=60, current=10,
    )
    assert d.retry_after_seconds == 42
    assert d.limit == 10
    assert d.current == 10
