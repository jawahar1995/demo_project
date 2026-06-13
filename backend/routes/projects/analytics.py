"""Analytics, health, failure-clusters, and LLM usage routes."""
from fastapi import APIRouter, HTTPException, Request
from typing import Dict, Any, Optional

from routes.dependencies import get_db

router = APIRouter()

@router.get("/projects/{project_id}/analytics")
async def project_analytics(project_id: str, request: Request, tags: Optional[str] = None):
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    execs = await db.executions.find({"project_id": project_id}, {"_id": 0}).sort("started_at", 1).to_list(500)
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()]
    all_runs = await db.case_runs.find(
        {"execution_id": {"$in": [e["id"] for e in execs]}}, {"_id": 0}
    ).to_list(50000)
    all_tags = sorted({t for r in all_runs for t in (r.get("tags") or []) if isinstance(t, str)})
    runs = all_runs
    if tag_list:
        runs = [r for r in all_runs if any(t in (r.get("tags") or []) for t in tag_list)]
        exec_ids_with_match = {r["execution_id"] for r in runs}
        execs = [e for e in execs if e["id"] in exec_ids_with_match]
    timeline = [
        {
            "id": e["id"],
            "started_at": e.get("started_at"),
            "passed": e.get("passed", 0),
            "failed": e.get("failed", 0),
            "total": e.get("total_cases", 0),
        }
        for e in execs
    ]
    total_runs = len(execs)
    last = execs[-1] if execs else None
    pass_rate = 0
    if tag_list:
        if last:
            last_runs = [r for r in runs if r["execution_id"] == last["id"]]
            passed = sum(1 for r in last_runs if r["status"] == "passed")
            tot = len(last_runs)
            pass_rate = round(100 * passed / tot) if tot else 0
    elif last and last.get("total_cases"):
        pass_rate = round(100 * last.get("passed", 0) / last["total_cases"])

    by_case: Dict[str, Dict[str, int]] = {}
    for r in runs:
        d = by_case.setdefault(r["case_id"], {"name": r.get("case_name", r["case_id"]), "passed": 0, "failed": 0})
        if r["status"] == "passed":
            d["passed"] += 1
        elif r["status"] == "failed":
            d["failed"] += 1
    flaky = [
        {"case_id": k, "name": v["name"], "passed": v["passed"], "failed": v["failed"]}
        for k, v in by_case.items() if v["passed"] > 0 and v["failed"] > 0
    ]

    return {
        "total_runs": total_runs,
        "pass_rate": pass_rate,
        "timeline": timeline,
        "flaky_cases": flaky,
        "last_execution": last,
        "tags_applied": tag_list,
        "available_tags": all_tags,
    }


@router.get("/projects/{project_id}/self-heal-stats")
async def project_self_heal_stats(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)

    execs = await db.executions.find(
        {"project_id": project_id}, {"_id": 0, "id": 1}
    ).to_list(1000)
    exec_ids = [e["id"] for e in execs]

    runs = await db.case_runs.find(
        {"execution_id": {"$in": exec_ids}},
        {"_id": 0},
    ).to_list(50000)

    auto_recovered = sum(1 for r in runs if r.get("self_healed") is True)
    total_failures = sum(1 for r in runs if r.get("status") == "failed")

    latest_by_case: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        cid = r.get("case_id")
        if not cid:
            continue
        prev = latest_by_case.get(cid)
        ts = r.get("finished_at") or r.get("started_at") or ""
        if not prev or ts > (prev.get("finished_at") or prev.get("started_at") or ""):
            latest_by_case[cid] = r

    stuck = [
        {
            "case_id": cid,
            "case_name": r.get("case_name"),
            "module_name": r.get("module_name"),
            "group_name": r.get("group_name"),
            "last_error": next(
                (s.get("error") for s in (r.get("step_results") or []) if s.get("status") == "failed"),
                None,
            ),
        }
        for cid, r in latest_by_case.items()
        if r.get("status") == "failed" and not r.get("self_healed")
    ]

    return {
        "auto_recovered": auto_recovered,
        "total_failures": total_failures,
        "recovery_rate": round(100 * auto_recovered / total_failures) if total_failures else 0,
        "stuck_cases": stuck,
        "manual_minutes_saved": auto_recovered * 15,
    }


