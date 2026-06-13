"""Customer Service domain — feedback, tickets, ticket conversations, and
admin analytics. Routes are mounted onto the existing `api_router` in
server.py via `mount_routes(router, db, deps)`.

Collections:
- feedback:    {id, user_id, user_email, category, message, created_at}
- tickets:     {id, user_id, user_email, subject, body, priority, status,
                comments: [{id, author_id, author_role, body, created_at}],
                created_at, updated_at}
- cs_settings: singleton doc {id="default", notify_webhook_url,
                notify_enabled, notify_events: [...], updated_at, updated_by}
"""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timezone
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from notify_service import detect_provider, post_ticket_alert

logger = logging.getLogger(__name__)


TICKET_STATUSES = ("open", "in_progress", "waiting_customer", "resolved", "closed")
TICKET_PRIORITIES = ("low", "medium", "high", "urgent")
CS_NOTIFY_EVENTS = ("new_ticket", "new_message", "status_change")
CS_SETTINGS_ID = "default"


class FeedbackIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=3, max_length=4000)
    rating: Optional[int] = Field(default=None, ge=1, le=5)


class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=8000)
    priority: str = Field(default="medium")


class TicketPatch(BaseModel):
    status: Optional[str] = None
    priority: Optional[str] = None


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class CsSettingsPatch(BaseModel):
    notify_webhook_url: Optional[str] = None
    notify_enabled: Optional[bool] = None
    notify_events: Optional[List[str]] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _spawn_alert(coro) -> None:
    """Schedule a fire-and-forget alert without blocking the request response.
    Errors are logged in notify_service; we never bubble them to the caller."""
    try:
        asyncio.create_task(coro)
    except RuntimeError:
        # No running loop (sync context, e.g. tests) — drop silently.
        try:
            coro.close()
        except Exception:
            pass


async def _load_cs_settings(db) -> dict:
    doc = await db.cs_settings.find_one({"id": CS_SETTINGS_ID}, {"_id": 0})
    if not doc:
        return {
            "id": CS_SETTINGS_ID,
            "notify_webhook_url": "",
            "notify_enabled": False,
            "notify_events": list(CS_NOTIFY_EVENTS),
        }
    # Backfill defaults so partial upserts (which set only patched fields)
    # don't leak `undefined` into the UI for fields the admin has never
    # touched. Defaults: events = ALL, others = falsy.
    doc.setdefault("notify_webhook_url", "")
    doc.setdefault("notify_enabled", False)
    doc.setdefault("notify_events", list(CS_NOTIFY_EVENTS))
    return doc


async def _maybe_notify_ticket(db, event: str, ticket: dict, actor: Optional[dict] = None,
                                body_preview: Optional[str] = None) -> None:
    """Fire-and-forget notification for ticket events, gated by CS settings."""
    settings = await _load_cs_settings(db)
    if not settings.get("notify_enabled"):
        return
    url = settings.get("notify_webhook_url") or ""
    if not url:
        return
    if event not in (settings.get("notify_events") or list(CS_NOTIFY_EVENTS)):
        return
    _spawn_alert(post_ticket_alert(url, event, ticket, actor, body_preview))


