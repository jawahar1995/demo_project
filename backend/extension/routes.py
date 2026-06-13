"""Phase F-1 — Extension recording REST endpoints.

Exposes the four ingestion endpoints under `/api/extension/...` plus the
JWT-issuance route under `/api/auth/issue-extension-token`. The routes
are mounted on the existing `api_router` in `server.py` via
`mount_routes(api_router, db, deps)`.

Storage:
    db.recordings    — one doc per session (TTL 7 days while not finalized)
                        On finalize, the TTL field is unset → the doc lives
                        forever (small, ~few KB) so we can audit later.

Auth:
    All routes require a valid JWT — including ones issued by
    `create_extension_token`. The middleware in server.py already
    decodes any JWT signed with our secret, so the `extension: True`
    claim doesn't need special handling here. We just look up the user
    via `request.state.user_id`.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from extension.converter import convert_recording_to_case


# ---------------------------------------------------------------- pydantic


class ExtensionTokenOut(BaseModel):
    extension_token: str
    expires_at: str


class RecordingCreate(BaseModel):
    project_id: str
    plan_id: Optional[str] = None
    name: Optional[str] = None
    start_url: Optional[str] = None


class RecordingEventBatch(BaseModel):
    events: List[Dict[str, Any]] = Field(default_factory=list)


class RecordingFinalize(BaseModel):
    case_name: Optional[str] = None
    module_name: Optional[str] = "Recorded"
    group_name: Optional[str] = "Recorded sessions"


# ---------------------------------------------------------------- helpers


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    import uuid
    return f"{prefix}{uuid.uuid4().hex[:12]}"


async def ensure_indexes(db) -> None:
    """TTL index on `recordings.ttl_at` — Mongo deletes the doc the
    moment `ttl_at` is in the past. We unset `ttl_at` on finalize so
    finalized recordings stick around for audit/debugging."""
    try:
        await db.recordings.create_index(
            "ttl_at",
            expireAfterSeconds=0,
            background=True,
            name="ttl_recordings",
        )
    except Exception:  # noqa: BLE001 — index might already exist
        pass
    try:
        await db.recordings.create_index("project_id", background=True)
        await db.recordings.create_index("user_id", background=True)
    except Exception:  # noqa: BLE001
        pass


def _resolve_user_id(request: Request) -> str:
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(401, "Not authenticated")
    return uid


async def _resolve_target_plan(db, project_id: str, plan_id_hint: Optional[str]) -> Dict[str, Any]:
    """Return a plan doc to append the recorded case into. Falls back
    to the project's active plan, then to any plan, then creates a
    fresh `Recorded` plan if the project has none yet."""
    if plan_id_hint:
        plan = await db.test_plans.find_one(
            {"id": plan_id_hint, "project_id": project_id}, {"_id": 0}
        )
        if plan:
            return plan
        raise HTTPException(404, "plan_id not found in this project")
    project = await db.projects.find_one(
        {"id": project_id}, {"_id": 0, "active_plan_id": 1}
    )
    active_id = (project or {}).get("active_plan_id")
    if active_id:
        plan = await db.test_plans.find_one(
            {"id": active_id, "project_id": project_id}, {"_id": 0}
        )
        if plan:
            return plan
    # Any plan
    plan = await db.test_plans.find_one({"project_id": project_id}, {"_id": 0})
    if plan:
        return plan
    # No plans yet — create a starter
    plan_id = _new_id("plan_")
    doc = {
        "id": plan_id,
        "project_id": project_id,
        "name": "Recorded",
        "description": "Auto-created by the Greenlight Recorder extension.",
        "modules": [],
        "ai_generated": False,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    await db.test_plans.insert_one(dict(doc))
    await db.projects.update_one(
        {"id": project_id}, {"$set": {"active_plan_id": plan_id}}
    )
    return doc


def _ensure_recorded_module_group(plan: Dict[str, Any], module_name: str, group_name: str):
    """Find or create the `Recorded` module + group in the plan
    in-place. Returns (module, group)."""
    modules = plan.setdefault("modules", [])
    target_mod = next(
        (m for m in modules if (m.get("name") or "").strip().lower() == module_name.strip().lower()),
        None,
    )
    if target_mod is None:
        target_mod = {
            "id": _new_id("mod_"),
            "name": module_name,
            "description": "Cases captured via the Greenlight Recorder Chrome extension.",
            "icon": "🎬",
            "groups": [],
        }
        modules.append(target_mod)
    groups = target_mod.setdefault("groups", [])
    target_grp = next(
        (g for g in groups if (g.get("name") or "").strip().lower() == group_name.strip().lower()),
        None,
    )
    if target_grp is None:
        target_grp = {
            "id": _new_id("grp_"),
            "name": group_name,
            "description": "Auto-created bucket for recorded sessions.",
            "tags": ["recorded"],
            "cases": [],
        }
        groups.append(target_grp)
    target_grp.setdefault("cases", [])
    return target_mod, target_grp


# ---------------------------------------------------------------- mount


def mount_routes(api_router: APIRouter, db, deps: Dict[str, Any]) -> None:
    """Mount all extension + token-issuance routes onto api_router.

    `deps` must contain `get_current_user` (FastAPI dependency).
    """
    get_current_user = deps["get_current_user"]

    # ------ JWT issuance ------------------------------------------------
    @api_router.post("/auth/issue-extension-token", response_model=ExtensionTokenOut)
    async def issue_extension_token(user: dict = Depends(get_current_user)):
        from auth import create_extension_token  # local import — avoid cycles
        out = create_extension_token(
            user_id=user["id"],
            email=user.get("email") or "",
            role=user.get("role") or "user",
        )
        return ExtensionTokenOut(**out)

    # ------ Recording lifecycle ----------------------------------------
    @api_router.post("/extension/recordings")
    async def create_recording(body: RecordingCreate, request: Request):
        user_id = _resolve_user_id(request)
        project = await db.projects.find_one({"id": body.project_id}, {"_id": 0})
        if not project:
            raise HTTPException(404, "Project not found")
        plan = await _resolve_target_plan(db, body.project_id, body.plan_id)
        rec_id = _new_id("rec_")
        now = datetime.now(timezone.utc)
        doc = {
            "id": rec_id,
            "project_id": body.project_id,
            "plan_id": plan["id"],
            "user_id": user_id,
            "name": (body.name or "").strip() or None,
            "start_url": body.start_url or "",
            "events": [],
            "status": "recording",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            # TTL — unset on finalize so finalized recordings persist
            "ttl_at": now + timedelta(days=7),
        }
        await db.recordings.insert_one(dict(doc))
        return {
            "recording_id": rec_id,
            "project_id": body.project_id,
            "plan_id": plan["id"],
            "expires_at": (now + timedelta(days=7)).isoformat(),
        }

    @api_router.post("/extension/recordings/{recording_id}/events")
    async def append_events(recording_id: str, body: RecordingEventBatch, request: Request):
        _ = _resolve_user_id(request)
        rec = await db.recordings.find_one({"id": recording_id}, {"_id": 0})
        if not rec:
            raise HTTPException(404, "Recording not found")
        if rec.get("status") == "finalized":
            raise HTTPException(409, "Recording is already finalized")

        # Defensive masking — if any password-shaped event slipped through
        # without the masked flag, re-mask here so a misbehaving extension
        # build can never leak plaintext into Mongo.
        cleaned: List[Dict[str, Any]] = []
        for ev in body.events:
            if not isinstance(ev, dict):
                continue
            ev = dict(ev)
            sel = ev.get("selectors") or {}
            looks_pw = (
                ev.get("masked") is True
                or (ev.get("input_type") or "").lower() == "password"
                or (ev.get("tag") or "").lower() == "input"
                and "password" in (str(sel.get("css") or "") + " "
                                   + str(sel.get("aria_label") or "") + " "
                                   + str(sel.get("test_id") or "")).lower()
            )
            if looks_pw:
                ev["masked"] = True
                ev["value"] = "<masked>"
            cleaned.append(ev)

        await db.recordings.update_one(
            {"id": recording_id},
            {
                "$push": {"events": {"$each": cleaned}},
                "$set": {"updated_at": _now_iso()},
            },
        )
        rec2 = await db.recordings.find_one({"id": recording_id}, {"_id": 0, "events": 1})
        return {
            "appended": len(cleaned),
            "total_events": len((rec2 or {}).get("events") or []),
        }

    @api_router.post("/extension/recordings/{recording_id}/finalize")
    async def finalize_recording(recording_id: str, body: RecordingFinalize, request: Request):
        _ = _resolve_user_id(request)
        rec = await db.recordings.find_one({"id": recording_id}, {"_id": 0})
        if not rec:
            raise HTTPException(404, "Recording not found")
        if rec.get("status") == "finalized":
            return {
                "ok": True,
                "already_finalized": True,
                "case_id": rec.get("case_id"),
                "plan_id": rec.get("plan_id"),
                "module_id": rec.get("module_id"),
                "group_id": rec.get("group_id"),
                "step_count": rec.get("step_count") or 0,
            }

        plan = await _resolve_target_plan(db, rec["project_id"], rec.get("plan_id"))
        case = convert_recording_to_case(rec, case_name=body.case_name)
        case_id = _new_id("case_")
        case["id"] = case_id
        case["case_id"] = case_id

        module, group = _ensure_recorded_module_group(
            plan, body.module_name or "Recorded", body.group_name or "Recorded sessions"
        )
        group.setdefault("cases", []).append(case)

        await db.test_plans.update_one(
            {"id": plan["id"]},
            {"$set": {"modules": plan["modules"], "updated_at": _now_iso()}},
        )

        # Phase F-2 — AI step generalisation. The BG task is owned by
        # the FastAPI app (`app.state.bg_tasks`), NOT the request, so it
        # survives the response returning. We await it for ≤4s
        # synchronously to include enriched fields in the response when
        # they're ready in time; otherwise the response goes out with
        # the deterministic shape and the task continues, patching the
        # case for the frontend to re-fetch.
        ai_enriched = None
        try:
            from extension.generalizer import generalize_and_patch
            project = await db.projects.find_one({"id": rec["project_id"]}, {"_id": 0})
            if project is not None:
                plan_fresh = await db.test_plans.find_one({"id": plan["id"]}, {"_id": 0})
                if plan_fresh is not None:
                    app = request.app
                    if not hasattr(app.state, "bg_tasks"):
                        app.state.bg_tasks = set()
                    coro = generalize_and_patch(
                        db,
                        recording=rec,
                        project=project,
                        plan=plan_fresh,
                        case_id=case_id,
                        user_supplied_case_name=bool((body.case_name or "").strip()),
                        timeout_s=30.0,
                    )
                    bg_task = asyncio.create_task(coro)
                    app.state.bg_tasks.add(bg_task)
                    bg_task.add_done_callback(app.state.bg_tasks.discard)
                    # Try to include the enriched payload in the sync
                    # response — but DON'T cancel the task if the
                    # await times out. asyncio.shield protects from
                    # cancellation; the task continues independently.
                    try:
                        ai_enriched = await asyncio.wait_for(
                            asyncio.shield(bg_task), timeout=4.0
                        )
                    except asyncio.TimeoutError:
                        ai_enriched = None  # patch continues in BG
        except Exception:  # noqa: BLE001 — generalizer should never raise
            ai_enriched = None

        # Re-read the case so we can return whatever the generalizer
        # actually persisted (name / module move).
        plan_after = await db.test_plans.find_one({"id": plan["id"]}, {"_id": 0})
        final_case_name = case.get("name")
        final_module_id = module["id"]
        final_group_id = group["id"]
        if plan_after:
            for m in plan_after.get("modules", []):
                for g in m.get("groups", []) or []:
                    for c in g.get("cases", []) or []:
                        if c.get("id") == case_id:
                            final_case_name = c.get("name") or final_case_name
                            final_module_id = m.get("id") or final_module_id
                            final_group_id = g.get("id") or final_group_id

        await db.recordings.update_one(
            {"id": recording_id},
            {
                "$set": {
                    "status": "finalized",
                    "finalized_at": _now_iso(),
                    "case_id": case_id,
                    "plan_id": plan["id"],
                    "module_id": final_module_id,
                    "group_id": final_group_id,
                    "step_count": len(case.get("steps") or []),
                    "ai_enriched": bool(ai_enriched),
                },
                "$unset": {"ttl_at": ""},
            },
        )

        return {
            "ok": True,
            "case_id": case_id,
            "plan_id": plan["id"],
            "module_id": final_module_id,
            "group_id": final_group_id,
            "step_count": len(case.get("steps") or []),
            "case_name": final_case_name,
            "ai_enriched": ai_enriched if ai_enriched else None,
        }

    @api_router.get("/extension/recordings/{recording_id}")
    async def get_recording(recording_id: str, request: Request):
        _ = _resolve_user_id(request)
        rec = await db.recordings.find_one({"id": recording_id}, {"_id": 0})
        if not rec:
            raise HTTPException(404, "Recording not found")
        # ttl_at is a datetime — stringify so the response is JSON-safe.
        if isinstance(rec.get("ttl_at"), datetime):
            rec["ttl_at"] = rec["ttl_at"].isoformat()
        return rec
