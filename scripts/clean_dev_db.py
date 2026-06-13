"""One-shot cleanup of integration-test fixtures from a shared Mongo DB.

The greenlight_dev database accumulated years of integration-test runs
(@example.com users, x.test orgs/projects, dead worker registrations)
and is ALSO what production serves. This deletes the fixtures and only
the fixtures — everything removed is written to a gzip-JSON backup
first so any mistake is recoverable.

Usage (backend/.env supplies MONGO_URL/DB_NAME):
    python scripts/clean_dev_db.py            # dry run — counts only
    python scripts/clean_dev_db.py --apply    # backup, then delete

Deletion rules (conservative, identity-driven):
  users        — email ends with @example.com (test fixtures only)
  orgs         — every member is a deleted user (or no members at all)
  projects     — owned by a deleted user/org, OR url host in
                 {x.test, example.com, sub.example.com}, OR name starts
                 with a known fixture prefix (TEST_/c2_/iter/SEED_/…)
  cascade      — test_plans, executions, case_runs, execution_events,
                 execution_queue, discoveries, change_analyses,
                 datasets, environments, issue_links, llm_usage rows of
                 deleted projects; org_members/org_invites of deleted
                 orgs; agent_* rows of deleted users
  ops hygiene  — dead `workers` rows (re-register on boot),
                 login_attempts, rate_limits

Everything else — real users, MyStudyID/GreenLight projects, audit_logs
(compliance trail) — is untouched.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from pymongo import MongoClient

REPO = Path(__file__).resolve().parents[1]
load_dotenv(REPO / "backend" / ".env")

FIXTURE_NAME = re.compile(
    r"^(TEST_|test_|c2_|C2 |iter\d|NonAdminBypass|SEED_|seed_|smoke|tmp_|zz_|"
    r"tpl-test-|no-tpl-|h2-tr-|h3a-fb-|h3b-q-|cross-org$|rbac-proj$|right-csrf$|"
    r"bearer-no-csrf$|audit-test$|c2_ratelimit)"
)
FIXTURE_HOSTS = {"x.test", "example.com", "seed.example.com", "sub.example.com"}
FIXTURE_EMAIL = re.compile(r"(@|\.)example\.com$|@qassist\.auto$", re.IGNORECASE)


def fixture_email(email: str) -> bool:
    return bool(FIXTURE_EMAIL.search((email or "").strip().lower()))


def fixture_url(url: str) -> bool:
    try:
        host = (urlparse(url or "").hostname or "").lower()
    except Exception:
        return False
    return (
        host in FIXTURE_HOSTS
        or host.endswith(".example.com")
        or host.endswith(".example")
        or host.endswith(".test")
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="actually delete (default: dry run)")
    ap.add_argument("--backup-dir", default=str(REPO.parent), help="where the backup .json.gz lands")
    args = ap.parse_args()

    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]

    # -- 1. fixture users --------------------------------------------------
    del_users = [
        u for u in db.users.find({}, {"_id": 0})
        if fixture_email(u.get("email"))
    ]
    del_user_ids = {u["id"] for u in del_users}

    # -- 2. orgs with no surviving members ---------------------------------
    del_org_ids = set()
    for org in db.organizations.find({}, {"_id": 0, "id": 1}):
        members = [m["user_id"] for m in db.org_members.find({"org_id": org["id"]}, {"_id": 0, "user_id": 1})]
        if not members or all(m in del_user_ids for m in members):
            del_org_ids.add(org["id"])

    # -- 3. projects -------------------------------------------------------
    del_projects = []
    for p in db.projects.find({}, {"_id": 0}):
        owner_gone = (p.get("user_id") in del_user_ids) or (p.get("owner_id") in del_user_ids)
        org_gone = p.get("org_id") in del_org_ids
        if org_gone or owner_gone or FIXTURE_NAME.match(p.get("name") or "") or fixture_url(p.get("url")):
            del_projects.append(p)
    del_project_ids = {p["id"] for p in del_projects}

    exec_ids = [
        e["id"] for e in db.executions.find(
            {"project_id": {"$in": list(del_project_ids)}}, {"_id": 0, "id": 1})
    ]

    plan = {
        "users": {"id": {"$in": list(del_user_ids)}},
        "organizations": {"id": {"$in": list(del_org_ids)}},
        "org_members": {"$or": [
            {"org_id": {"$in": list(del_org_ids)}},
            {"user_id": {"$in": list(del_user_ids)}},
        ]},
        "org_invites": {"org_id": {"$in": list(del_org_ids)}},
        "projects": {"id": {"$in": list(del_project_ids)}},
        "test_plans": {"project_id": {"$in": list(del_project_ids)}},
        "executions": {"project_id": {"$in": list(del_project_ids)}},
        "case_runs": {"execution_id": {"$in": exec_ids}},
        "execution_events": {"execution_id": {"$in": exec_ids}},
        "execution_queue": {"$or": [
            {"project_id": {"$in": list(del_project_ids)}},
            {"execution_id": {"$in": exec_ids}},
        ]},
        "discoveries": {"project_id": {"$in": list(del_project_ids)}},
        "change_analyses": {"project_id": {"$in": list(del_project_ids)}},
        "datasets": {"project_id": {"$in": list(del_project_ids)}},
        "environments": {"project_id": {"$in": list(del_project_ids)}},
        "issue_links": {"project_id": {"$in": list(del_project_ids)}},
        "llm_usage": {"project_id": {"$in": list(del_project_ids)}},
        "agent_bindings": {"user_id": {"$in": list(del_user_ids)}},
        "agent_actions": {"user_id": {"$in": list(del_user_ids)}},
        "agent_binding_codes": {"user_id": {"$in": list(del_user_ids)}},
        "user_prefs": {"user_id": {"$in": list(del_user_ids)}},
        "api_tokens": {"user_id": {"$in": list(del_user_ids)}},
        # ops hygiene — ephemeral state that regenerates itself
        "workers": {},
        "login_attempts": {},
        "rate_limits": {},
    }

    existing = set(db.list_collection_names())
    print(f"{'DRY RUN' if not args.apply else 'APPLY'} — {os.environ['DB_NAME']}")
    print(f"  fixture users: {len(del_user_ids)} / orgs: {len(del_org_ids)} / projects: {len(del_project_ids)}")
    total = 0
    counts = {}
    for coll, q in plan.items():
        if coll not in existing:
            continue
        n = db[coll].count_documents(q)
        counts[coll] = n
        total += n
        print(f"  {coll:22s} {n}")
    print(f"  TOTAL docs to delete: {total}")

    if not args.apply:
        print("\nDry run only — rerun with --apply to back up and delete.")
        return 0

    # -- backup everything we're about to delete ---------------------------
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = Path(args.backup_dir) / f"greenlight-db-cleanup-{stamp}.json.gz"
    with gzip.open(backup, "wt", encoding="utf-8") as fh:
        for coll, q in plan.items():
            if coll not in existing or counts.get(coll, 0) == 0:
                continue
            for doc in db[coll].find(q, {"_id": 0}):
                fh.write(json.dumps({"collection": coll, "doc": doc}, default=str) + "\n")
    print(f"\nBackup written: {backup} ({backup.stat().st_size // 1024} KB)")

    for coll, q in plan.items():
        if coll not in existing or counts.get(coll, 0) == 0:
            continue
        res = db[coll].delete_many(q)
        print(f"  deleted {res.deleted_count:6d} from {coll}")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
