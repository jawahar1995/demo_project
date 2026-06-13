"""Background scheduler: triggers recurring executions per project schedule."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

SCHEDULE_INTERVALS = {
    "off": None,
    "hourly": timedelta(hours=1),
    "every6h": timedelta(hours=6),
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def compute_next_run(schedule: str, last: datetime = None) -> str:
    interval = SCHEDULE_INTERVALS.get(schedule)
    if not interval:
        return None
    base = last or now_utc()
    return (base + interval).isoformat()


async def scheduler_loop(db, run_execution_for_project):
    """Forever loop: every minute scan projects and trigger overdue runs."""
    await asyncio.sleep(5)
    while True:
        try:
            now = now_utc()
            cursor = db.projects.find(
                {"schedule": {"$exists": True, "$nin": ["", "off", None]}},
                {"_id": 0},
            )
            projects = await cursor.to_list(500)
            for p in projects:
                schedule = p.get("schedule") or "off"
                if schedule not in SCHEDULE_INTERVALS or schedule == "off":
                    continue
                next_run = parse_iso(p.get("next_scheduled_run_at"))
                if next_run is None:
                    # bootstrap a future schedule and skip immediate run
                    await db.projects.update_one(
                        {"id": p["id"]},
                        {"$set": {"next_scheduled_run_at": compute_next_run(schedule)}},
                    )
                    continue
                if now < next_run:
                    continue
                # overdue → run
                logger.info(f"Scheduler triggering project {p['id']} ({schedule})")
                try:
                    await run_execution_for_project(p["id"], trigger="schedule")
                except Exception as e:
                    logger.error(f"Scheduler run failed for {p['id']}: {e}")
                await db.projects.update_one(
                    {"id": p["id"]},
                    {
                        "$set": {
                            "last_scheduled_run_at": now.isoformat(),
                            "next_scheduled_run_at": compute_next_run(schedule, now),
                        }
                    },
                )
        except Exception as e:
            logger.exception(f"Scheduler loop error: {e}")
        await asyncio.sleep(60)


# ---- Phase 9.4 — Abandoned invite cleanup --------------------------


async def cleanup_expired_invites(db) -> int:
    """Mark `pending` invites whose `expires_at` has passed as `expired`.

    Returns the number of rows flipped. Idempotent — invites already
    in a non-pending status are untouched. Safe to call ad-hoc from
    tests; the cron loop just wraps this on a 24 h schedule.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    r = await db.org_invites.update_many(
        {"status": "pending", "expires_at": {"$lt": now_iso}},
        {"$set": {"status": "expired", "expired_at": now_iso}},
    )
    expired = int(getattr(r, "modified_count", 0) or 0)
    if expired:
        logger.info(f"[invite_cleanup] expired={expired}")
    return expired


async def invite_cleanup_loop(db):
    """Forever loop: once every 24 hours, sweep expired invites."""
    # First sweep is delayed 60s after boot so we don't compete with
    # the scheduler/migration churn during startup.
    await asyncio.sleep(60)
    while True:
        try:
            await cleanup_expired_invites(db)
        except Exception as e:
            logger.exception(f"invite_cleanup loop error: {e}")
        await asyncio.sleep(24 * 60 * 60)
