"""Zombie execution reconciliation — mark stuck executions as failed on startup.

Extracted from server.py so it can be unit-tested independently.
The reconciler takes `db` as a parameter rather than relying on the
module-level global.
"""
from __future__ import annotations

import logging
from typing import List

from utils.helpers import now_iso as _now_iso

logger = logging.getLogger(__name__)


async def reconcile_zombie_executions(db) -> List[str]:
    """On boot, any execution still marked running/queued is a zombie from the
    previous process — the asyncio task died with the old pid and will never
    resume. Mark it failed so the UI stops showing a spinner forever and the
    user can re-run.

    Case runs inside a zombie execution must also be reconciled. Without
    this, a single case that was in-flight at reboot time would appear
    stuck at "running" indefinitely on the execution detail page, even
    after the parent execution flipped to failed.

    Returns the list of reconciled execution IDs (empty list if none).
    """
    zombies = await db.executions.find(
        {"status": {"$in": ["running", "queued"]}}, {"_id": 0, "id": 1}
    ).to_list(1000)
    if not zombies:
        return []

    now = _now_iso()
    ids = [z["id"] for z in zombies]

    # 1. Reconcile orphaned case_runs — any running/queued case inside a
    #    zombie execution dies with the old process and will never resume.
    orphan_filter = {
        "execution_id": {"$in": ids},
        "status": {"$in": ["running", "queued"]},
    }
    orphan_runs = await db.case_runs.find(
        orphan_filter, {"_id": 0, "id": 1, "execution_id": 1, "step_results": 1}
    ).to_list(20000)
    for r in orphan_runs:
        steps = r.get("step_results") or []
        for s in steps:
            if s.get("status") in ("running", "queued", None):
                s["status"] = "failed"
                s["error"] = (
                    s.get("error")
                    or "Backend restarted mid-step — marked failed on reboot."
                )
        await db.case_runs.update_one(
            {"id": r["id"]},
            {"$set": {
                "status": "failed",
                "finished_at": now,
                "error": "Backend restarted during run — case marked failed on reboot.",
                "step_results": steps,
            }},
        )

    # 2. Recompute passed/failed counts per zombie execution so the
    #    header stats aren't visibly out of sync with the case list.
    for eid in ids:
        runs = await db.case_runs.find(
            {"execution_id": eid}, {"_id": 0, "status": 1}
        ).to_list(20000)
        passed_n = sum(1 for r in runs if r.get("status") == "passed")
        failed_n = sum(1 for r in runs if r.get("status") == "failed")
        skipped_n = sum(1 for r in runs if r.get("status") == "skipped")
        completed_count = passed_n + failed_n + skipped_n
        await db.executions.update_one(
            {"id": eid},
            {"$set": {
                "status": "failed",
                "finished_at": now,
                "control": "stopped",
                "error": "Backend restarted during run — execution marked failed on reboot.",
                "passed": passed_n,
                "failed": failed_n,
                "skipped": skipped_n,
                "completed_cases": completed_count,
                "current_case_id": None,
                "current_case_name": None,
                "current_step_index": None,
                "current_step_total": None,
                "current_step_description": None,
            }},
        )

    logger.warning(
        "Reconciled %d zombie execution(s) + %d orphaned case_run(s): %s",
        len(ids), len(orphan_runs), ids[:5],
    )
    return ids
