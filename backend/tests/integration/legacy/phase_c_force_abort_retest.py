"""
Phase C — Force-abort polish RETEST (assertion #20).

Verifies the fix in:
  - backend/runner/worker.py — outer crash handler honours
    ACTIVE_EXECUTIONS[eid].aborted=True and writes status="aborted".
  - backend/runner/scheduler.py — late reconciliation sweep after
    in-flight wait completes, when force_aborted=True.

Recipe (per the brief):
  1. Login as admin.
  2. Create fresh project on https://the-internet.herokuapp.com/ with parallelism=4.
  3. PATCH plan: 4 cases, each {navigate "/", wait 2000 ms}.
  4. POST /execute → eid
  5. Sleep 0.7-1.5 s
  6. POST /control?action=stop&force=true
  7. Sleep 8-10 s
  8. GET /executions/{eid} → assert:
       exec.status == "stopped"
       exec.abort_reason == "Force-stopped by user"
       NO case_run with (status="failed" AND error~/^Worker crashed/ AND step_results==[])
       Cases with no step_results entries → status="aborted", not "failed".
  9. Repeat 3 times, ≥ 2/3 must pass.

Plus spot-check regressions:
  PATCH /modules, PATCH /groups, POST /move, cycle rejection.
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from typing import Any, Dict, List, Tuple

import requests

BASE_URL = os.environ.get(
    "BACKEND_URL",
    "https://semantic-testing.preview.emergentagent.com",
).rstrip("/")
API = f"{BASE_URL}/api"

ADMIN_EMAIL = "admin+greenlight@makerbay.xyz"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

session = requests.Session()
session.headers.update({"Content-Type": "application/json"})


def login() -> str:
    r = session.post(
        f"{API}/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=20,
    )
    r.raise_for_status()
    token = r.json()["token"]
    session.headers["Authorization"] = f"Bearer {token}"
    return token


def make_project_and_plan() -> Tuple[str, str]:
    suffix = uuid.uuid4().hex[:6]
    name = f"phaseC-retest-{suffix}"
    r = session.post(
        f"{API}/projects",
        json={
            "name": name,
            "url": "https://the-internet.herokuapp.com/",
            "parallelism": 4,
        },
        timeout=30,
    )
    r.raise_for_status()
    pid = r.json()["id"]

    r = session.post(
        f"{API}/projects/{pid}/plans",
        json={"name": "phaseC-retest-plan", "description": "", "ai_generate": False},
        timeout=20,
    )
    r.raise_for_status()
    plan_id = r.json()["id"]

    cases = []
    for i in range(1, 5):
        cases.append(
            {
                "id": f"case{i}",
                "name": f"Case {i}",
                "steps": [
                    {"action": "navigate", "params": {"url": "/"}},
                    {"action": "wait", "params": {"ms": 2000}},
                ],
            }
        )
    modules = [
        {
            "id": "M1",
            "name": "ModA",
            "groups": [
                {"id": "G1", "name": "GroupA", "cases": cases},
            ],
        }
    ]
    r = session.patch(f"{API}/plans/{plan_id}", json={"modules": modules}, timeout=20)
    r.raise_for_status()
    r = session.post(f"{API}/plans/{plan_id}/activate", timeout=20)
    r.raise_for_status()
    return pid, plan_id


def run_force_abort_cycle(pid: str, sleep_before_abort: float, label: str) -> Dict[str, Any]:
    """Run one POST /execute -> sleep -> force-stop -> wait -> GET cycle.

    Returns dict with: pass (bool), execution_id, status, abort_reason,
    case_runs summary, offenders (list).
    """
    out: Dict[str, Any] = {"label": label, "pass": False}
    r = session.post(f"{API}/projects/{pid}/execute", json={}, timeout=30)
    if r.status_code != 200:
        out["error"] = f"execute returned {r.status_code}: {r.text[:200]}"
        return out
    body = r.json()
    eid = body.get("execution_id") or body.get("id")
    out["execution_id"] = eid
    if not eid:
        out["error"] = f"no execution_id in {body}"
        return out

    # Wait long enough for runner to spawn cases (insert case_runs, run navigate),
    # but ideally before all step_started events fire for all 4 cases.
    time.sleep(sleep_before_abort)

    rc = session.post(
        f"{API}/executions/{eid}/control?action=stop&force=true",
        timeout=30,
    )
    out["control_status"] = rc.status_code
    if rc.status_code != 200:
        out["error"] = f"control returned {rc.status_code}: {rc.text[:200]}"
        return out

    # Allow scheduler to fully unwind (in-flight wait + late sweep + finalize).
    time.sleep(9)

    r = session.get(f"{API}/executions/{eid}", timeout=20)
    if r.status_code != 200:
        out["error"] = f"GET execution returned {r.status_code}: {r.text[:200]}"
        return out
    exec_doc = r.json()
    out["status"] = exec_doc.get("status")
    out["abort_reason"] = exec_doc.get("abort_reason")
    case_runs = exec_doc.get("case_runs", [])
    out["case_runs_count"] = len(case_runs)
    out["case_runs_summary"] = [
        {
            "id": cr.get("id"),
            "case_id": cr.get("case_id"),
            "status": cr.get("status"),
            "n_steps": len(cr.get("step_results") or []),
            "error": (cr.get("error") or "")[:80] if cr.get("error") else None,
        }
        for cr in case_runs
    ]

    # Critical assertions per the brief.
    offenders: List[Dict[str, Any]] = []
    for cr in case_runs:
        status = cr.get("status")
        err = cr.get("error") or ""
        steps = cr.get("step_results") or []
        # Polish #1: failed with "Worker crashed" + empty steps must NOT happen.
        if status == "failed" and err.startswith("Worker crashed") and not steps:
            offenders.append(
                {
                    "rule": "worker_crashed_no_steps_failed",
                    "case_run_id": cr.get("id"),
                    "case_id": cr.get("case_id"),
                    "status": status,
                    "error": err[:200],
                    "step_results_len": len(steps),
                }
            )
            continue
        # Polish #2: cases with no step_results entries should be aborted.
        if not steps and status != "aborted":
            offenders.append(
                {
                    "rule": "no_steps_must_be_aborted",
                    "case_run_id": cr.get("id"),
                    "case_id": cr.get("case_id"),
                    "status": status,
                    "error": err[:200],
                    "step_results_len": len(steps),
                }
            )

    out["offenders"] = offenders

    pass_status = exec_doc.get("status") == "stopped"
    pass_reason = exec_doc.get("abort_reason") == "Force-stopped by user"
    pass_polish = len(offenders) == 0
    out["pass_status"] = pass_status
    out["pass_reason"] = pass_reason
    out["pass_polish"] = pass_polish
    out["pass"] = pass_status and pass_reason and pass_polish
    return out


def regression_spot_checks(pid: str) -> Dict[str, Any]:
    """Spot-check the 4 prior PASS regression families."""
    res: Dict[str, Any] = {}

    # Need a plan with G1 at least (we have it from setup)
    # 1) PATCH /modules/M1
    r = session.patch(
        f"{API}/projects/{pid}/modules/M1",
        json={"icon": "🔥", "description_md": "**retest** module"},
        timeout=20,
    )
    res["patch_module"] = {"status": r.status_code}
    # roundtrip via plan fetch
    plans = session.get(f"{API}/projects/{pid}/plans", timeout=20).json()
    plan_id = (plans[0] if isinstance(plans, list) and plans else {}).get("id")
    plan_full = session.get(f"{API}/plans/{plan_id}", timeout=20).json() if plan_id else {}
    m1 = next((m for m in plan_full.get("modules", []) if (m.get("id") or m.get("name")) == "M1"), {})
    res["patch_module"]["icon"] = m1.get("icon")
    res["patch_module"]["desc_md"] = m1.get("description_md")
    res["patch_module"]["ok"] = (
        r.status_code == 200
        and m1.get("icon") == "🔥"
        and m1.get("description_md") == "**retest** module"
    )

    # 2) PATCH /groups/G1
    r = session.patch(
        f"{API}/projects/{pid}/groups/G1",
        json={"description_md": "retest group", "tags": ["retest", "p0"]},
        timeout=20,
    )
    res["patch_group"] = {"status": r.status_code}
    plan_full = session.get(f"{API}/plans/{plan_id}", timeout=20).json() if plan_id else {}
    g1 = None
    for m in plan_full.get("modules", []):
        for g in m.get("groups", []):
            if (g.get("id") or g.get("name")) == "G1":
                g1 = g
    res["patch_group"]["ok"] = (
        r.status_code == 200
        and g1
        and g1.get("description_md") == "retest group"
        and g1.get("tags") == ["retest", "p0"]
    )

    # 3) POST /test-cases/case1/move (move to itself effectively → should still 200)
    r = session.post(
        f"{API}/projects/{pid}/test-cases/case1/move",
        json={"target_module_id": "M1", "target_group_id": "G1", "order": 0},
        timeout=20,
    )
    res["move_case"] = {"status": r.status_code, "ok": r.status_code == 200}

    # 4) Cycle rejection: case1<->case2 depends_on each other, then move case1
    session.patch(
        f"{API}/projects/{pid}/test-cases/case1",
        json={"depends_on": ["case2"]},
        timeout=20,
    )
    session.patch(
        f"{API}/projects/{pid}/test-cases/case2",
        json={"depends_on": ["case1"]},
        timeout=20,
    )
    r = session.post(
        f"{API}/projects/{pid}/test-cases/case1/move",
        json={"target_module_id": "M1", "target_group_id": "G1", "order": 1},
        timeout=20,
    )
    detail = ""
    try:
        detail = r.json().get("detail", "")
    except Exception:
        detail = r.text
    res["cycle_rejection"] = {
        "status": r.status_code,
        "detail": detail[:200],
        "ok": r.status_code == 400 and isinstance(detail, str) and "cycle" in detail.lower(),
    }
    # Cleanup
    session.patch(f"{API}/projects/{pid}/test-cases/case1", json={"depends_on": []}, timeout=20)
    session.patch(f"{API}/projects/{pid}/test-cases/case2", json={"depends_on": []}, timeout=20)

    return res


def main() -> int:
    print(f"== Backend under test: {API} ==")
    try:
        login()
    except Exception as e:
        print(f"FATAL: cannot login: {e}")
        return 2
    print("[PASS] Auth login")

    # Fresh project + plan with 4 cases each (navigate + wait 2000ms)
    pid, plan_id = make_project_and_plan()
    print(f"[PASS] Project + plan created. project_id={pid} plan_id={plan_id}")

    # Spot-check regressions BEFORE running aborts so we're not racing test-case mutations
    print("\n== Regression spot-checks ==")
    reg = regression_spot_checks(pid)
    print(json.dumps(reg, indent=2, default=str))
    reg_pass = all(v.get("ok") for v in reg.values())
    print(f"\nRegressions: {'PASS' if reg_pass else 'FAIL'}")

    # Run the force-abort cycle 3 times. Sleep variations within 0.7-1.5 s window.
    print("\n== Force-abort polish — 3 runs ==")
    sleeps = [0.8, 1.1, 1.4]
    runs: List[Dict[str, Any]] = []
    for i, slp in enumerate(sleeps, start=1):
        print(f"\n--- Run {i}/3 (sleep_before_abort={slp}s) ---")
        r = run_force_abort_cycle(pid, slp, label=f"run{i}")
        runs.append(r)
        print(json.dumps(r, indent=2, default=str))

    n_pass = sum(1 for r in runs if r.get("pass"))
    overall_polish_pass = n_pass >= 2  # at least 2 of 3 per the brief

    # Final summary
    print("\n========== PHASE C RETEST SUMMARY ==========")
    for r in runs:
        flag = "PASS" if r.get("pass") else "FAIL"
        print(
            f"  [{flag}] {r.get('label')}: eid={r.get('execution_id')} "
            f"status={r.get('status')} reason={r.get('abort_reason')!r} "
            f"offenders={len(r.get('offenders') or [])}"
        )
        for off in r.get("offenders") or []:
            print(f"      └ offender: {off}")

    print(f"\nForce-abort polish (≥2/3 pass needed): {n_pass}/3 → {'PASS' if overall_polish_pass else 'FAIL'}")
    print(f"Regression spot-checks: {'PASS' if reg_pass else 'FAIL'}")

    return 0 if (overall_polish_pass and reg_pass) else 1


if __name__ == "__main__":
    sys.exit(main())
