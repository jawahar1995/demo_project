"""Database migration runner.

Scans the migrations/ directory for .py files, checks which have been
applied (via the db._migrations collection), and runs unapplied ones in
sorted order. Call `await run_migrations(db)` once during server startup.
"""
from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

logger = logging.getLogger("greenlight.migrations")

MIGRATIONS_DIR = Path(__file__).parent


async def run_migrations(db):
    coll = db["_migrations"]
    await _ensure_indexes(db)

    applied = set()
    async for doc in coll.find({}, {"_id": 0, "name": 1}):
        applied.add(doc["name"])

    files = sorted(
        f for f in MIGRATIONS_DIR.glob("*.py")
        if f.name not in ("runner.py", "__init__.py")
    )

    ran = 0
    for f in files:
        name = f.stem
        if name in applied:
            continue

        try:
            spec = importlib.util.spec_from_file_location(name, f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            if hasattr(mod, "up"):
                await mod.up(db)
            else:
                logger.warning("Migration %s has no up() function — skipping", name)
                continue

            await coll.insert_one({
                "name": name,
                "applied_at": _now_iso(),
            })
            ran += 1
            logger.info("Applied migration: %s", name)
        except Exception:
            logger.exception("Migration %s failed", name)
            raise

    if ran == 0:
        logger.info("No new migrations to apply (already applied: %d)", len(applied))
    return ran


async def _ensure_indexes(db):
    try:
        await db["_migrations"].create_index("name", unique=True, background=True)
    except Exception:
        pass


def _now_iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
