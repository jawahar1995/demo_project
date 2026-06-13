"""Phase 7.1 — centralized Mongo index manifest.

Applied at startup. Idempotent — Mongo silently no-ops when an
identical index already exists. Each entry below MUST have a one-line
comment naming the route that benefits from it, so future maintainers
can delete an index when the route disappears.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

# Format: (collection_name, [(field, direction), ...], {options})
# options must be JSON-serializable and is forwarded to motor's
# `create_index(..., **options)`.
INDEXES: list[tuple[str, list[tuple[str, int]], dict]] = [
    # ── projects ──────────────────────────────────────────────────────
    # routes/projects/crud.py:list_projects filters by owner_id (user_id
    # OR created_by) and sorts by created_at desc. Compound covers both
    # the filter and the sort in one B-tree walk — primary fix for
    # Bug #10.
    ("projects", [("user_id", 1), ("created_at", -1)], {"background": True}),
    ("projects", [("created_by", 1), ("created_at", -1)], {"background": True}),
    # routes/projects/crud.py:get_project finds by `id` (uuid). Covered
    # by an existing `id` index from the auth migration; left here as a
    # safety net.
    ("projects", [("id", 1)], {"unique": True, "background": True}),
    # tenancy.py / orgs membership filters
    ("projects", [("org_id", 1), ("created_at", -1)], {"background": True}),

    # ── executions ────────────────────────────────────────────────────
    # routes/projects/crud.py:list_projects fetches the latest execution
    # per project. Compound supports the $match+$sort in the aggregation.
    ("executions", [("project_id", 1), ("started_at", -1)], {"background": True}),
    ("executions", [("project_id", 1), ("created_at", -1)], {"background": True}),
    # routes/executions/*.py:list_executions filters by triggered_by
    # and status, sorts by created_at.
    ("executions", [("status", 1), ("created_at", -1)], {"background": True}),
    ("executions", [("id", 1)], {"unique": True, "background": True}),

    # ── case_runs ─────────────────────────────────────────────────────
    # runner/dispatcher.py + ExecutionDetail page query case_runs by
    # execution_id, ordered by step idx.
    ("case_runs", [("execution_id", 1), ("idx", 1)], {"background": True}),
    ("case_runs", [("execution_id", 1), ("status", 1)], {"background": True}),

    # ── test_plans ────────────────────────────────────────────────────
    # utils.helpers._resolve_plan and routes/projects/plans.py filter
    # by project_id; sometimes by (id, project_id).
    ("test_plans", [("project_id", 1)], {"background": True}),
    ("test_plans", [("id", 1)], {"background": True}),

    # ── discoveries ───────────────────────────────────────────────────
    # routes/projects/* discovery routes filter by project_id and status.
    ("discoveries", [("project_id", 1), ("status", 1)], {"background": True}),

    # ── audit_logs ────────────────────────────────────────────────────
    # routes/audit_admin queries by (actor_user_id, ts) and (org_id, ts).
    # Two compounds so neither read path falls back to a collection scan.
    ("audit_logs", [("actor_user_id", 1), ("ts", -1)], {"background": True}),
    ("audit_logs", [("org_id", 1), ("ts", -1)], {"background": True}),

    # ── tickets ───────────────────────────────────────────────────────
    # customer_service.py:oldest_open_tickets filters by status, sorts
    # by created_at asc. Same compound serves the by-user view too.
    ("tickets", [("status", 1), ("created_at", 1)], {"background": True}),
    ("tickets", [("user_id", 1), ("created_at", -1)], {"background": True}),

    # ── llm_usage ─────────────────────────────────────────────────────
    # customer_service.py:customer_analytics sums cost_usd by user_id.
    ("llm_usage", [("user_id", 1)], {"background": True}),
    ("llm_usage", [("project_id", 1), ("created_at", -1)], {"background": True}),

    # ── users (membership / lookups) ──────────────────────────────────
    # auth.py + tenancy.py join users by id constantly.
    ("users", [("id", 1)], {"unique": True, "background": True}),
    ("users", [("email", 1)], {"unique": True, "background": True}),
    # routes/settings.py stores per-user OpenRouter/model preferences.
    ("user_settings", [("id", 1)], {"unique": True, "background": True}),

    # ── artifact_blobs (v1.9.0 BUG-1902b mirror) ──────────────────────
    # routes/executions.py bulk-delete cleans blobs by execution_id;
    # without this the delete_many collection-scans.
    ("artifact_blobs", [("execution_id", 1)], {"background": True}),

    # NOTE: deliberately NOT indexing every collection. Hot-path access
    # only — adding speculative indexes costs write throughput and
    # storage. Add new entries here when a new route's query plan
    # actually scans.
]


async def ensure_indexes(db) -> dict:
    """Apply every index in :data:`INDEXES`. Returns a small summary
    dict so the caller can log it and humans can see what happened on
    cold start.

    Failures are logged but do NOT propagate — a single bad index spec
    (e.g. a collection that no longer exists) shouldn't kill app
    startup.
    """
    applied = 0
    skipped = 0
    failed: list[tuple[str, str]] = []
    for coll_name, spec, options in INDEXES:
        try:
            await db[coll_name].create_index(spec, **options)
            applied += 1
        except Exception as e:  # noqa: BLE001
            failed.append((coll_name, str(e)[:120]))
            skipped += 1
    summary = {"applied": applied, "skipped": skipped, "failed": failed}
    log.info("[indexes] applied=%d skipped=%d failed=%s", applied, skipped, failed[:3])
    return summary