def mount_routes(api_router: APIRouter, db, deps) -> None:
    get_current_user = deps["get_current_user"]
    require_admin = deps["require_admin"]

    # ----------------- Feedback --------------------------------------

    @api_router.post("/feedback")
    async def create_feedback(
        body: FeedbackIn,
        user: dict = Depends(get_current_user),
    ):
        doc = {
            "id": "fb_" + uuid.uuid4().hex[:16],
            "user_id": user["id"],
            "user_email": user["email"],
            "user_name": user.get("name") or "",
            "category": body.category,
            "message": body.message,
            "rating": body.rating,
            "created_at": _now(),
        }
        await db.feedback.insert_one(dict(doc))
        return doc

    @api_router.get("/feedback")
    async def list_feedback(user: dict = Depends(get_current_user)):
        # Admins see everyone's feedback; users see their own.
        query = {} if (user.get("role") == "admin") else {"user_id": user["id"]}
        rows = await db.feedback.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
        return rows

    # ----------------- Tickets ---------------------------------------

    @api_router.post("/tickets")
    async def create_ticket(
        body: TicketIn,
        user: dict = Depends(get_current_user),
    ):
        prio = body.priority if body.priority in TICKET_PRIORITIES else "medium"
        doc = {
            "id": "tk_" + uuid.uuid4().hex[:16],
            "user_id": user["id"],
            "user_email": user["email"],
            "user_name": user.get("name") or "",
            "subject": body.subject,
            "body": body.body,
            "priority": prio,
            "status": "open",
            "comments": [],
            "created_at": _now(),
            "updated_at": _now(),
        }
        await db.tickets.insert_one(dict(doc))
        await _maybe_notify_ticket(db, "new_ticket", doc, actor=user, body_preview=body.body)
        return doc

    @api_router.get("/tickets")
    async def list_tickets(
        status: Optional[str] = None,
        user: dict = Depends(get_current_user),
    ):
        query: dict = {} if user.get("role") == "admin" else {"user_id": user["id"]}
        if status and status in TICKET_STATUSES:
            query["status"] = status
        rows = await db.tickets.find(query, {"_id": 0}).sort("updated_at", -1).to_list(500)
        return rows

    @api_router.get("/tickets/{ticket_id}")
    async def get_ticket(
        ticket_id: str,
        user: dict = Depends(get_current_user),
    ):
        t = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
        if not t:
            raise HTTPException(404, "Ticket not found")
        if user.get("role") != "admin" and t.get("user_id") != user["id"]:
            raise HTTPException(403, "Not your ticket")
        return t

    @api_router.patch("/tickets/{ticket_id}")
    async def update_ticket(
        ticket_id: str,
        patch: TicketPatch,
        user: dict = Depends(get_current_user),
    ):
        t = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
        if not t:
            raise HTTPException(404, "Ticket not found")
        is_admin = user.get("role") == "admin"
        if not is_admin and t.get("user_id") != user["id"]:
            raise HTTPException(403, "Not your ticket")
        upd: dict = {}
        if patch.status is not None:
            if patch.status not in TICKET_STATUSES:
                raise HTTPException(400, f"status must be one of {list(TICKET_STATUSES)}")
            # non-admins can only close their own ticket
            if not is_admin and patch.status not in ("closed",):
                raise HTTPException(403, "Only admins can change status")
            upd["status"] = patch.status
        if patch.priority is not None and is_admin:
            if patch.priority not in TICKET_PRIORITIES:
                raise HTTPException(400, f"priority must be one of {list(TICKET_PRIORITIES)}")
            upd["priority"] = patch.priority
        if not upd:
            return t
        upd["updated_at"] = _now()
        await db.tickets.update_one({"id": ticket_id}, {"$set": upd})
        updated = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
        if "status" in upd:
            await _maybe_notify_ticket(db, "status_change", updated or t, actor=user)
        return updated

    @api_router.post("/tickets/{ticket_id}/comments")
    async def add_comment(
        ticket_id: str,
        body: CommentIn,
        user: dict = Depends(get_current_user),
    ):
        t = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
        if not t:
            raise HTTPException(404, "Ticket not found")
        is_admin = user.get("role") == "admin"
        if not is_admin and t.get("user_id") != user["id"]:
            raise HTTPException(403, "Not your ticket")
        comment = {
            "id": "cm_" + uuid.uuid4().hex[:12],
            "author_id": user["id"],
            "author_email": user["email"],
            "author_name": user.get("name") or "",
            "author_role": user.get("role") or "user",
            "body": body.body,
            "created_at": _now(),
        }
        new_status = t.get("status") or "open"
        # Auto-advance status based on who commented (admin reply → waiting,
        # user reply → in_progress). Keeps the admin inbox triaged for free.
        if is_admin and new_status in ("open", "in_progress"):
            new_status = "waiting_customer"
        elif not is_admin and new_status == "waiting_customer":
            new_status = "in_progress"
        await db.tickets.update_one(
            {"id": ticket_id},
            {
                "$push": {"comments": comment},
                "$set": {"status": new_status, "updated_at": _now()},
            },
        )
        updated = await db.tickets.find_one({"id": ticket_id}, {"_id": 0})
        await _maybe_notify_ticket(
            db, "new_message", updated or t, actor=user, body_preview=body.body
        )
        return updated

    # ----------------- Admin: notification settings -----------------

    @api_router.get("/cs/settings")
    async def get_cs_settings(_: dict = Depends(require_admin)):
        return await _load_cs_settings(db)

    @api_router.put("/cs/settings")
    async def update_cs_settings(
        patch: CsSettingsPatch,
        admin: dict = Depends(require_admin),
    ):
        upd: dict = {}
        if patch.notify_webhook_url is not None:
            url = (patch.notify_webhook_url or "").strip()
            if url:
                provider = detect_provider(url)
                if provider == "generic":
                    raise HTTPException(
                        400,
                        "Webhook URL must be Slack (hooks.slack.com), Microsoft Teams "
                        "(*.webhook.office.com or *.logic.azure.com), or Discord "
                        "(discord.com / discordapp.com).",
                    )
            upd["notify_webhook_url"] = url
        if patch.notify_enabled is not None:
            upd["notify_enabled"] = bool(patch.notify_enabled)
        if patch.notify_events is not None:
            for ev in patch.notify_events:
                if ev not in CS_NOTIFY_EVENTS:
                    raise HTTPException(
                        400,
                        f"event must be one of {list(CS_NOTIFY_EVENTS)}",
                    )
            upd["notify_events"] = list(patch.notify_events)
        if not upd:
            return await _load_cs_settings(db)
        upd["updated_at"] = _now()
        upd["updated_by"] = admin.get("email")
        await db.cs_settings.update_one(
            {"id": CS_SETTINGS_ID},
            {"$set": upd, "$setOnInsert": {"id": CS_SETTINGS_ID}},
            upsert=True,
        )
        return await _load_cs_settings(db)

    @api_router.post("/cs/settings/test")
    async def test_cs_notification(_: dict = Depends(require_admin)):
        """Send a synthetic ticket alert through the configured webhook so the
        admin can verify it lands in the right channel."""
        settings = await _load_cs_settings(db)
        url = settings.get("notify_webhook_url") or ""
        if not url:
            raise HTTPException(400, "No webhook URL configured")
        synthetic = {
            "id": "tk_test_" + uuid.uuid4().hex[:8],
            "user_email": "test@greenlight.example",
            "subject": "Greenlight: notification test ✓",
            "priority": "high",
            "status": "open",
        }
        ok = await post_ticket_alert(
            url,
            "new_ticket",
            synthetic,
            actor={"email": "test@greenlight.example", "role": "user"},
            body_preview=(
                "This is a test message from Greenlight to verify your "
                "Customer Service notification webhook. If you can read this, "
                "you're all set — real ticket events will arrive here too."
            ),
        )
        if not ok:
            raise HTTPException(
                502,
                "The webhook URL is configured but the test post failed. "
                "Check the URL is still valid and try again.",
            )
        return {"sent": True, "provider": detect_provider(url)}

    # ----------------- Admin analytics -------------------------------

    @api_router.get("/admin/oldest-open-tickets")
    async def oldest_open_tickets(
        limit: int = 5,
        _: dict = Depends(require_admin),
    ):
        """Return the N oldest still-open tickets, sorted oldest-first.
        Used by the Dashboard widget so admins land on stale tickets first.
        Open = status in {open, in_progress, waiting_customer}."""
        n = max(1, min(int(limit or 5), 25))
        rows = (
            await db.tickets.find(
                {"status": {"$in": ["open", "in_progress", "waiting_customer"]}},
                {
                    "_id": 0,
                    "id": 1,
                    "subject": 1,
                    "priority": 1,
                    "status": 1,
                    "user_email": 1,
                    "user_name": 1,
                    "created_at": 1,
                    "updated_at": 1,
                },
            )
            .sort("created_at", 1)
            .to_list(n)
        )
        now = datetime.now(timezone.utc)
        out = []
        for t in rows:
            ca = t.get("created_at")
            age_seconds = None
            if isinstance(ca, str) and ca:
                try:
                    dt = datetime.fromisoformat(ca.replace("Z", "+00:00"))
                    age_seconds = max(0, int((now - dt).total_seconds()))
                except Exception:
                    age_seconds = None
            out.append({**t, "age_seconds": age_seconds})
        return {"tickets": out}

    @api_router.get("/admin/customer-analytics")
    async def customer_analytics(
        limit: int = 10,
        _: dict = Depends(require_admin),
    ):
        """Top users by project count, executions, AI spend.
        Returns per-user aggregates + global totals so the admin can see
        at a glance who their heaviest customers are."""
        users = await db.users.find({}, {"_id": 0, "password_hash": 0}).to_list(1000)
        # Index lookup helpers
        project_counts = {}
        async for p in db.projects.find(
            {}, {"_id": 0, "created_by": 1}
        ):
            uid = p.get("created_by") or "__anon__"
            project_counts[uid] = project_counts.get(uid, 0) + 1

        exec_counts = {}
        async for e in db.executions.find(
            {}, {"_id": 0, "triggered_by": 1}
        ):
            uid = e.get("triggered_by") or "__anon__"
            exec_counts[uid] = exec_counts.get(uid, 0) + 1

        # AI spend per user — join llm_usage.triggered_by where present,
        # fall back to aggregation by created_by on projects.
        spend = {}
        async for r in db.llm_usage.find({}, {"_id": 0, "user_id": 1, "cost_usd": 1}):
            uid = r.get("user_id") or "__anon__"
            spend[uid] = round(spend.get(uid, 0) + float(r.get("cost_usd") or 0), 6)

        tickets_open_by_user = {}
        async for t in db.tickets.find(
            {"status": {"$in": ["open", "in_progress", "waiting_customer"]}},
            {"_id": 0, "user_id": 1},
        ):
            uid = t.get("user_id")
            if uid:
                tickets_open_by_user[uid] = tickets_open_by_user.get(uid, 0) + 1

        rows = []
        for u in users:
            uid = u.get("id")
            rows.append(
                {
                    "user_id": uid,
                    "email": u.get("email"),
                    "name": u.get("name"),
                    "role": u.get("role") or "user",
                    "created_at": u.get("created_at"),
                    "projects": project_counts.get(uid, 0),
                    "executions": exec_counts.get(uid, 0),
                    "ai_spend_usd": round(spend.get(uid, 0), 6),
                    "open_tickets": tickets_open_by_user.get(uid, 0),
                }
            )
        rows.sort(
            key=lambda r: (
                -r["ai_spend_usd"],
                -r["executions"],
                -r["projects"],
            )
        )

        totals = {
            "users": len(users),
            "projects": sum(project_counts.values()),
            "executions": sum(exec_counts.values()),
            "ai_spend_usd": round(sum(spend.values()), 6),
            "open_tickets": sum(tickets_open_by_user.values()),
            "open_feedback": await db.feedback.estimated_document_count(),
        }
        return {"totals": totals, "top_users": rows[: max(1, min(limit, 100))]}