@router.get("/projects/{project_id}/health")
async def project_health(project_id: str, request: Request):
    from datetime import timedelta, datetime, timezone
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)

    execs = await db.executions.find(
        {"project_id": project_id}, {"_id": 0}
    ).sort("started_at", -1).to_list(200)

    exec_ids = [e["id"] for e in execs]
    all_runs = await db.case_runs.find(
        {"execution_id": {"$in": exec_ids}}, {"_id": 0}
    ).to_list(50000)

    # health score based on pass rate + flakiness
    total_finished = sum(1 for e in execs if e.get("status") in ("passed", "failed", "stopped"))
    if total_finished == 0:
        recent_pass_rate = 0
        health_score = 0
    else:
        passed = sum(e.get("passed", 0) for e in execs if e.get("status") in ("passed", "failed", "stopped"))
        total = sum(e.get("total_cases", 0) for e in execs if e.get("status") in ("passed", "failed", "stopped"))
        recent_pass_rate = round(100 * passed / total) if total > 0 else 0

    # flaky detection
    by_case: Dict[str, Dict[str, Any]] = {}
    for r in all_runs:
        cid = r["case_id"]
        d = by_case.setdefault(cid, {
            "case_id": cid, "name": r.get("case_name", cid),
            "module": r.get("module_name", ""),
            "passed": 0, "failed": 0
        })
        if r["status"] == "passed":
            d["passed"] += 1
        elif r["status"] == "failed":
            d["failed"] += 1

    flaky_cases = [v for v in by_case.values() if v["passed"] > 0 and v["failed"] > 0]
    flaky_count = len(flaky_cases)
    total_cases = len(by_case)
    flaky_pct = round(100 * flaky_count / total_cases) if total_cases > 0 else 0

    # recovery rate + MTTR from self-heal stats
    auto_recovered = sum(1 for r in all_runs if r.get("self_healed") is True)
    total_failures = sum(1 for r in all_runs if r.get("status") == "failed")
    recovery_rate = round(100 * auto_recovered / total_failures) if total_failures else 0

    # approximate MTTR (recovered failures × 15 min estimate)
    mttr_minutes = 15 if auto_recovered > 0 else 0

    # pass rate delta (compare last 7 days vs prior 7 days)
    now = datetime.now(timezone.utc)
    week_ago = (now - timedelta(days=7)).isoformat()
    two_weeks_ago = (now - timedelta(days=14)).isoformat()

    recent_execs = [e for e in execs if e.get("started_at", "") >= week_ago
                    and e.get("status") in ("passed", "failed", "stopped")]
    prior_execs = [e for e in execs if two_weeks_ago <= e.get("started_at", "") < week_ago
                   and e.get("status") in ("passed", "failed", "stopped")]

    def _pass_rate(ex_list):
        p = sum(e.get("passed", 0) for e in ex_list)
        t = sum(e.get("total_cases", 0) for e in ex_list)
        return round(100 * p / t) if t > 0 else 0

    recent_pr = _pass_rate(recent_execs)
    prior_pr = _pass_rate(prior_execs)
    pass_rate_delta = recent_pr - prior_pr

    # pass rate sparkline (last 10 executions)
    exec_pass_rates = []
    pass_rate_sparkline = []
    for e in reversed(execs[:10]):
        if e.get("total_cases"):
            pr = round(100 * e.get("passed", 0) / e["total_cases"])
            exec_pass_rates.append({
                "pass_rate": pr,
                "plan_name": e.get("plan_name", "")
            })
            pass_rate_sparkline.append({"pass_rate": pr})

    # flaky trend (last 10 executions)
    flaky_trend = []
    for e in reversed(execs[:10]):
        eid = e["id"]
        e_runs = [r for r in all_runs if r["execution_id"] == eid]
        e_by_case = {}
        for r in e_runs:
            c = e_by_case.setdefault(r["case_id"], {"passed": 0, "failed": 0})
            if r["status"] == "passed": c["passed"] += 1
            elif r["status"] == "failed": c["failed"] += 1
        e_flaky = sum(1 for c in e_by_case.values() if c["passed"] > 0 and c["failed"] > 0)
        flaky_trend.append({"flaky_count": e_flaky})

    # executions per week
    recent_week_execs = [e for e in execs if e.get("started_at", "") >= week_ago]
    executions_per_week = len(recent_week_execs)

    # month total cases executed
    month_ago = (now - timedelta(days=30)).isoformat()
    month_execs = [e for e in execs if e.get("started_at", "") >= month_ago]
    month_total_cases_executed = sum(e.get("total_cases", 0) for e in month_execs)

    # suggested remediations
    suggested_remediations = []
    if recovery_rate < 30:
        suggested_remediations.append("Self-heal recovery rate is low — consider reviewing selectors for frequently failing cases.")
    if flaky_pct > 20:
        suggested_remediations.append(f"High flakiness ({flaky_pct}%) — review timing-dependent cases and add explicit wait conditions.")
    if recent_pr < 80 and total_finished > 0:
        suggested_remediations.append("Pass rate has dropped — check recent deployment for regressions.")
    if pass_rate_delta < -10:
        suggested_remediations.append(f"Pass rate dropped {abs(pass_rate_delta)}% vs last week — investigate recent changes.")

    # top failing cases
    top_failing = sorted(
        [v for v in by_case.values() if v["failed"] > 0],
        key=lambda x: -x["failed"]
    )[:10]

    health_score = min(100, max(0,
        recent_pr
        - (flaky_pct * 0.5)
        + (recovery_rate * 0.3)
    ))
    health_score = round(health_score)

    return {
        "health_score": health_score,
        "recent_pass_rate": recent_pr,
        "pass_rate_delta": pass_rate_delta,
        "pass_rate_sparkline": pass_rate_sparkline,
        "flaky_count": flaky_count,
        "flaky_pct": flaky_pct,
        "flaky_trend": flaky_trend,
        "recovery_rate": recovery_rate,
        "mttr_minutes": mttr_minutes,
        "exec_pass_rates": exec_pass_rates,
        "total_cases": total_cases,
        "executions_per_week": executions_per_week,
        "month_total_cases_executed": month_total_cases_executed,
        "suggested_remediations": suggested_remediations,
        "top_failing_cases": top_failing,
    }


