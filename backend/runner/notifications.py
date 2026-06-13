"""Execution notifications — stuck-alert webhooks and GitHub PR comments."""
from __future__ import annotations

import os
from typing import Optional

async def _notify_stuck_threshold_if_needed(db, execution_id: str):
    """Post a Slack/Discord/generic webhook alert when stuck cases >= threshold for this execution.

    A 'stuck' case here = failed AND not self-healed in THIS execution.

    Also applies project.notify_routes: for each rule matching the priority
    and/or tag of a stuck case, collect slack mentions (prepended to webhook
    message) and email recipients (targeted email via Resend).

    P1 addition: always posts an execution summary (pass/fail overview)
    when notify_enabled is true — not just on the stuck threshold.
    """
    from notify_service import (
        post_stuck_alert, compute_routing, post_routed_email_alert,
        post_execution_summary_alert,
    )

    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        return
    project = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0})
    if not project or not project.get("notify_enabled"):
        return
    webhook_url = (project.get("notify_webhook_url") or "").strip()

    summary_ok = False
    if webhook_url:
        summary_ok = await post_execution_summary_alert(webhook_url, e, project)

    threshold = int(project.get("notify_threshold") or 5)

    runs = await db.case_runs.find(
        {"execution_id": execution_id, "status": "failed"}, {"_id": 0}
    ).to_list(10000)
    stuck = []
    for r in runs:
        if r.get("self_healed") is True:
            continue
        failed_step = next(
            (s for s in r.get("step_results", []) if s.get("status") == "failed"),
            None,
        )
        stuck.append({
            "case_id": r.get("case_id"),
            "case_name": r.get("case_name"),
            "module_name": r.get("module_name"),
            "group_name": r.get("group_name"),
            "priority": r.get("priority"),
            "tags": r.get("tags") or [],
            "error": ((failed_step or {}).get("error") or "")[:240],
        })
    if len(stuck) < threshold:
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "notify": {
                    "posted": summary_ok,
                    "summary_only": True,
                    "stuck_count": len(stuck),
                    "threshold": threshold,
                    "at": _now_iso(),
                }
            }},
        )
        return

    routing = compute_routing(project.get("notify_routes") or [], stuck)
    mentions = routing["mentions"]
    route_emails = routing["emails"]
    matched_cases = routing["matched_cases"]

    ok = False
    if webhook_url:
        ok = await post_stuck_alert(
            webhook_url, project, execution_id, stuck, len(runs), threshold,
            mentions=mentions or None,
        )
    email_ok = False
    if route_emails and matched_cases:
        email_ok = await post_routed_email_alert(
            db, project, execution_id, matched_cases, route_emails
        )

    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "notify": {
                "posted": bool(summary_ok or ok),
                "summary_ok": summary_ok,
                "stuck_count": len(stuck),
                "threshold": threshold,
                "at": _now_iso(),
                "routed_mentions": mentions,
                "routed_emails": route_emails,
                "routed_email_ok": bool(email_ok),
                "matched_case_ids": [c.get("case_id") for c in matched_cases],
            }
        }},
    )



async def _notify_agent_thread_if_needed(db, execution_id: str):
    """D2 — post the run-finished Adaptive Card back into the Teams
    thread that requested this run (chat-approved runs carry an
    `agent_thread` stamp). Independent of project notify_enabled: the
    person who asked in chat gets told in chat, full stop."""
    try:
        from agent_bot import notify_agent_thread_run_finished
        await notify_agent_thread_run_finished(db, execution_id)
    except Exception:
        import logging
        logging.getLogger("greenlight.agent_bot").exception(
            "agent thread run-finished notify failed for %s", execution_id,
        )


async def _post_github_comment_if_needed(db, execution_id: str):
    from github_service import post_pr_comment, post_check_and_comment, build_pr_comment

    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e or not e.get("github"):
        return
    gh = e["github"]
    project = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0})
    token = (project or {}).get("github_token") or ""
    if not token or not gh.get("repo") or not gh.get("pr_number"):
        return
    frontend_url = os.environ.get("FRONTEND_PUBLIC_URL", "")

    head_sha = gh.get("head_sha") or gh.get("sha")
    if head_sha and token and gh.get("repo"):
        ok = await post_check_and_comment(
            token, gh["repo"], head_sha, gh["pr_number"],
            e, frontend_url, e["project_id"],
        )
    else:
        body = build_pr_comment(e, frontend_url, e["project_id"])
        ok = await post_pr_comment(token, gh["repo"], gh["pr_number"], body)

    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {"github.comment_posted": bool(ok)}},
    )


