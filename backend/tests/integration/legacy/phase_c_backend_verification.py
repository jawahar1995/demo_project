"""
Phase C — Backend verification tests.

Runs against the live preview backend and exercises:
  * Schema / OpenAPI registration of new Phase C endpoints
  * Module / Group / Case PATCH inspector autosaves
  * Module / Group / Case move endpoints
  * depends_on cycle rejection on case move
  * 404 handling
  * Force-abort polish (parallel runner)
  * Phase A + B regressions
"""
from __future__ import annotations

import os
import sys
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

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

results: List[Tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {name}: {detail}")


def login() -> str:
    r = session.post(
        f"{API}/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=20,
    )
    r.raise_for_status()
    body = r.json()
    token = body["token"]
    session.headers["Authorization"] = f"Bearer {token}"
    return token


# ---------------------------------------------------------------------------
# A. SCHEMA / OPENAPI
# ---------------------------------------------------------------------------
def test_openapi() -> None:
    print("\n== A. SCHEMA / OPENAPI ==")
    r = session.get(f"{API}/openapi.json", timeout=20)
    spec = r.json()
    paths = spec.get("paths", {})

    expected = [
        ("/api/projects/{project_id}/modules/{module_id}", "patch"),
        ("/api/projects/{project_id}/groups/{group_id}", "patch"),
        ("/api/projects/{project_id}/modules/{module_id}/move", "post"),
        ("/api/projects/{project_id}/groups/{group_id}/move", "post"),
        ("/api/projects/{project_id}/test-cases/{case_id}/move", "post"),
    ]
    missing = []
    for path, method in expected:
        if path not in paths or method not in paths[path]:
            missing.append(f"{method.upper()} {path}")
    record(
        "1. New Phase C endpoints in openapi.json",
        not missing,
        "all 5 present" if not missing else f"missing: {missing}",
    )

    tc_path = paths.get("/api/projects/{project_id}/test-cases/{case_id}", {})
    patch_op = tc_path.get("patch", {})
    schema_ref = (
        patch_op.get("requestBody", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema", {})
        .get("$ref", "")
    )
    schema_name = schema_ref.split("/")[-1]
    schema = spec.get("components", {}).get("schemas", {}).get(schema_name, {})
    props = set(schema.get("properties", {}).keys())
    new_fields = {"intent_md", "serial", "order", "depends_on", "produces", "consumes"}
    missing_fields = new_fields - props
    record(
        "2. PATCH /test-cases schema has new Phase C fields",
        not missing_fields,
        f"present: {sorted(new_fields & props)}; missing: {sorted(missing_fields)}",
    )


# ---------------------------------------------------------------------------
# B. SETUP
# ---------------------------------------------------------------------------
def setup_project_and_plan() -> Tuple[str, str]:
    print("\n== B. SETUP ==")
    suffix = uuid.uuid4().hex[:6]
    name = f"phaseC-verify-{suffix}"
    r = session.post(
        f"{API}/projects",
        json={
            "name": name,
            "url": "https://the-internet.herokuapp.com/",
            "parallelism": 4,
        },
        timeout=30,
    )
    ok = r.status_code == 200
    pid = r.json().get("id") if ok else ""
    record(
        "3. POST /projects (parallelism=4) -> 200",
        ok and bool(pid),
        f"status={r.status_code} project_id={pid}",
    )
    if not pid:
        return "", ""

    r = session.post(
        f"{API}/projects/{pid}/plans",
        json={"name": "phaseC-plan", "description": "", "ai_generate": False},
        timeout=20,
    )
    plan_id = r.json().get("id")
    modules = [
        {
            "id": "M1",
            "name": "ModA",
            "groups": [
                {
                    "id": "G1",
                    "name": "GroupA",
                    "cases": [
                        {
                            "id": "caseA",
                            "name": "Case A",
                            "steps": [{"action": "navigate", "params": {"url": "/"}}],
                        }
                    ],
                }
            ],
        },
        {
            "id": "M2",
            "name": "ModB",
            "groups": [
                {
                    "id": "G2",
                    "name": "GroupB",
                    "cases": [
                        {
                            "id": "caseB",
                            "name": "Case B",
                            "steps": [{"action": "navigate", "params": {"url": "/"}}],
                        }
                    ],
                }
            ],
        },
    ]
    r = session.patch(f"{API}/plans/{plan_id}", json={"modules": modules}, timeout=20)
    patch_ok = r.status_code == 200
    r2 = session.post(f"{API}/plans/{plan_id}/activate", timeout=20)
    activate_ok = r2.status_code == 200
    record(
        "4. Create+activate plan with 2 modules / 2 cases",
        patch_ok and activate_ok,
        f"plan_id={plan_id} patch={r.status_code} activate={r2.status_code}",
    )
    global PLAN_ID
    PLAN_ID = plan_id
    return pid, plan_id


PLAN_ID = ""


def get_active_plan(pid: str) -> Dict[str, Any]:
    """Resolve active plan for a project (full body with modules)."""
    global PLAN_ID
    if PLAN_ID:
        r = session.get(f"{API}/plans/{PLAN_ID}", timeout=20)
        if r.status_code == 200:
            return r.json()
    # Fallback — list plans then fetch active one in full.
    r = session.get(f"{API}/projects/{pid}/plans", timeout=20)
    if r.status_code != 200:
        return {}
    plans = r.json() if isinstance(r.json(), list) else []
    active = next((p for p in plans if p.get("is_active")), None) or (plans[0] if plans else None)
    if not active:
        return {}
    pid_ = active.get("id")
    r2 = session.get(f"{API}/plans/{pid_}", timeout=20)
    return r2.json() if r2.status_code == 200 else {}


def find_case(plan: Dict[str, Any], case_id: str):
    for m in plan.get("modules", []) or []:
        for g in m.get("groups", []) or []:
            for c in g.get("cases", []) or []:
                if c.get("id") == case_id:
                    return m, g, c
    return None, None, None


# ---------------------------------------------------------------------------
# C. INSPECTOR PATCH ROUNDTRIP
# ---------------------------------------------------------------------------
def test_inspector_patches(pid: str) -> None:
    print("\n== C. INSPECTOR PATCH ROUNDTRIP ==")
    r = session.patch(
        f"{API}/projects/{pid}/modules/M1",
        json={"icon": "🚀", "description_md": "**Smoke** flow."},
        timeout=20,
    )
    plan = get_active_plan(pid)
    m1 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M1"), {})
    ok = (
        r.status_code == 200
        and m1.get("icon") == "🚀"
        and m1.get("description_md") == "**Smoke** flow."
    )
    record(
        "5. PATCH module M1 (icon + description_md) persisted",
        ok,
        f"status={r.status_code} icon={m1.get('icon')!r} desc_md={m1.get('description_md')!r}",
    )

    r = session.patch(
        f"{API}/projects/{pid}/groups/G1",
        json={"description_md": "login + checkout", "tags": ["smoke", "p0"]},
        timeout=20,
    )
    plan = get_active_plan(pid)
    g1 = None
    for m in plan.get("modules", []):
        for g in m.get("groups", []):
            if (g.get("id") or g.get("name")) == "G1":
                g1 = g
                break
    ok = (
        r.status_code == 200
        and g1
        and g1.get("description_md") == "login + checkout"
        and g1.get("tags") == ["smoke", "p0"]
    )
    record(
        "6. PATCH group G1 (description_md + tags) persisted",
        bool(ok),
        f"status={r.status_code} desc_md={(g1 or {}).get('description_md')!r} tags={(g1 or {}).get('tags')!r}",
    )

    r = session.patch(
        f"{API}/projects/{pid}/test-cases/caseA",
        json={
            "intent_md": "_Sign up_ a new user.",
            "serial": True,
            "produces": ["user_id"],
            "consumes": ["env_url"],
        },
        timeout=20,
    )
    plan = get_active_plan(pid)
    _, _, cA = find_case(plan, "caseA")
    cA = cA or {}
    ok = (
        r.status_code == 200
        and cA.get("intent_md") == "_Sign up_ a new user."
        and cA.get("serial") is True
        and cA.get("produces") == ["user_id"]
        and cA.get("consumes") == ["env_url"]
    )
    record(
        "7. PATCH /test-cases/caseA persists intent_md/serial/produces/consumes",
        ok,
        f"status={r.status_code} intent_md={cA.get('intent_md')!r} serial={cA.get('serial')} "
        f"produces={cA.get('produces')} consumes={cA.get('consumes')}",
    )


# ---------------------------------------------------------------------------
# D. MOVE
# ---------------------------------------------------------------------------
def test_moves(pid: str) -> None:
    print("\n== D. MOVE ==")
    r = session.post(
        f"{API}/projects/{pid}/test-cases/caseA/move",
        json={"target_module_id": "M2", "target_group_id": "G2", "order": 0},
        timeout=20,
    )
    plan = get_active_plan(pid)
    m2 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M2"), {})
    m1 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M1"), {})
    g2 = next((g for g in m2.get("groups", []) if (g.get("id") or g.get("name")) == "G2"), {})
    g1 = next((g for g in m1.get("groups", []) if (g.get("id") or g.get("name")) == "G1"), {})
    g2_cases = [c.get("id") for c in g2.get("cases", [])]
    g1_cases = [c.get("id") for c in g1.get("cases", [])]
    ok = (
        r.status_code == 200
        and g2_cases
        and g2_cases[0] == "caseA"
        and "caseA" not in g1_cases
    )
    record(
        "8. Move caseA -> M2.G2 index 0 (G1 emptied)",
        ok,
        f"status={r.status_code} G2_cases={g2_cases} G1_cases={g1_cases}",
    )

    r = session.post(
        f"{API}/projects/{pid}/test-cases/caseA/move",
        json={"target_module_id": "M1", "target_group_id": "G1", "order": 0},
        timeout=20,
    )
    plan = get_active_plan(pid)
    m1 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M1"), {})
    g1 = next((g for g in m1.get("groups", []) if (g.get("id") or g.get("name")) == "G1"), {})
    ok = r.status_code == 200 and any(c.get("id") == "caseA" for c in g1.get("cases", []))
    record(
        "9. Move caseA back to M1.G1",
        ok,
        f"status={r.status_code} G1_cases={[c.get('id') for c in g1.get('cases', [])]}",
    )

    r = session.post(
        f"{API}/projects/{pid}/groups/G2/move",
        json={"target_module_id": "M1", "order": 1},
        timeout=20,
    )
    plan = get_active_plan(pid)
    m1 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M1"), {})
    m2 = next((m for m in plan.get("modules", []) if (m.get("id") or m.get("name")) == "M2"), {})
    m1_groups = [g.get("id") or g.get("name") for g in m1.get("groups", [])]
    m2_groups = [g.get("id") or g.get("name") for g in m2.get("groups", [])]
    ok = (
        r.status_code == 200
        and m1_groups == ["G1", "G2"]
        and "G2" not in m2_groups
    )
    record(
        "10. Move G2 -> M1 (order=1)",
        ok,
        f"status={r.status_code} M1.groups={m1_groups} M2.groups={m2_groups}",
    )

    r = session.post(
        f"{API}/projects/{pid}/modules/M2/move",
        json={"order": 0},
        timeout=20,
    )
    plan = get_active_plan(pid)
    mod_order = [m.get("id") or m.get("name") for m in plan.get("modules", [])]
    ok = r.status_code == 200 and mod_order and mod_order[0] == "M2"
    record(
        "11. Move M2 to order 0 (first column)",
        ok,
        f"status={r.status_code} module_order={mod_order}",
    )


# ---------------------------------------------------------------------------
# E. CYCLE REJECTION
# ---------------------------------------------------------------------------
def test_cycle_rejection(pid: str) -> None:
    print("\n== E. CYCLE REJECTION ==")
    r1 = session.patch(
        f"{API}/projects/{pid}/test-cases/caseA",
        json={"depends_on": ["caseB"]},
        timeout=20,
    )
    r2 = session.patch(
        f"{API}/projects/{pid}/test-cases/caseB",
        json={"depends_on": ["caseA"]},
        timeout=20,
    )
    record(
        "12. PATCH cases to set up cycle (A<->B depends_on)",
        r1.status_code == 200 and r2.status_code == 200,
        f"caseA={r1.status_code} caseB={r2.status_code}",
    )

    plan = get_active_plan(pid)
    m_a, g_a, _ = find_case(plan, "caseA")
    target_m = (m_a.get("id") or m_a.get("name")) if m_a else "M1"
    target_g = (g_a.get("id") or g_a.get("name")) if g_a else "G1"
    r = session.post(
        f"{API}/projects/{pid}/test-cases/caseA/move",
        json={"target_module_id": target_m, "target_group_id": target_g, "order": 0},
        timeout=20,
    )
    detail = ""
    try:
        detail = r.json().get("detail", "")
    except Exception:
        detail = r.text
    ok = (
        r.status_code == 400
        and isinstance(detail, str)
        and detail.startswith("Drop rejected — would create a depends_on cycle")
    )
    record(
        "13. Move caseA with cycle present -> 400 with cycle message",
        ok,
        f"status={r.status_code} detail={detail!r}",
    )

    r1 = session.patch(
        f"{API}/projects/{pid}/test-cases/caseA",
        json={"depends_on": []},
        timeout=20,
    )
    r2 = session.patch(
        f"{API}/projects/{pid}/test-cases/caseB",
        json={"depends_on": []},
        timeout=20,
    )
    record(
        "14. Clear depends_on cycle",
        r1.status_code == 200 and r2.status_code == 200,
        f"caseA={r1.status_code} caseB={r2.status_code}",
    )


# ---------------------------------------------------------------------------
# F. NOT-FOUND
# ---------------------------------------------------------------------------
def test_not_found(pid: str) -> None:
    print("\n== F. NOT-FOUND HANDLING ==")
    r = session.patch(
        f"{API}/projects/{pid}/modules/does_not_exist",
        json={"icon": "x"},
        timeout=20,
    )
    record("15. PATCH unknown module -> 404", r.status_code == 404, f"status={r.status_code}")

    r = session.patch(
        f"{API}/projects/{pid}/groups/does_not_exist",
        json={"description_md": "x"},
        timeout=20,
    )
    record("16. PATCH unknown group -> 404", r.status_code == 404, f"status={r.status_code}")

    r = session.post(
        f"{API}/projects/{pid}/test-cases/does_not_exist/move",
        json={"target_module_id": "M1", "target_group_id": "G1", "order": 0},
        timeout=20,
    )
    record("17. Move unknown case -> 404", r.status_code == 404, f"status={r.status_code}")


# ---------------------------------------------------------------------------
# G. FORCE-ABORT POLISH
# ---------------------------------------------------------------------------
def test_force_abort(pid: str) -> None:
    print("\n== G. FORCE-ABORT POLISH ==")
    r = session.post(
        f"{API}/projects/{pid}/execute",
        json={"parallelism": 4},
        timeout=30,
    )
    ok = r.status_code == 200
    eid = (r.json().get("execution_id") or r.json().get("id")) if ok else ""
    record(
        "18. POST /execute (parallelism=4)",
        ok and bool(eid),
        f"status={r.status_code} eid={eid}",
    )
    if not eid:
        record("19-23. Force-abort + assertions", False, "no execution_id")
        return

    time.sleep(0.4)
    r = session.post(
        f"{API}/executions/{eid}/control?action=stop&force=true",
        timeout=20,
    )
    record(
        "19. Force-stop control call",
        r.status_code == 200,
        f"status={r.status_code} body={r.text[:140]}",
    )
    time.sleep(7)

    r = session.get(f"{API}/executions/{eid}", timeout=20)
    body = r.json() if r.status_code == 200 else {}
    status = body.get("status")
    abort_reason = body.get("abort_reason")
    case_runs = body.get("case_runs", [])
    bad_status = [
        cr for cr in case_runs if cr.get("status") not in ("aborted", "passed", "failed")
    ]
    queued_not_aborted = [
        cr for cr in case_runs
        if not cr.get("step_results") and cr.get("status") != "aborted"
    ]
    crashed_with_no_steps = [
        cr for cr in case_runs
        if cr.get("status") == "failed"
        and not cr.get("step_results")
        and isinstance(cr.get("error"), str)
        and cr.get("error", "").startswith("Worker crashed")
    ]
    ok = (
        status == "stopped"
        and abort_reason == "Force-stopped by user"
        and not bad_status
        and not queued_not_aborted
        and not crashed_with_no_steps
    )
    record(
        "20. Force-abort polish — status/abort_reason/case_run statuses",
        ok,
        f"status={status} reason={abort_reason!r} runs={len(case_runs)} "
        f"bad_status={len(bad_status)} queued_not_aborted={len(queued_not_aborted)} "
        f"crashed_no_steps={len(crashed_with_no_steps)} "
        f"sample_runs={[(cr.get('case_id'), cr.get('status'), len(cr.get('step_results') or []), (cr.get('error') or '')[:30]) for cr in case_runs[:6]]}",
    )

    r = session.get(f"{API}/executions/{eid}/events-history", timeout=20)
    events: List[Dict[str, Any]] = []
    if r.status_code == 200:
        try:
            j = r.json()
            events = j if isinstance(j, list) else j.get("events", [])
        except Exception:
            events = []
    step_started = sum(1 for e in events if e.get("event") == "step_started" or e.get("type") == "step_started")
    exec_finished = sum(1 for e in events if e.get("event") == "execution_finished" or e.get("type") == "execution_finished")
    case_started = sum(1 for e in events if e.get("event") == "case_started" or e.get("type") == "case_started")
    ok = case_started >= 1 and exec_finished == 1
    record(
        "21. events-history counters (case_started>=1, execution_finished==1)",
        ok,
        f"case_started={case_started} step_started={step_started} execution_finished={exec_finished}",
    )

    p_in_flight = body.get("parallelism_in_flight")
    p_cap = body.get("parallelism")
    record(
        "22. /executions/{eid} carries parallelism_in_flight + parallelism",
        ("parallelism_in_flight" in body) and ("parallelism" in body),
        f"parallelism_in_flight={p_in_flight} parallelism={p_cap}",
    )

    try:
        r = session.get(f"{API}/executions/{eid}/events", timeout=10, stream=True)
        chunks: List[str] = []
        start = time.time()
        for line in r.iter_lines(decode_unicode=True):
            if line:
                chunks.append(line)
            if any("replay_complete" in c for c in chunks):
                break
            if time.time() - start > 8:
                break
        r.close()
        joined = "\n".join(chunks)
        ok = "replay_complete" in joined
        record(
            "23. SSE /events on finished run streams replay_complete",
            ok,
            f"events_received={len(chunks)} has_replay_complete={'replay_complete' in joined}",
        )
    except Exception as e:
        record("23. SSE /events on finished run streams replay_complete", False, f"error={e}")


# ---------------------------------------------------------------------------
# H. PHASE A + B REGRESSIONS
# ---------------------------------------------------------------------------
def test_regressions(pid: str) -> None:
    print("\n== H. PHASE A + B REGRESSIONS ==")
    r = session.post(
        f"{API}/projects/{pid}/execute",
        json={"parallelism": 6},
        timeout=30,
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    eid2 = body.get("execution_id") or body.get("id") or ""
    record(
        "24. POST /execute (parallelism=6) starts an execution",
        ok and bool(eid2),
        f"status={r.status_code} eid={eid2}",
    )
    if eid2:
        time.sleep(0.3)
        try:
            session.post(
                f"{API}/executions/{eid2}/control?action=stop&force=true",
                timeout=10,
            )
        except Exception:
            pass

    r = session.patch(
        f"{API}/projects/{pid}/test-cases/caseA",
        json={"name": "x", "priority": "low"},
        timeout=20,
    )
    plan = get_active_plan(pid)
    _, _, cA = find_case(plan, "caseA")
    cA = cA or {}
    ok = r.status_code == 200 and cA.get("name") == "x" and cA.get("priority") == "low"
    record(
        "25. Legacy PATCH /test-cases (name + priority) still works",
        ok,
        f"status={r.status_code} name={cA.get('name')!r} priority={cA.get('priority')!r}",
    )


def main() -> int:
    print(f"== Backend under test: {API} ==")
    try:
        login()
    except Exception as e:
        print(f"FATAL: cannot login: {e}")
        return 2

    test_openapi()
    pid, _plan_id = setup_project_and_plan()
    if not pid:
        print("FATAL: setup failed; aborting.")
        return 2

    test_inspector_patches(pid)
    test_moves(pid)
    test_cycle_rejection(pid)
    test_not_found(pid)
    test_force_abort(pid)
    test_regressions(pid)

    print("\n========== SUMMARY ==========")
    passed = sum(1 for _, ok, _ in results if ok)
    failed = [r for r in results if not r[1]]
    for name, ok, _ in results:
        flag = "PASS" if ok else "FAIL"
        print(f"  [{flag}] {name}")
    print(f"\nTotal: {passed}/{len(results)} passed; {len(failed)} failed.")
    if failed:
        print("\nFailures:")
        for name, _, detail in failed:
            print(f"  - {name}: {detail}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
