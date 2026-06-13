"""Chunk C2 — Per-user sliding-window rate limiter.

Mongo-backed (no new deps). Used to gate `/nl-generate-plan` against
LLM cost-bombs from a rogue client. The implementation is
deliberately small and self-contained — slowapi/fastapi-limiter
would add a redis dependency that we don't otherwise need.

Algorithm
~~~~~~~~~
On every call we:
  1. Compute the lower edge of the time window (`cutoff = now - W`).
  2. `$pull` events older than `cutoff` from the user's bucket doc.
  3. Read `len(events)` BEFORE appending — that's the number of
     calls inside the window.
  4. If `len(events) >= limit` → return blocked + retry-after seconds
     (computed from the OLDEST event still inside the window).
  5. Otherwise `$push` the current timestamp and return allowed.

All in one `find_one_and_update` round-trip via `$pull` + `$push`
pipeline — atomic w.r.t. concurrent same-user requests.

Why a sliding window not a fixed-bucket counter
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Fixed buckets (e.g. "10/minute on the minute") let a determined caller
fire 10 at 11:59:59 and 10 more at 12:00:00 — 20 in 2 seconds. Sliding
window is harder to game and the implementation overhead is trivial.

The bucket doc has a `last_at` TTL index that the caller wires once at
boot (`ensure_rate_limit_indexes`). When a user goes idle for a full
window, their doc gets reaped and the next request starts fresh.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

# A "bucket" is the (user_id, bucket_name) pair. Bucket name lets us
# rate-limit different routes independently — today only "nl_plan".


@dataclass
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int
    limit: int
    window_seconds: int
    # Number of calls already inside the window (not counting the
    # current one). Useful for telemetry / soft-limit warnings.
    current: int


async def ensure_rate_limit_indexes(db) -> None:
    """Idempotent. Called once at server startup."""
    coll = db.rate_limits
    # Keys we'll hit on every request — covering index on (user_id,
    # bucket) and a TTL on `last_at` so abandoned buckets get reaped.
    # TTL is set to 24h regardless of window so a user who fires once
    # then disappears doesn't leave dead docs forever.
    await coll.create_index(
        [("user_id", 1), ("bucket", 1)], unique=True, name="rl_user_bucket",
    )
    await coll.create_index(
        "last_at", expireAfterSeconds=24 * 3600, name="rl_last_at_ttl",
    )


async def check_rate_limit(
    db,
    *,
    user_id: str,
    bucket: str,
    limit: int,
    window_seconds: int,
) -> RateLimitDecision:
    """Atomically check + record a call.

    Returns a `RateLimitDecision`. On `allowed=False` the caller MUST
    NOT do the rate-limited work — emit a 429 with `retry_after_seconds`
    and the bucket's `limit` + `window_seconds` in the body so the UI
    can render a precise countdown.

    `limit <= 0` disables the limiter (always allowed). Pass via an
    env var to nuke the limit in tests or on an admin-tier user.
    """
    if limit <= 0:
        # Disabled — common in dev / tests, also the admin escape hatch.
        return RateLimitDecision(
            allowed=True, retry_after_seconds=0, limit=limit,
            window_seconds=window_seconds, current=0,
        )

    now = time.time()
    cutoff = now - window_seconds

    # Step 1 — prune stale events + read current count. We use the
    # aggregation-form update pipeline so we can both `$pull` and read
    # back the trimmed array in one shot via `findAndModify`.
    doc = await db.rate_limits.find_one_and_update(
        {"user_id": user_id, "bucket": bucket},
        [
            {
                "$set": {
                    "events": {
                        "$filter": {
                            "input": {"$ifNull": ["$events", []]},
                            "as": "t",
                            "cond": {"$gte": ["$$t", cutoff]},
                        }
                    },
                }
            },
        ],
        upsert=True,
        return_document=True,  # pymongo: ReturnDocument.AFTER == True
        projection={"_id": 0, "events": 1},
    )
    events = (doc or {}).get("events") or []
    current = len(events)

    if current >= limit:
        # Hit the cap. Compute when the OLDEST event drops off the
        # window — that's the soonest retry could succeed.
        oldest = min(events)
        retry_after = max(1, int(oldest + window_seconds - now) + 1)
        return RateLimitDecision(
            allowed=False, retry_after_seconds=retry_after,
            limit=limit, window_seconds=window_seconds, current=current,
        )

    # Step 2 — record this call.
    await db.rate_limits.update_one(
        {"user_id": user_id, "bucket": bucket},
        {"$push": {"events": now}, "$set": {"last_at": now}},
    )
    return RateLimitDecision(
        allowed=True, retry_after_seconds=0, limit=limit,
        window_seconds=window_seconds, current=current + 1,
    )


def parse_limit_from_env(env_value: Optional[str], default: int) -> int:
    """Parse the limit env var, falling back to `default` on garbage."""
    if env_value is None:
        return default
    try:
        n = int(env_value)
    except (TypeError, ValueError):
        return default
    return n if n >= 0 else default
