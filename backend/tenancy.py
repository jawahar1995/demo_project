"""Phase G-1 — multi-tenant orgs + memberships + idempotent migration.

Collections:
  organizations  { id, name, slug, owner_user_id, plan, settings, created_at }
  org_members    { id, org_id, user_id, role, invited_by, accepted_at, created_at }
  system_migrations { id, applied_at }

Roles (lowercase, ordered):  viewer < editor < admin < owner
"""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


ROLE_ORDER = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}
MIGRATION_ID = "phaseG1_orgs_v2"

# Every collection that stores tenant-scoped data and must carry an
# `org_id`. The migration backfills via a join on `project_id` for
# everything except `projects` itself (which uses the creator).
TENANT_COLLECTIONS_BY_PROJECT_ID = [
    "test_plans",
    "executions",
    "case_runs",
    "recordings",
    "environments",
    "discoveries",
    "cluster_fix_jobs",
    "issue_links",
    "integration_errors",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(s: str) -> str:
    s = (s or "").strip().lower()
    s = re.sub(r"[^a-z0-9-]+", "-", s).strip("-")
    return s[:48] or f"org-{uuid.uuid4().hex[:6]}"


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


async def ensure_indexes(db) -> None:
    await db.organizations.create_index("slug", unique=True)
    await db.organizations.create_index("owner_user_id")
    await db.org_members.create_index(
        [("org_id", 1), ("user_id", 1)], unique=True, name="uniq_org_user",
    )
    await db.org_members.create_index("user_id")
    await db.system_migrations.create_index("id", unique=True)
    # Index org_id on every tenant collection for cheap filtering.
    for coll in ["projects"] + TENANT_COLLECTIONS_BY_PROJECT_ID:
        try:
            await db[coll].create_index("org_id")
        except Exception:  # noqa: BLE001
            pass


async def get_user_org_roles(db, user_id: str) -> Dict[str, str]:
    """Return {org_id: role} for the given user. Used by the middleware
    to populate `request.state.org_roles`."""
    if not user_id:
        return {}
    out: Dict[str, str] = {}
    cursor = db.org_members.find({"user_id": user_id}, {"_id": 0, "org_id": 1, "role": 1})
    async for m in cursor:
        oid = m.get("org_id")
        if oid:
            out[oid] = m.get("role") or "viewer"
    return out


async def ensure_default_org_for_user(db, user: Dict[str, Any]) -> str:
    """Idempotent. Returns the user's default org_id, creating both the
    org and the owner membership if missing."""
    uid = user["id"]
    existing = await db.org_members.find_one(
        {"user_id": uid, "role": "owner"}, {"_id": 0, "org_id": 1},
    )
    if existing:
        return existing["org_id"]
    name = (user.get("name") or "").strip() or (user.get("email") or "").split("@")[0]
    org_id = _new_id("org_")
    slug_base = _slugify(f"personal-{name}")
    slug = slug_base
    # Resolve slug collision
    while await db.organizations.find_one({"slug": slug}, {"_id": 0, "id": 1}):
        slug = f"{slug_base}-{uuid.uuid4().hex[:4]}"
    now = _now_iso()
    await db.organizations.insert_one({
        "id": org_id,
        "name": f"Personal — {name}",
        "slug": slug,
        "kind": "personal",
        "owner_user_id": uid,
        "plan": "free",
        "settings": {},
        "created_at": now,
    })
    await db.org_members.insert_one({
        "id": _new_id("mem_"),
        "org_id": org_id,
        "user_id": uid,
        "role": "owner",
        "invited_by": None,
        "accepted_at": now,
        "created_at": now,
    })
    return org_id


async def run_phaseG1_migration(db, *, dry_run: bool = False) -> Dict[str, Any]:
    """Idempotent migration that:
      1. Creates a personal default org for every user without one.
      2. Backfills `org_id` on every project missing it (using
         `user_id` or `created_by`; falls back to a fallback admin org).
      3. Backfills `org_id` on dependent collections by joining via
         `project_id`.

    Returns a dict with planned / applied counts.
    """
    plan: Dict[str, Any] = {
        "orgs_to_create": 0,
        "projects_to_assign": 0,
        "by_collection": {c: 0 for c in TENANT_COLLECTIONS_BY_PROJECT_ID},
        "applied": False,
        "already_applied": False,
    }

    marker = await db.system_migrations.find_one({"id": MIGRATION_ID})
    if marker:
        plan["already_applied"] = True
        # Migration is a one-shot backfill for pre-tenancy data. New users
        # get their default org via `ensure_default_org_for_user` at
        # signup time, so there is nothing for this migration to do on
        # subsequent boots. Re-iterating every user + project + dependent
        # collection on each startup pegs Atlas latency * row count and
        # has previously caused uvicorn startup to exceed its timeout
        # (manifesting as Cloudflare 502/520 on the public URL because
        # the backend port never binds). Short-circuit here.
        return plan

    # 1) Default org per user
    user_to_org: Dict[str, str] = {}
    async for u in db.users.find({}, {"_id": 0, "id": 1, "email": 1, "name": 1, "role": 1}):
        owned = await db.org_members.find_one(
            {"user_id": u["id"], "role": "owner"}, {"_id": 0, "org_id": 1},
        )
        if owned:
            user_to_org[u["id"]] = owned["org_id"]
            continue
        plan["orgs_to_create"] += 1
        if not dry_run:
            org_id = await ensure_default_org_for_user(db, u)
            user_to_org[u["id"]] = org_id

    # 2) projects.org_id
    fallback_org_id: Optional[str] = None
    if user_to_org:
        # Pick the seeded admin's default org as the fallback.
        admin = await db.users.find_one({"role": "admin"}, {"_id": 0, "id": 1})
        if admin and admin["id"] in user_to_org:
            fallback_org_id = user_to_org[admin["id"]]
        else:
            fallback_org_id = next(iter(user_to_org.values()), None)

    project_to_org: Dict[str, str] = {}
    async for p in db.projects.find({}, {"_id": 0, "id": 1, "org_id": 1, "user_id": 1, "created_by": 1}):
        if p.get("org_id"):
            project_to_org[p["id"]] = p["org_id"]
            continue
        owner = p.get("user_id") or p.get("created_by")
        target = user_to_org.get(owner) if owner else None
        target = target or fallback_org_id
        if not target:
            continue
        project_to_org[p["id"]] = target
        plan["projects_to_assign"] += 1
        if not dry_run:
            await db.projects.update_one({"id": p["id"]}, {"$set": {"org_id": target}})

    # 3) Dependent collections — join via project_id
    for coll in TENANT_COLLECTIONS_BY_PROJECT_ID:
        async for doc in db[coll].find(
            {"org_id": {"$exists": False}}, {"_id": 1, "id": 1, "project_id": 1},
        ):
            pid = doc.get("project_id")
            if not pid:
                continue
            org_id = project_to_org.get(pid)
            if not org_id:
                pdoc = await db.projects.find_one({"id": pid}, {"_id": 0, "org_id": 1})
                org_id = (pdoc or {}).get("org_id") or fallback_org_id
                if not org_id:
                    continue
                project_to_org[pid] = org_id
            plan["by_collection"][coll] += 1
            if not dry_run:
                # Some collections (e.g. integration_errors) don't carry
                # an `id` field — fall back to the Mongo `_id`.
                ident_filter = {"id": doc["id"]} if doc.get("id") else {"_id": doc["_id"]}
                await db[coll].update_one(
                    ident_filter, {"$set": {"org_id": org_id}},
                )

    if not dry_run and not marker:
        await db.system_migrations.insert_one({
            "id": MIGRATION_ID,
            "applied_at": _now_iso(),
            "summary": {
                "orgs_to_create": plan["orgs_to_create"],
                "projects_to_assign": plan["projects_to_assign"],
                "by_collection": dict(plan["by_collection"]),
            },
        })
        plan["applied"] = True
    elif dry_run:
        plan["applied"] = False
    return plan
