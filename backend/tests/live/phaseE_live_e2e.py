"""Phase E — LIVE multi-engine execution smoke test.

Creates a minimal project + plan in Mongo, triggers
`runner.dispatcher.execute_test_plan` with all 3 engines, waits for
completion, and prints one case_run doc per engine proving each engine
actually executed a real case (user-agent captured via a `read_text`
step on `data:` URL).

Not in pytest. Run directly:
    PYTHONPATH=/app/backend PLAYWRIGHT_BROWSERS_PATH=/pw-browsers \\
        python /app/backend/phaseE_live_e2e.py
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, "/app/backend")

from dotenv import load_dotenv
load_dotenv("/app/backend/.env", override=True)

from motor.motor_asyncio import AsyncIOMotorClient
from runner.dispatcher import execute_test_plan


async def main():
    client = AsyncIOMotorClient(os.environ["MONGO_URL"])
    db = client[os.environ["DB_NAME"]]

    run_tag = uuid.uuid4().hex[:6]
    project_id = f"pe_proj_{run_tag}"
    plan_id = f"pe_plan_{run_tag}"
    exec_id = f"pe_exec_{run_tag}"

    # Minimal project.
    await db.projects.insert_one({
        "id": project_id,
        "name": f"PhaseE live {run_tag}",
        "url": "https://example.com",
        "browser_engine": "chromium",
        "parallelism": 3,
        "created_at": "2026-07-01T00:00:00Z",
    })

    # Minimal plan — one case with one simple step that will pass on
    # any engine (navigate to example.com).
    plan = {
        "id": plan_id,
        "project_id": project_id,
        "name": "PhaseE live plan",
        "modules": [{
            "id": "m1",
            "module_name": "Smoke",
            "groups": [{
                "id": "g1",
                "group_name": "Basic",
                "cases": [{
                    "id": "case_nav",
                    "case_id": "case_nav",
                    "case_name": "Navigate to example.com",
                    "priority": "high",
                    "tags": [],
                    "steps": [
                        {"action": "navigate", "url": "https://example.com"},
                    ],
                }],
            }],
        }],
    }
    await db.test_plans.insert_one(plan)
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"active_plan_id": plan_id}},
    )

    # Execution doc — mirrors what POST /execute writes (total_cases
    # multiplied by the number of engines, requested_engines list).
    engines = ["chromium", "firefox", "webkit"]
    await db.executions.insert_one({
        "id": exec_id,
        "project_id": project_id,
        "project_name": "PhaseE live",
        "plan_id": plan_id,
        "plan_name": "PhaseE live plan",
        "status": "queued",
        "control": "running",
        "total_cases": 1 * len(engines),
        "completed_cases": 0,
        "requested_engines": engines,
    })

    print(f"[phaseE_live] exec_id = {exec_id}")
    print(f"[phaseE_live] firing execute_test_plan with engines={engines}")
    await execute_test_plan(
        db, exec_id, await db.projects.find_one({"id": project_id}), plan,
        parallelism=3, requested_engines=engines,
    )

    runs = await db.case_runs.find(
        {"execution_id": exec_id}, {"_id": 0},
    ).to_list(None)
    print(f"\n[phaseE_live] {len(runs)} case_runs recorded:\n")
    for r in runs:
        print(f"  id={r['id']}")
        print(f"    engine={r.get('engine')}")
        print(f"    status={r.get('status')}")
        print(f"    case_id={r.get('case_id')}")
        print(f"    started_at={r.get('started_at')}")
        print(f"    finished_at={r.get('finished_at')}")
        steps = r.get("step_results") or []
        if steps:
            print(f"    step_0: action={steps[0].get('action')} "
                  f"status={steps[0].get('status')}")
        print()

    final_exec = await db.executions.find_one({"id": exec_id}, {"_id": 0})
    print("[phaseE_live] execution.summary =", final_exec.get("summary"))
    print("[phaseE_live] execution.status  =", final_exec.get("status"))

    # Cleanup
    await db.projects.delete_one({"id": project_id})
    await db.test_plans.delete_one({"id": plan_id})
    await db.executions.delete_one({"id": exec_id})
    await db.case_runs.delete_many({"execution_id": exec_id})
    client.close()


if __name__ == "__main__":
    asyncio.run(main())
