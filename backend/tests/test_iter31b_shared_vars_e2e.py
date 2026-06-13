"""iter31b — End-to-end dependency-aware execution.

Verifies the orchestration logic inside `execute_test_plan`:
  * shared_vars materialise once and land on the execution doc
  * cases run in topological order (signup BEFORE signin BEFORE dashboard)
  * when an upstream case FAILS, every transitive dependent is SKIPPED
    (not executed) and gets a `case_run` with status='skipped'
  * execution counters (passed / failed / skipped) match the outcomes
  * {{shared.*}} placeholders are resolved with the materialised values
    (we capture what `_run_case` sees via a monkey-patch)
"""
import asyncio
import os
import sys
import uuid

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, ".."))
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

from dotenv import load_dotenv  # noqa: E402
load_dotenv(os.path.join(BACKEND, ".env"))

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

import test_runner  # noqa: E402


MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]


def _plan():
    """Sign-up → Sign-in → Dashboard dependency chain, all driven by
    shared_vars."""
    return {
        "id": "plan_iter31b",
        "shared_vars": {
            "signup_email":    {"source": "generate", "pattern": "qa_{{ts}}_{{rand6}}@test.greenlight"},
            "signup_password": {"source": "generate", "pattern": "Pw!{{rand8}}"},
        },
        "modules": [{
            "id": "m_auth", "name": "Auth",
            "groups": [{
                "id": "g_auth", "name": "Auth",
                "cases": [
                    {"id": "case_signup", "name": "Sign up",
                     "semantic_role": "auth.signup",
                     "produces": ["signup_email", "signup_password"],
                     "steps": [
                         {"action": "fill", "selector": "input[name=email]",
                          "text": "{{shared.signup_email}}"},
                     ]},
                    {"id": "case_signin", "name": "Sign in",
                     "semantic_role": "auth.signin",
                     "consumes": ["signup_email", "signup_password"],
                     "steps": [
                         {"action": "fill", "selector": "input[name=email]",
                          "text": "{{shared.signup_email}}"},
                     ]},
                ],
            }],
        }, {
            "id": "m_dash", "name": "Dashboard",
            "groups": [{
                "id": "g_dash", "name": "Dashboard",
                "cases": [
                    {"id": "case_dashboard",  "name": "Dashboard loads",
                     "depends_on": ["case_signin"],
                     "steps": [{"action": "navigate", "url": "/dashboard"}]},
                ],
            }],
        }],
    }


def _project():
    return {"id": "proj_iter31b", "name": "Iter31b", "url": "https://example.com", "auth_type": "none"}


async def _cleanup(db, eid):
    await db.executions.delete_one({"id": eid})
    await db.case_runs.delete_many({"execution_id": eid})


def _run_scenario(plan, run_case_behaviour):
    """Full async scenario: create the motor client, run execute_test_plan
    (with mocked browser/case runner), collect observations, clean up.
    All in ONE event loop so motor stays happy."""
    async def main():
        client = AsyncIOMotorClient(MONGO_URL)
        db = client[DB_NAME]
        eid = "exec_iter31b_" + uuid.uuid4().hex[:8]

        observed_order: list = []
        observed_shared: dict = {}

        async def fake_run_case(db_, execution_id, browser, base_url, case, attempt=0,
                                project=None, storage_state=None, bearer_headers=None,
                                shared_context=None):
            observed_order.append(case["case_id"])
            if shared_context:
                observed_shared[case["case_id"]] = dict(shared_context)
            status = run_case_behaviour(case)
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc).isoformat()
            await db_.case_runs.update_one(
                {"id": f"{execution_id}_{case['case_id']}"},
                {"$set": {
                    "id": f"{execution_id}_{case['case_id']}",
                    "execution_id": execution_id,
                    "case_id": case["case_id"],
                    "case_name": case.get("case_name"),
                    "status": status,
                    "started_at": now,
                    "finished_at": now,
                    "step_results": [{"index": 0, "action": "fake", "status": status}],
                }},
                upsert=True,
            )
            if status == "failed":
                await db_.executions.update_one(
                    {"id": execution_id}, {"$inc": {"failed": 1}}
                )
            else:
                await db_.executions.update_one(
                    {"id": execution_id}, {"$inc": {"passed": 1}}
                )

        class _FakeBrowser:
            async def close(self):
                pass

        class _FakePlaywright:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                pass

            class chromium:  # noqa: N801
                @staticmethod
                async def launch(**_kw):
                    return _FakeBrowser()

        async def fake_launch_chromium(p, **_kw):
            return _FakeBrowser()

        orig_run_case = test_runner._run_case
        orig_launch = test_runner.launch_chromium
        import playwright.async_api as pw
        orig_async_playwright = pw.async_playwright

        test_runner._run_case = fake_run_case
        test_runner.launch_chromium = fake_launch_chromium
        pw.async_playwright = lambda: _FakePlaywright()

        try:
            # Seed the execution doc — execute_test_plan uses update_one
            # (not upsert) so it must exist before we invoke.
            await db.executions.insert_one({
                "id": eid,
                "project_id": _project()["id"],
                "status": "queued",
            })
            await test_runner.execute_test_plan(db, eid, _project(), plan)
            exec_doc = await db.executions.find_one({"id": eid}, {"_id": 0})
            runs = await db.case_runs.find(
                {"execution_id": eid}, {"_id": 0}
            ).to_list(100)
        finally:
            # cleanup + restore
            await db.executions.delete_one({"id": eid})
            await db.case_runs.delete_many({"execution_id": eid})
            test_runner._run_case = orig_run_case
            test_runner.launch_chromium = orig_launch
            pw.async_playwright = orig_async_playwright
            client.close()

        return {
            "order": observed_order,
            "shared": observed_shared,
            "exec": exec_doc,
            "runs": runs,
        }

    return asyncio.run(main())


