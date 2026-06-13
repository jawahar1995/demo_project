"""Phase D — Issue-tracker orchestration.

Glue layer between the runner (which fires `case_finished` events) and
the configured provider. Owns the auto-create / auto-comment / auto-
close logic, the Mongo `issue_links` collection, and the persisted-
error log surfaced in the Settings UI.

`issue_links` shape:
    {
      id: <uuid>,                   # our pk
      project_id: str,
      case_id: str,
      provider: "jira"|"linear",
      issue_id: str,                # provider's id (Jira issue id, Linear UUID)
      issue_key: str,               # human-readable (PROJ-123 / TEAM-12)
      url: str,                     # browser-open URL
      status: "open"|"closed",
      created_at, updated_at, closed_at?
    }

Unique index on (project_id, case_id, status="open") to make double-
create races impossible at the DB level.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .issue_trackers import resolve_provider
from .issue_trackers.base import IntegrationError

logger = logging.getLogger("greenlight.integrations.service")


JIRA_PRIORITY_MAP_DEFAULT = {
    "critical": "Highest",
    "high":     "High",
    "medium":   "Medium",
    "low":      "Low",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return f"link_{uuid.uuid4().hex[:12]}"


async def ensure_indexes(db) -> None:
    """Create the (project_id, case_id) unique-on-open index + supporting
    indexes for `issue_links` and `integration_errors`.
    Safe to call repeatedly (idempotent)."""
    try:
        await db.issue_links.create_index(
            [("project_id", 1), ("case_id", 1), ("status", 1)],
            background=True,
            partialFilterExpression={"status": "open"},
            unique=True,
            name="open_link_per_case",
        )
        await db.issue_links.create_index("project_id", background=True)
        await db.issue_links.create_index("issue_id", background=True)
        await db.integration_errors.create_index(
            [("project_id", 1), ("ts_epoch", -1)],
            background=True,
        )
        await db.integration_errors.create_index(
            "ts_epoch",
            expireAfterSeconds=14 * 24 * 60 * 60,  # 14-day TTL
            background=True,
            name="ttl_14d",
        )
    except Exception:  # noqa: BLE001
        pass


async def get_decrypted_config(project: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pull `project.integrations.issue_tracker` and decrypt the token.
    Returns None when no provider is configured."""
    integrations = project.get("integrations") or {}
    cfg = integrations.get("issue_tracker") or {}
    if not cfg or not cfg.get("provider"):
        return None
    out = dict(cfg)
    enc = cfg.get("encrypted_token")
    if enc:
        try:
            from crypto_service import decrypt_secret
            out["token"] = decrypt_secret(enc) or ""
        except Exception:  # noqa: BLE001
            out["token"] = ""
    out.pop("encrypted_token", None)
    return out


async def _log_error(db, project_id: str, kind: str, message: str) -> None:
    try:
        now = datetime.now(timezone.utc)
        await db.integration_errors.insert_one({
            "project_id": project_id,
            "kind": kind,
            "message": (message or "")[:500],
            "ts": now.isoformat(),
            "ts_epoch": now,
        })
    except Exception:  # noqa: BLE001
        logger.exception("integration_errors insert failed")


def _consecutive_pass_count(case_runs: list[Dict[str, Any]], case_id: str, n: int = 2) -> int:
    """Return how many of the most-recent N runs of `case_id` were `passed`.
    Caller passes runs sorted newest-first."""
    seen = 0
    passed = 0
    for r in case_runs:
        if r.get("case_id") != case_id:
            continue
        seen += 1
        if r.get("status") == "passed":
            passed += 1
        else:
            return passed  # streak broken
        if seen >= n:
            break
    return passed


