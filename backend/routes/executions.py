"""Execution management routes."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, FileResponse, StreamingResponse
from typing import Dict, Any, List, Optional
from pathlib import Path
import asyncio
import json as _sse_json

from routes.dependencies import get_db
from models.schemas import ExecutionBulkDelete, ExecutionBulkArchive
from utils.helpers import now_iso, _export_filename
from test_runner import STORAGE

router = APIRouter()


async def _artifact_response(
    db,
    execution_id: str,
    case_id: str,
    filename: str,
    media_type: str,
    *,
    store_subpath: Optional[str] = None,
    download_name: Optional[str] = None,
):
    """v1.9.0 BUG-1902 — serve a case artifact from local disk OR the
    configured ArtifactStore.

    The H-3a upload hook pushed artifacts to S3 "so other pods can
    serve them", but the serving routes only ever read local disk.
    On any multi-pod deployment (separate worker service, >1 API
    instance, or a restart that wiped the ephemeral disk) every
    screenshot / trace / video 404'd even though the artifact was
    safely in the store. Resolution order:

      1. local  <STORAGE>/{eid}/{cid}/<filename>           (legacy)
      2. local  <STORAGE>/{eid}/{engine}/{cid}/<filename>  (multi-engine)
      3. store  executions/{eid}/{cid}/<store_subpath>
      4. store  executions/{eid}/{engine}/{cid}/<store_subpath>
    """
    from runner.engine_keys import VALID_ENGINES

    if ".." in filename or "/" in filename:
        raise HTTPException(400, "bad filename")
    sub = store_subpath or filename

    # 1+2 — local disk (same-pod runner, original behaviour).
    candidates = [STORAGE / execution_id / case_id / filename]
    candidates += [
        STORAGE / execution_id / eng / case_id / filename for eng in VALID_ENGINES
    ]
    for path in candidates:
        if path.exists():
            return FileResponse(
                str(path),
                media_type=media_type,
                filename=download_name,
            )

    # 2.5 — Mongo blob fallback (BUG-1902b). The runner mirrors small
    # step screenshots into `artifact_blobs` so deployments without a
    # shared disk or S3 still get working report images.
    try:
        blob = await db.artifact_blobs.find_one(
            {"_id": f"{execution_id}/{case_id}/{filename}"}
        )
        if blob and blob.get("data"):
            return Response(
                bytes(blob["data"]),
                media_type=blob.get("content_type") or media_type,
            )
    except Exception:  # noqa: BLE001
        pass

    # 3+4 — remote artifact store (S3 / R2 / B2 / MinIO).
    try:
        from artifacts.store import get_store, LocalDiskStore
        store = get_store()
        if not isinstance(store, LocalDiskStore):
            keys = [f"executions/{execution_id}/{case_id}/{sub}"]
            keys += [
                f"executions/{execution_id}/{eng}/{case_id}/{sub}"
                for eng in VALID_ENGINES
            ]
            for key in keys:
                try:
                    if await store.exists(key):
                        data = await store.get(key)
                        headers = (
                            {"Content-Disposition": f'attachment; filename="{download_name}"'}
                            if download_name
                            else None
                        )
                        return Response(data, media_type=media_type, headers=headers)
                except Exception:  # noqa: BLE001 — try the next key
                    continue
    except Exception:  # noqa: BLE001 — store misconfigured; fall through to 404
        pass
    return None


async def _exec_access(request: Request, db, execution_id: str, min_role: str = "viewer"):
    """Phase 9.1.5 — load execution then check project membership."""
    from rbac import resolve_project_for_user, _role_at_least
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        raise HTTPException(404, "Execution not found")
    _, role = await resolve_project_for_user(request, db, e["project_id"])
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")
    return e


async def _resolve_execution_stream_access(
    request: Request,
    db,
    execution_id: str,
    *,
    stream_token: Optional[str] = None,
    min_role: str = "viewer",
):
    """Session cookie, Bearer JWT, or short-lived ?token= from stream-token."""
    from rbac import _role_at_least
    from stream_tokens import verify_stream_token

    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        raise HTTPException(404, "Execution not found")

    uid = getattr(request.state, "user_id", None)
    if not uid and stream_token:
        payload = verify_stream_token(stream_token, execution_id)
        if not payload:
            raise HTTPException(401, "Invalid or expired stream token")
        uid = payload.get("sub")
        request.state.user_id = uid

    if not uid:
        raise HTTPException(401, "Not authenticated")

    proj = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0})
    if not proj:
        raise HTTPException(404, "Execution not found")
    user = await db.users.find_one({"id": uid}, {"_id": 0})
    if not user:
        raise HTTPException(401, "User not found")
    if user.get("is_superadmin") or user.get("role") == "admin":
        role = "admin"
    else:
        org_id = proj.get("org_id")
        m = (
            await db.org_members.find_one(
                {"org_id": org_id, "user_id": uid}, {"_id": 0, "role": 1},
            )
            if org_id
            else None
        )
        role = (m or {}).get("role")
        if not role:
            raise HTTPException(404, "Execution not found")
    if not _role_at_least(role, min_role):
        raise HTTPException(403, f"Forbidden — requires {min_role} role (you are {role})")
    return e


@router.get("/executions/{execution_id}/export")
async def export_execution(execution_id: str, request: Request, fmt: str = "csv"):
    """Export an execution report as CSV or XLSX. fmt = csv | xlsx."""
    from exports_service import report_to_csv, report_to_xlsx
    db = get_db()
    e = await _exec_access(request, db, execution_id)
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0}
    ).sort("started_at", 1).to_list(5000)
    if fmt not in ("csv", "xlsx"):
        raise HTTPException(400, "fmt must be csv or xlsx")
    fname = _export_filename(
        f"report_{e.get('project_name','')}_{execution_id}", fmt
    )
    if fmt == "csv":
        data = report_to_csv(e, runs)
        return Response(
            content=data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    data = report_to_xlsx(e, runs)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


async def _filter_execs_by_access(request: Request, db, execution_ids: List[str], min_role: str = "admin") -> List[str]:
    """Phase 9.1.5 — return only the execution ids whose project the
    caller can access at min_role. Admin/superadmin bypass. Used by
    bulk archive/delete to avoid cross-org effects."""
    from rbac import _role_at_least
    if not execution_ids:
        return []
    user_role = getattr(request.state, "user_role", "user")
    is_super = bool(getattr(request.state, "is_superadmin", False))
    if user_role == "admin" or is_super:
        return execution_ids
    org_roles = getattr(request.state, "org_roles", {}) or {}
    rows = await db.executions.find(
        {"id": {"$in": execution_ids}}, {"_id": 0, "id": 1, "project_id": 1},
    ).to_list(len(execution_ids))
    proj_ids = list({r["project_id"] for r in rows if r.get("project_id")})
    if not proj_ids:
        return []
    projects = await db.projects.find(
        {"id": {"$in": proj_ids}}, {"_id": 0, "id": 1, "org_id": 1},
    ).to_list(len(proj_ids))
    allowed_projects = {
        p["id"] for p in projects
        if _role_at_least(org_roles.get(p.get("org_id")), min_role)
    }
    return [r["id"] for r in rows if r["project_id"] in allowed_projects]


@router.post("/executions/bulk-archive")
async def bulk_archive_executions(body: ExecutionBulkArchive, request: Request):
    """Soft-delete / restore a batch of execution reports."""
    db = get_db()
    ids = [i for i in (body.execution_ids or []) if i]
    if not ids:
        raise HTTPException(400, "Provide at least one execution id")
    # Phase 9.1.5 — narrow to executions whose project the caller can admin.
    ids = await _filter_execs_by_access(request, db, ids, "admin")
    if not ids:
        raise HTTPException(403, "No accessible executions to archive")
    if body.archived:
        running = await db.executions.find(
            {"id": {"$in": ids}, "status": {"$in": ["running", "paused"]}},
            {"_id": 0, "id": 1},
        ).to_list(len(ids))
        if running:
            raise HTTPException(
                409,
                f"{len(running)} execution(s) are still running — stop them first "
                f"(e.g. {running[0]['id']}).",
            )
    res = await db.executions.update_many(
        {"id": {"$in": ids}},
        {"$set": {"archived": bool(body.archived), "archived_at": now_iso() if body.archived else None}},
    )
    return {
        "matched": res.matched_count,
        "modified": res.modified_count,
        "archived": bool(body.archived),
    }


@router.post("/executions/bulk-delete")
async def bulk_delete_executions(body: ExecutionBulkDelete, request: Request):
    """Delete multiple execution reports + their case_runs + llm_usage rows."""
    db = get_db()
    ids = [i for i in (body.execution_ids or []) if i]
    if not ids:
        raise HTTPException(400, "Provide at least one execution id")
    # Phase 9.1.5 — narrow to executions whose project the caller can admin.
    ids = await _filter_execs_by_access(request, db, ids, "admin")
    if not ids:
        raise HTTPException(403, "No accessible executions to delete")

    running = await db.executions.find(
        {"id": {"$in": ids}, "status": {"$in": ["running", "paused"]}},
        {"_id": 0, "id": 1},
    ).to_list(len(ids))
    if running:
        raise HTTPException(
            409,
            f"{len(running)} execution(s) are still running — stop them first "
            f"(e.g. {running[0]['id']}).",
        )

    ex_res = await db.executions.delete_many({"id": {"$in": ids}})
    cr_res = await db.case_runs.delete_many({"execution_id": {"$in": ids}})
    lu_res = await db.llm_usage.delete_many({"execution_id": {"$in": ids}})
    # v1.9.0 memory pass — also drop the per-execution live-stream docs
    # and mirrored screenshot blobs so deleted runs free their storage.
    try:
        await db.live_frames.delete_many({"_id": {"$in": ids}})
        await db.live_watchers.delete_many({"_id": {"$in": ids}})
        await db.artifact_blobs.delete_many({"execution_id": {"$in": ids}})
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass
    return {
        "deleted_executions": ex_res.deleted_count,
        "deleted_case_runs": cr_res.deleted_count,
        "deleted_llm_usage": lu_res.deleted_count,
    }


@router.post("/executions/{execution_id}/control")
async def execution_control(execution_id: str, action: str, request: Request, force: bool = False):
    """action = pause | resume | stop | take_control | release_control"""
    db = get_db()
    if action not in ("pause", "resume", "stop", "take_control", "release_control"):
        raise HTTPException(400, "Invalid action")
    e = await _exec_access(request, db, execution_id, "editor")
    if action == "take_control":
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {"interactive_control": True, "updated_at": now_iso()}},
        )
        return {"ok": True, "control": action}
    if action == "release_control":
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {"interactive_control": False, "updated_at": now_iso()}},
        )
        return {"ok": True, "control": action}
    if action == "pause":
        await db.executions.update_one({"id": execution_id}, {"$set": {"control": "pause_requested"}})
    elif action == "stop":
        from test_runner import force_abort_execution
        from runner.queue import signal_force_abort
        killed = False
        if force:
            killed = await force_abort_execution(db, execution_id)
            await signal_force_abort(
                db, execution_id,
                requested_by=getattr(request.state, "user_id", None) if hasattr(request, "state") else None,
            )
        await db.executions.update_one(
            {"id": execution_id},
            {"$set": {
                "control": "stop_requested",
                "status": "stopped",
                "finished_at": now_iso(),
                **({"abort_reason": "Force-stopped by user"} if force else {}),
            }},
        )
        return {"ok": True, "control": action, "force": bool(force), "killed": killed}
    elif action == "resume":
        if e.get("status") != "paused":
            raise HTTPException(400, "Execution is not paused")
        await db.executions.update_one({"id": execution_id}, {"$set": {"control": "running", "status": "running"}})
        project = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0})
        from utils.helpers import _resolve_plan, _filter_plan_by_selection
        plan = await _resolve_plan(e["project_id"], e.get("plan_id"))
        if not plan:
            raise HTTPException(404, "Plan no longer exists")
        sel = e.get("selection") or {}
        selected_plan = _filter_plan_by_selection(
            plan,
            case_ids=sel.get("case_ids"),
            group_ids=sel.get("group_ids"),
            module_ids=sel.get("module_ids"),
        )
        from test_runner import execute_test_plan
        asyncio.create_task(execute_test_plan(
            db, execution_id, project, selected_plan, resume=True,
            parallelism=e.get("requested_parallelism"),
            requested_engines=e.get("requested_engines") or None,
        ))
    return {"ok": True, "control": action}


@router.get("/projects/{project_id}/executions")
async def list_executions(
    project_id: str,
    request: Request,
    trigger: Optional[str] = None,
    include_archived: bool = False,
    archived_only: bool = False,
    status: Optional[str] = None,
    limit: int = 500,
):
    """List executions with optional filters.

    Phase 7.3 — added ``status`` and ``limit`` so the new "Live Running"
    pill on ``/projects/:id`` can cheaply poll ``?status=running&limit=1``
    without pulling the full 500-row history every 5 s.

    Phase 9.1 — gated by project org membership to prevent cross-org
    enumeration of executions from a known project_id.
    """
    from rbac import resolve_project_for_user
    db = get_db()
    await resolve_project_for_user(request, db, project_id)
    q: Dict[str, Any] = {"project_id": project_id}
    if trigger:
        wants = [t.strip() for t in trigger.split(",") if t.strip()]
        if "cicd" in wants or "external" in wants:
            wants = list({*wants, "api", "cicd"})
        if wants:
            q["trigger"] = {"$in": wants}
    if archived_only:
        q["archived"] = True
    elif not include_archived:
        q["archived"] = {"$ne": True}
    if status:
        wants = [s.strip() for s in status.split(",") if s.strip()]
        if wants:
            q["status"] = {"$in": wants} if len(wants) > 1 else wants[0]
    # Clamp limit to a safe ceiling; the original behaviour was 500 rows.
    cap = max(1, min(int(limit or 500), 500))
    items = (
        await db.executions.find(q, {"_id": 0})
        .sort("started_at", -1)
        .to_list(cap)
    )
    return items


@router.get("/executions/{execution_id}")
async def get_execution(execution_id: str, request: Request):
    from rbac import resolve_project_for_user
    db = get_db()
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        raise HTTPException(404, "Execution not found")
    await resolve_project_for_user(request, db, e["project_id"])
    runs = await db.case_runs.find({"execution_id": execution_id}, {"_id": 0}).to_list(10000)
    e["case_runs"] = runs
    e["parallelism_in_flight"] = sum(
        1 for r in runs if r.get("status") == "running"
    )
    e["parallelism"] = e.get("parallelism") or e.get("requested_parallelism") or None
    return e


def _sse_format(event: Dict[str, Any]) -> str:
    """Format a single event for the SSE wire protocol."""
    type_ = event.get("type") or "message"
    data = _sse_json.dumps(event, separators=(",", ":"), default=str)
    seq = event.get("seq")
    head = f"id: {seq}\nevent: {type_}\n" if seq else f"event: {type_}\n"
    return f"{head}data: {data}\n\n"


def _rollup_accessibility(runs: List[dict]) -> Dict[str, Any]:
    violations: List[dict] = []
    steps_with_audit = 0
    failed_steps = 0
    severity_counts = {"critical": 0, "serious": 0, "moderate": 0, "minor": 0}
    for run in runs:
        case_name = run.get("case_name") or run.get("case_id")
        for sr in run.get("step_results") or []:
            audit = sr.get("accessibility_audit")
            if not audit:
                continue
            steps_with_audit += 1
            if audit.get("ok") is False:
                failed_steps += 1
            for v in audit.get("violations") or []:
                row = dict(v)
                row["case_name"] = case_name
                row["step_index"] = sr.get("index")
                violations.append(row)
                sev = v.get("impact", "minor")
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
    ok = failed_steps == 0 and len(violations) == 0
    return {
        "ok": ok,
        "steps_audited": steps_with_audit,
        "failed_steps": failed_steps,
        "violation_count": len(violations),
        "severity_counts": severity_counts,
        "violations": violations[:100],
        "message": (
            "No accessibility violations in this execution."
            if ok
            else f"{len(violations)} violation(s) across {failed_steps} step(s)."
        ),
    }


@router.get("/executions/{execution_id}/accessibility-summary")
async def get_execution_accessibility_summary(execution_id: str, request: Request):
    db = get_db()
    await _exec_access(request, db, execution_id)
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0},
    ).to_list(500)
    return {"execution_id": execution_id, **_rollup_accessibility(runs)}


@router.get("/executions/{execution_id}/agent-summary")
async def get_execution_agent_summary(execution_id: str, request: Request):
    db = get_db()
    e = await _exec_access(request, db, execution_id)
    summary = e.get("agent_summary")
    if summary:
        return {"execution_id": execution_id, "status": e.get("agent_summary_status", "ready"), "summary": summary}
    return {
        "execution_id": execution_id,
        "status": e.get("agent_summary_status") or "pending",
        "summary": None,
    }


@router.post("/executions/{execution_id}/agent-summary/generate")
async def regenerate_execution_agent_summary(execution_id: str, request: Request):
    db = get_db()
    await _exec_access(request, db, execution_id, min_role="editor")
    from agent_summary_service import generate_execution_agent_summary

    doc = await generate_execution_agent_summary(db, execution_id, force=True)
    if not doc:
        raise HTTPException(400, "Could not generate agent summary for this execution")
    return {"execution_id": execution_id, "status": "ready", "summary": doc}


@router.post("/executions/{execution_id}/stream-token")
async def execution_stream_token(execution_id: str, request: Request):
    """Issue a 15-minute scoped token for SSE / screenshot WebSocket."""
    db = get_db()
    await _exec_access(request, db, execution_id)
    from stream_tokens import issue_stream_token

    uid = getattr(request.state, "user_id", None)
    return issue_stream_token(execution_id, uid or "")


@router.get("/executions/{execution_id}/events")
async def execution_events_stream(
    execution_id: str,
    request: Request,
    after_seq: int = 0,
    since: int = 0,
    limit: int = 2000,
    token: Optional[str] = None,
):
    """Server-Sent Events stream of execution events.

    ``after_seq`` / ``since`` are interchangeable (``since`` is the
    Phase 10 idiom). ``limit`` caps the initial replay batch (default
    2000 — kept for live joiners; the dedicated ``/timeline`` REST
    endpoint pages the full history)."""
    # Allow `since` as an alias for `after_seq` (Phase 10 idiom).
    if since and not after_seq:
        after_seq = since
    if limit < 1:
        limit = 1
    elif limit > 10000:
        limit = 10000
    db = get_db()
    e = await _resolve_execution_stream_access(
        request, db, execution_id, stream_token=token,
    )

    from runner.events import EVENT_BUS

    async def event_generator():
        try:
            history = await EVENT_BUS.history(
                db, execution_id, after_seq=after_seq, limit=limit,
            )
        except Exception:
            history = []
        for ev in history:
            yield _sse_format(ev)

        terminal = (e.get("status") in ("passed", "failed", "stopped"))
        if terminal:
            yield _sse_format({
                "execution_id": execution_id,
                "seq": (history[-1]["seq"] if history else 0) + 1,
                "type": "replay_complete",
                "ts": now_iso(),
                "payload": {},
            })
            while True:
                try:
                    await asyncio.sleep(15.0)
                    yield ": keepalive\n\n"
                except asyncio.CancelledError:
                    return

        q = await EVENT_BUS.subscribe(execution_id)
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                except asyncio.CancelledError:
                    return
                if after_seq and ev.get("seq", 0) <= after_seq:
                    continue
                safe = {k: v for k, v in ev.items() if k != "ts_epoch"}
                yield _sse_format(safe)
        finally:
            await EVENT_BUS.unsubscribe(execution_id, q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/executions/{execution_id}/events-history")
async def execution_events_history(
    execution_id: str,
    request: Request,
    after_seq: int = 0,
    limit: int = 2000,
    token: Optional[str] = None,
):
    """Plain JSON array of persisted events."""
    db = get_db()
    await _resolve_execution_stream_access(
        request, db, execution_id, stream_token=token,
    )
    from runner.events import EVENT_BUS
    items = await EVENT_BUS.history(db, execution_id, after_seq=after_seq, limit=limit)
    return {"execution_id": execution_id, "events": items, "count": len(items)}


# ---- Phase 10.1 — Timeline replay (paginated, total-aware) ------------


@router.get("/executions/{execution_id}/timeline")
async def execution_timeline(
    execution_id: str,
    request: Request,
    since: int = 0,
    limit: int = 5000,
):
    """Paginated replay of persisted ``execution_events`` for the
    Phase 10 vertical timeline.

    Response shape:

        {
          "execution_id": str,
          "events": [ ... ],
          "count": int,           # rows in this response
          "total_count": int,     # total rows in this execution (post-`since` filter)
          "next_since": int|None, # seq to pass back to get the next page (None when exhausted)
          "has_more": bool,
        }

    ``limit`` is clamped to [1, 10000]. Default 5000 — sized so the vast
    majority of executions fit in a single response and the client can
    skip paging entirely.
    """
    if limit < 1:
        limit = 1
    elif limit > 10000:
        limit = 10000
    if since < 0:
        since = 0
    db = get_db()
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0, "id": 1, "project_id": 1})
    if not e:
        raise HTTPException(404, "Execution not found")
    # Same ACL as the SSE / history endpoints.
    from rbac import resolve_project_for_user
    await resolve_project_for_user(request, db, e["project_id"])

    from runner.events import EVENT_BUS
    events = await EVENT_BUS.history(
        db, execution_id, after_seq=since, limit=limit,
    )
    # `total_count` is the number of rows in this collection *after* the
    # `since` filter — lets the client know whether to page. One extra
    # Mongo count (cheap, indexed by `exec_seq`).
    q: Dict[str, Any] = {"execution_id": execution_id}
    if since:
        q["seq"] = {"$gt": since}
    total = await db.execution_events.count_documents(q)
    next_since: Optional[int] = events[-1]["seq"] if events and len(events) >= limit else None
    return {
        "execution_id": execution_id,
        "events": events,
        "count": len(events),
        "total_count": total,
        "next_since": next_since,
        "has_more": next_since is not None,
    }


@router.get("/executions/{execution_id}/cases/{case_id}")
async def get_case_run(execution_id: str, case_id: str, request: Request):
    db = get_db()
    await _exec_access(request, db, execution_id)
    run_id = f"{execution_id}_{case_id}"
    r = await db.case_runs.find_one({"id": run_id}, {"_id": 0})
    if not r:
        raise HTTPException(404, "Case run not found")
    return r


@router.get("/executions/{execution_id}/cases/{case_id}/screenshot/{filename}")
async def get_screenshot(execution_id: str, case_id: str, filename: str, request: Request):
    db = get_db()
    await _exec_access(request, db, execution_id)
    resp = await _artifact_response(
        db, execution_id, case_id, filename, "image/png",
        store_subpath=f"screenshots/{filename}",
    )
    if resp is None:
        raise HTTPException(
            404,
            "Screenshot not found — the artifact is not on this API instance's "
            "disk and no shared artifact store (S3_BUCKET etc.) is configured. "
            "Multi-pod deployments must set the S3_* env vars on BOTH the "
            "worker and the API tier.",
        )
    return resp


@router.get("/executions/{execution_id}/cases/{case_id}/trace")
async def get_case_trace(execution_id: str, case_id: str, request: Request):
    """Download the Playwright trace.zip for a case run."""
    db = get_db()
    await _exec_access(request, db, execution_id)
    resp = await _artifact_response(
        db, execution_id, case_id, "trace.zip", "application/zip",
        download_name=f"{execution_id}_{case_id}_trace.zip",
    )
    if resp is None:
        raise HTTPException(404, "Trace not found — was the case run before trace was enabled?")
    return resp


@router.get("/executions/{execution_id}/cases/{case_id}/video")
async def get_case_video(execution_id: str, case_id: str, request: Request):
    """Stream the case's recorded mp4-equivalent (Playwright records in webm)."""
    db = get_db()
    await _exec_access(request, db, execution_id)
    resp = await _artifact_response(
        db, execution_id, case_id, "case.webm", "video/webm",
        store_subpath="video.webm",
    )
    if resp is None:
        raise HTTPException(404, "Video not recorded for this case")
    return resp