def test_e2e_topo_order_and_shared_vars():
    result = _run_scenario(_plan(), lambda c: "passed")
    order = result["order"]
    shared = result["shared"]
    e = result["exec"]

    # 1. Topological order enforced
    assert order.index("case_signup") < order.index("case_signin") < order.index("case_dashboard")

    # 2. Shared context materialised ONCE and visible to every case
    emails_seen = {v["signup_email"] for v in shared.values()}
    pwds_seen = {v["signup_password"] for v in shared.values()}
    assert len(emails_seen) == 1, "All cases must see the SAME materialised email"
    assert len(pwds_seen) == 1
    email = next(iter(emails_seen))
    assert "@test.greenlight" in email
    assert email.startswith("qa_")

    # 3. Execution doc persisted the shared_context + dep graph
    assert e["shared_context"]["signup_email"] == email
    assert e["case_dependencies"]["case_signin"] == ["case_signup"]
    assert e["case_dependencies"]["case_dashboard"] == ["case_signin"]
    assert e["skipped"] == 0
    assert e["passed"] == 3


def test_e2e_skip_cascade_when_signup_fails():
    def behaviour(case):
        return "failed" if case["case_id"] == "case_signup" else "passed"

    result = _run_scenario(_plan(), behaviour)
    assert result["order"] == ["case_signup"], result["order"]

    by_id = {r["case_id"]: r for r in result["runs"]}
    assert by_id["case_signup"]["status"] == "failed"
    assert by_id["case_signin"]["status"] == "skipped"
    assert by_id["case_dashboard"]["status"] == "skipped"
    assert "upstream" in by_id["case_signin"]["skipped_reason"].lower()

    e = result["exec"]
    assert e["failed"] == 1
    assert e["passed"] == 0
    assert e["skipped"] == 2


def test_e2e_signin_fail_skips_only_dashboard():
    def behaviour(case):
        return "failed" if case["case_id"] == "case_signin" else "passed"

    result = _run_scenario(_plan(), behaviour)
    assert result["order"] == ["case_signup", "case_signin"]

    by_id = {r["case_id"]: r for r in result["runs"]}
    assert by_id["case_signup"]["status"] == "passed"
    assert by_id["case_signin"]["status"] == "failed"
    assert by_id["case_dashboard"]["status"] == "skipped"

    e = result["exec"]
    assert e["passed"] == 1
    assert e["failed"] == 1
    assert e["skipped"] == 1


def test_e2e_legacy_plan_still_runs():
    plan = {
        "id": "plan_legacy",
        "modules": [{
            "id": "m", "name": "m", "groups": [{
                "id": "g", "name": "g", "cases": [
                    {"id": "c1", "name": "C1", "steps": [{"action": "navigate", "url": "/"}]},
                    {"id": "c2", "name": "C2", "steps": [{"action": "navigate", "url": "/"}]},
                    {"id": "c3", "name": "C3", "steps": [{"action": "navigate", "url": "/"}]},
                ],
            }],
        }],
    }
    result = _run_scenario(plan, lambda c: "passed")
    assert result["order"] == ["c1", "c2", "c3"]
    e = result["exec"]
    assert e["passed"] == 3
    assert e["failed"] == 0
    assert e["skipped"] == 0