@router.get("/projects/{project_id}/failure-clusters")
async def project_failure_clusters(project_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    project, _role = await resolve_project_for_user(request, db, project_id)

    execs = await db.executions.find(
        {"project_id": project_id}, {"_id": 0, "id": 1}
    ).to_list(500)
    exec_ids = [e["id"] for e in execs]

    all_runs = await db.case_runs.find(
        {"execution_id": {"$in": exec_ids}, "status": "failed"},
        {"_id": 0},
    ).to_list(50000)

    pattern_map: Dict[str, Dict[str, Any]] = {}
    for r in all_runs:
        error = None
        step_action = None
        for s in r.get("step_results") or []:
            if s.get("status") == "failed":
                error = s.get("error") or error
                step_action = s.get("action") or step_action
        if not error:
            error = r.get("error") or "Unknown error"

        key = error[:200]
        if key not in pattern_map:
            pattern_map[key] = {
                "pattern": error,
                "sample_action": step_action,
                "occurrences": 0,
                "affected_count": 0,
                "affected_cases": [],
            }
        pattern_map[key]["occurrences"] += 1
        case_key = r.get("case_id", "")
        existing = [c for c in pattern_map[key]["affected_cases"] if c["case_id"] == case_key]
        if not existing:
            pattern_map[key]["affected_cases"].append({
                "case_id": r.get("case_id", ""),
                "case_name": r.get("case_name", r.get("case_id", "")),
                "module_name": r.get("module_name", ""),
                "group_name": r.get("group_name", ""),
                "fail_count": 1,
            })
            pattern_map[key]["affected_count"] += 1
        else:
            existing[0]["fail_count"] += 1

    clusters = sorted(pattern_map.values(), key=lambda x: -x["occurrences"])[:20]

    return {"clusters": clusters}


@router.get("/projects/{project_id}/llm-usage")
async def project_llm_usage(project_id: str, request: Request, days: int = 30):
    from rbac import resolve_project_for_user
    from llm_usage import aggregate_llm_usage
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    data = await aggregate_llm_usage(db, project_ids=[project_id], days=days)
    return data