@router.get("/executions/{execution_id}/llm-usage")
async def execution_llm_usage(execution_id: str, request: Request):
    """Per-execution AI token + cost drilldown."""
    db = get_db()
    execu = await _exec_access(request, db, execution_id)
    rows = await db.llm_usage.find(
        {"execution_id": execution_id},
        {"_id": 0},
    ).to_list(5000)

    plan_id = execu.get("plan_id")
    case_map: Dict[str, Dict[str, Any]] = {}
    plan_name = ""
    if plan_id:
        plan = await db.test_plans.find_one({"id": plan_id}, {"_id": 0})
        if plan:
            plan_name = plan.get("name") or ""
            for m in plan.get("modules", []) or []:
                for g in m.get("groups", []) or []:
                    for c in g.get("cases", []) or []:
                        case_map[c.get("id")] = {
                            "case_name": c.get("name") or c.get("id"),
                            "group_id": g.get("id"),
                            "group_name": g.get("name") or g.get("id"),
                            "module_id": m.get("id"),
                            "module_name": m.get("name") or m.get("id"),
                        }

    totals = {"prompt": 0, "completion": 0, "total": 0, "cost_usd": 0.0, "calls": 0}
    by_case: Dict[str, Dict[str, Any]] = {}
    by_group: Dict[str, Dict[str, Any]] = {}
    by_module: Dict[str, Dict[str, Any]] = {}
    by_op: Dict[str, Dict[str, Any]] = {}
    models_set: Dict[str, Dict[str, Any]] = {}

    def _bump(bucket: dict, r: dict):
        bucket["prompt"] = bucket.get("prompt", 0) + r.get("prompt_tokens", 0)
        bucket["completion"] = bucket.get("completion", 0) + r.get("completion_tokens", 0)
        bucket["total"] = bucket.get("total", 0) + r.get("total_tokens", 0)
        bucket["cost_usd"] = round(bucket.get("cost_usd", 0.0) + r.get("cost_usd", 0.0), 6)
        bucket["calls"] = bucket.get("calls", 0) + 1

    for r in rows:
        _bump(totals, r)
        _bump(by_op.setdefault(r.get("op") or "unknown", {}), r)
        m_key = r.get("model") or "?"
        ms = models_set.setdefault(
            m_key,
            {"model": m_key, "provider": r.get("provider") or "?"},
        )
        _bump(ms, r)

        cid = r.get("case_id")
        if cid:
            info = case_map.get(cid) or {}
            bucket = by_case.setdefault(
                cid,
                {
                    "case_id": cid,
                    "case_name": info.get("case_name") or cid,
                    "group_id": info.get("group_id"),
                    "group_name": info.get("group_name"),
                    "module_id": info.get("module_id"),
                    "module_name": info.get("module_name"),
                },
            )
            _bump(bucket, r)
            if info.get("group_id"):
                gbucket = by_group.setdefault(
                    info["group_id"],
                    {
                        "group_id": info["group_id"],
                        "group_name": info.get("group_name"),
                        "module_id": info.get("module_id"),
                        "module_name": info.get("module_name"),
                    },
                )
                _bump(gbucket, r)
            if info.get("module_id"):
                mbucket = by_module.setdefault(
                    info["module_id"],
                    {
                        "module_id": info["module_id"],
                        "module_name": info.get("module_name"),
                    },
                )
                _bump(mbucket, r)

    def _sorted(items: list) -> list:
        items.sort(key=lambda x: -x.get("cost_usd", 0))
        return items

    return {
        "execution_id": execution_id,
        "plan_id": plan_id,
        "plan_name": plan_name,
        "totals": totals,
        "models": _sorted(list(models_set.values())),
        "by_op": [{"op": k, **v} for k, v in by_op.items()],
        "by_case": _sorted(list(by_case.values())),
        "by_group": _sorted(list(by_group.values())),
        "by_module": _sorted(list(by_module.values())),
    }