async def maybe_create_or_comment(
    db,
    project: Dict[str, Any],
    execution: Dict[str, Any],
    case_run: Dict[str, Any],
    case_meta: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Auto-create / auto-comment hook. Called per failed case_run.

    Idempotent thanks to the (project_id, case_id, status=open) unique
    partial index — concurrent failures of the same case at the same
    second can't double-create. The losing call gets DuplicateKeyError
    and falls through to the comment path."""
    cfg = await get_decrypted_config(project)
    if not cfg:
        return None
    auto_create_on = cfg.get("auto_create_on") or ["failed"]
    if case_run.get("status") not in auto_create_on:
        return None

    project_id = project["id"]
    case_id = case_run.get("case_id") or ""
    if not case_id:
        return None

    existing = await db.issue_links.find_one(
        {"project_id": project_id, "case_id": case_id, "status": "open"},
        {"_id": 0},
    )

    provider = resolve_provider(cfg)
    if provider is None:
        return None

    # Build the cross-provider payload.
    base = (project.get("_frontend_base") or "").rstrip("/")
    exec_url = (
        f"{base}/projects/{project_id}/executions/{execution['id']}"
        if base else None
    )
    case_run_id = case_run.get("id") or ""
    _ = case_run_id  # reserved for future deep-link-to-case_run
    screenshot_url = None
    last_step = (case_run.get("step_results") or [])[-1:]
    if last_step:
        idx = last_step[0].get("index", 0)
        screenshot_url = (
            f"{base}/api/executions/{execution['id']}/cases/"
            f"{case_id}/screenshot/step_{idx}.png"
        ) if base else None
    trace_url = (
        f"{base}/api/executions/{execution['id']}/cases/{case_id}/trace"
        if base else None
    )
    steps_preview = []
    for s in (case_meta.get("steps") or [])[:3]:
        if isinstance(s, dict):
            d = s.get("description") or s.get("action") or ""
            if d:
                steps_preview.append(d[:120])

    priority_key = (case_meta.get("priority") or "medium").lower()
    priority_jira = (
        cfg.get("priority_map") or JIRA_PRIORITY_MAP_DEFAULT
    ).get(priority_key, "Medium")

    payload = {
        "title": (
            f"[Greenlight] {case_meta.get('case_name') or case_meta.get('name') or case_id} "
            f"failed in {case_meta.get('module_name') or 'execution'}"
        ),
        "body_intro": (
            f"Greenlight detected a test failure for case "
            f"**{case_meta.get('case_name') or case_id}** during run "
            f"{execution.get('id')}."
        ),
        "body_md": (
            f"Greenlight detected a test failure for case "
            f"**{case_meta.get('case_name') or case_id}** during run "
            f"`{execution.get('id')}`.\n\n"
            f"```\n{case_run.get('error') or 'No error message'}\n```\n\n"
            + (f"- environment: `{execution.get('env_name') or 'default'}`\n")
            + (f"- ts: {case_run.get('finished_at') or _now_iso()}\n")
            + (f"\n[Open in Greenlight]({exec_url})\n" if exec_url else "")
            + (f"[Last screenshot]({screenshot_url})\n" if screenshot_url else "")
            + (f"[Playwright trace.zip]({trace_url})\n" if trace_url else "")
        ),
        "error": case_run.get("error") or "Step failed without an error message.",
        "environment": execution.get("env_name") or "default",
        "execution_id": execution.get("id"),
        "case_id": case_id,
        "ts": case_run.get("finished_at") or _now_iso(),
        "steps_preview": steps_preview,
        "priority_name": priority_jira,
        "priority_key": priority_key,
        "labels": ["greenlight", "auto"]
            + ([priority_key] if priority_key else []),
        "exec_url": exec_url,
        "screenshot_url": screenshot_url,
        "trace_url": trace_url,
    }

    if existing:
        # Comment on the existing ticket
        try:
            comment_body = (
                f"Greenlight: case failed again in run `{execution.get('id')}`.\n\n"
                f"Error: {payload['error']}\n"
                + (f"Open: {exec_url}\n" if exec_url else "")
            )
            await provider.add_comment(existing["issue_id"], comment_body)
            await db.issue_links.update_one(
                {"id": existing["id"]},
                {"$set": {"updated_at": _now_iso()}},
            )
            return existing
        except IntegrationError as e:
            await _log_error(db, project_id, "add_comment", str(e))
            return existing

    # Create
    try:
        result = await provider.create_issue(payload)
    except IntegrationError as e:
        await _log_error(db, project_id, "create_issue", str(e))
        return None

    link = {
        "id": _new_id(),
        "project_id": project_id,
        "case_id": case_id,
        "case_name": case_meta.get("case_name") or case_meta.get("name"),
        "provider": provider.name,
        "issue_id": result.get("id") or result.get("key") or "",
        "issue_key": result.get("key") or "",
        "url": result.get("url") or "",
        "status": "open",
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    try:
        await db.issue_links.insert_one(link)
    except Exception:  # noqa: BLE001
        # Likely a unique-index race — another worker won. Re-fetch and
        # comment instead.
        existing2 = await db.issue_links.find_one(
            {"project_id": project_id, "case_id": case_id, "status": "open"},
            {"_id": 0},
        )
        if existing2:
            try:
                await provider.add_comment(
                    existing2["issue_id"],
                    f"Greenlight: race-detected duplicate. Run {execution.get('id')}.",
                )
            except IntegrationError:
                pass
            return existing2
        return None
    return link


async def maybe_close_on_stable(
    db,
    project: Dict[str, Any],
    execution: Dict[str, Any],
    case_run: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Auto-close hook. Called per passed case_run.

    Closes if (a) auto_close_on_stable_run is True, (b) there's an open
    link for this case, AND (c) the last 2 runs of this case_id (this
    one + the prior one) both passed.
    """
    cfg = await get_decrypted_config(project)
    if not cfg or not cfg.get("auto_close_on_stable_run"):
        return None
    project_id = project["id"]
    case_id = case_run.get("case_id") or ""
    if not case_id or case_run.get("status") != "passed":
        return None
    link = await db.issue_links.find_one(
        {"project_id": project_id, "case_id": case_id, "status": "open"},
        {"_id": 0},
    )
    if not link:
        return None

    # Pull last few case_runs for this project + case_id, newest-first
    runs = await db.case_runs.find(
        {"project_id": project_id, "case_id": case_id},
        {"_id": 0, "status": 1, "case_id": 1, "started_at": 1},
    ).sort("started_at", -1).limit(5).to_list(5)
    # `project_id` isn't always denormalised on case_runs — fall back to
    # a join through executions if needed.
    if not runs:
        exec_runs = await db.executions.find(
            {"project_id": project_id},
            {"_id": 0, "id": 1, "started_at": 1},
        ).sort("started_at", -1).limit(5).to_list(5)
        exec_ids = [e["id"] for e in exec_runs]
        runs = await db.case_runs.find(
            {"execution_id": {"$in": exec_ids}, "case_id": case_id},
            {"_id": 0, "status": 1, "case_id": 1, "started_at": 1},
        ).to_list(50)
        runs.sort(key=lambda r: r.get("started_at") or "", reverse=True)

    streak = _consecutive_pass_count(runs, case_id, n=2)
    if streak < 2:
        return None

    provider = resolve_provider(cfg)
    if provider is None:
        return None

    target_state = (
        "Done" if provider.name in ("jira", "linear") else "Done"
    )
    try:
        await provider.transition_issue(link["issue_id"], target_state)
        await provider.add_comment(
            link["issue_id"],
            "Greenlight: case passed 2 consecutive runs, marking stable.",
        )
    except IntegrationError as e:
        await _log_error(db, project_id, "auto_close", str(e))
        return None

    await db.issue_links.update_one(
        {"id": link["id"]},
        {"$set": {
            "status": "closed",
            "closed_at": _now_iso(),
            "updated_at": _now_iso(),
            "closed_by": "auto_close",
        }},
    )
    return {"ok": True, "issue_key": link.get("issue_key")}


def fire_and_forget(coro) -> asyncio.Task:
    """Don't block the runner on integration HTTP. Errors land in
    `integration_errors`."""
    return asyncio.create_task(coro)


async def _maybe_fire_hooks_for_runner(
    db, execution_id: str, project, case_meta: dict, run_id: str, status: str,
):
    """Convenience entry-point used by `runner.dispatcher` after every
    case_finished event. Looks up the latest case_run + execution doc,
    then dispatches auto-create or auto-close as appropriate."""
    try:
        if not project or not project.get("integrations"):
            return
        execution = await db.executions.find_one(
            {"id": execution_id}, {"_id": 0}
        )
        if not execution:
            return
        case_run = await db.case_runs.find_one(
            {"id": run_id}, {"_id": 0}
        ) or {"id": run_id, "case_id": case_meta.get("case_id"), "status": status}
        if status in ("failed", "healed_then_failed"):
            await maybe_create_or_comment(db, project, execution, case_run, case_meta)
        elif status == "passed":
            await maybe_close_on_stable(db, project, execution, case_run)
    except Exception:  # noqa: BLE001
        logger.exception("issue-tracker hooks crashed for run %s", run_id)