@router.get("/executions/{execution_id}/report.pdf")
async def execution_pdf(execution_id: str, request: Request):
    db = get_db()
    e = await _exec_access(request, db, execution_id)
    project = await db.projects.find_one({"id": e["project_id"]}, {"_id": 0}) or {}
    runs = await db.case_runs.find({"execution_id": execution_id}, {"_id": 0}).to_list(10000)
    e["case_runs"] = runs
    from pdf_report import build_execution_pdf
    pdf_bytes = build_execution_pdf(e, project, STORAGE)
    filename = f"qassist_{execution_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.post("/executions/{execution_id}/reconcile")
async def reconcile_execution(execution_id: str):
    """Force-reconcile orphaned case_runs inside a failed/stopped execution."""
    db = get_db()
    e = await db.executions.find_one({"id": execution_id}, {"_id": 0})
    if not e:
        raise HTTPException(404, "Execution not found")
    if e.get("status") in ("running", "queued"):
        raise HTTPException(
            400,
            "Execution is still live — stop it first, then reconcile.",
        )
    now = now_iso()
    orphans = await db.case_runs.find(
        {
            "execution_id": execution_id,
            "status": {"$in": ["running", "queued"]},
        },
        {"_id": 0, "id": 1, "step_results": 1},
    ).to_list(20000)
    for r in orphans:
        steps = r.get("step_results") or []
        for s in steps:
            if s.get("status") in ("running", "queued", None):
                s["status"] = "failed"
                s["error"] = (
                    s.get("error")
                    or "Execution stopped mid-step — marked failed on reconcile."
                )
        await db.case_runs.update_one(
            {"id": r["id"]},
            {"$set": {
                "status": "failed",
                "finished_at": now,
                "error": "Execution stopped — case marked failed on reconcile.",
                "step_results": steps,
            }},
        )
    runs = await db.case_runs.find(
        {"execution_id": execution_id}, {"_id": 0, "status": 1}
    ).to_list(20000)
    passed_n = sum(1 for r in runs if r.get("status") == "passed")
    failed_n = sum(1 for r in runs if r.get("status") == "failed")
    await db.executions.update_one(
        {"id": execution_id},
        {"$set": {
            "passed": passed_n,
            "failed": failed_n,
            "current_case_id": None,
            "current_case_name": None,
            "current_step_index": None,
            "current_step_total": None,
            "current_step_description": None,
        }},
    )
    return {
        "ok": True,
        "reconciled_case_runs": len(orphans),
        "passed": passed_n,
        "failed": failed_n,
    }
# v1.9.0 — end of module.
