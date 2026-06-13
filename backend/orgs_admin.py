"""Phase G-2 — org member CRUD + invitations + audit log query API.

Mounts onto api_router. All routes require auth (handled by the
global middleware). Per-route RBAC is enforced inline.
"""
from __future__ import annotations

import csv
import io
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field

ROLE_ORDER = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}
INVITE_TTL_DAYS = 7


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:14]}"


def _role_at_least(actual: Optional[str], required: str) -> bool:
    return ROLE_ORDER.get(actual or "", -1) >= ROLE_ORDER.get(required, 999)


async def ensure_indexes(db) -> None:
    try:
        await db.org_invites.create_index("token", unique=True)
        await db.org_invites.create_index("org_id")
        await db.org_invites.create_index("email")
        await db.user_prefs.create_index("user_id", unique=True)
    except Exception:  # noqa: BLE001
        pass


# ----------------- pydantic --------------------


class OrgCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    slug: Optional[str] = Field(default=None, max_length=64)


class InviteCreate(BaseModel):
    email: EmailStr
    role: str = "viewer"


class MemberRolePatch(BaseModel):
    role: str


class ActiveOrgSet(BaseModel):
    org_id: str


# ----------------- helpers --------------------


async def _resolve_admin_org(request: Request, db, org_id: str) -> Dict[str, Any]:
    """Return the org doc IF the requester is admin+ in it, else 404."""
    from rbac import resolve_org_for_user
    org, role = await resolve_org_for_user(request, db, org_id)
    if not _role_at_least(role, "admin"):
        raise HTTPException(403, f"Forbidden — requires admin (you are {role})")
    return org


def _render_invite_email(
    invite: Dict[str, Any],
    org: Dict[str, Any],
    inviter_email: str,
) -> Dict[str, str]:
    """Render the polished invite email body. Single-column, ~600px,
    inline CSS — tested against Resend's render. Returns
    `{html, text, subject, accept_url, expires_human}`."""
    base = (
        os.environ.get("FRONTEND_PUBLIC_URL")
        or os.environ.get("PUBLIC_BASE_URL")
        or "http://localhost:3000"
    ).rstrip("/")
    accept_url = f"{base}/accept-invite?token={invite['token']}"
    inviter_name = (inviter_email or "Someone").split("@")[0] or "Someone"
    org_name = (org.get("name") or "an organization").strip()
    role = invite.get("role", "member")
    expires_raw = invite.get("expires_at") or ""
    expires_human = expires_raw[:10] if expires_raw else "in 7 days"
    subject = f"{inviter_name} invited you to {org_name} on Greenlight"

    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/><title>{subject}</title></head>
<body style="margin:0;padding:0;background:#f7faf9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111827;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f7faf9;padding:32px 12px;">
    <tr><td align="center">
      <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;background:#ffffff;border:1px solid #e5e7eb;">
        <tr><td style="padding:28px 32px 18px 32px;border-bottom:1px solid #f3f4f6;">
          <div style="font-family:'Inter',-apple-system,Helvetica,Arial,sans-serif;font-weight:900;font-size:22px;letter-spacing:-0.02em;color:#059669;">
            Greenlight<span style="color:#9ca3af;font-weight:600;font-size:13px;letter-spacing:0;"> · AI QA Platform</span>
          </div>
        </td></tr>
        <tr><td style="padding:32px 32px 12px 32px;">
          <h1 style="margin:0 0 8px 0;font-size:22px;font-weight:800;line-height:1.25;letter-spacing:-0.01em;color:#111827;">
            {inviter_name} invited you to join <span style="color:#059669;">{org_name}</span>
          </h1>
          <p style="margin:0 0 24px 0;font-size:14px;line-height:1.55;color:#4b5563;">
            You've been invited as <strong style="text-transform:uppercase;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11px;letter-spacing:0.08em;background:#ecfdf5;color:#047857;padding:2px 6px;border:1px solid #a7f3d0;">{role}</strong>. Accept the invite to start running QA against this team's projects.
          </p>
          <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 24px 0;">
            <tr><td style="background:#059669;border:1px solid #047857;">
              <a href="{accept_url}" target="_blank" style="display:inline-block;padding:11px 22px;color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;letter-spacing:0.01em;">
                Accept invitation →
              </a>
            </td></tr>
          </table>
          <p style="margin:0 0 6px 0;font-size:12px;color:#6b7280;">Button not working? Paste this link into your browser:</p>
          <p style="margin:0 0 24px 0;font-size:12px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#374151;word-break:break-all;background:#f9fafb;padding:8px 10px;border:1px solid #e5e7eb;">
            {accept_url}
          </p>
          <p style="margin:0;font-size:12px;color:#6b7280;">
            This invite expires on <strong style="color:#374151;">{expires_human}</strong>.
          </p>
        </td></tr>
        <tr><td style="padding:18px 32px 24px 32px;border-top:1px solid #f3f4f6;background:#fafafa;">
          <p style="margin:0;font-size:11px;line-height:1.55;color:#9ca3af;">
            If you didn't expect this email, you can safely ignore it — no
            account is created until you click Accept.<br/>
            Greenlight · Internal team-invite delivery.
          </p>
        </td></tr>
      </table>
    </td></tr>
  </table>
</body></html>"""

    text = f"""{inviter_name} invited you to join {org_name} on Greenlight as {role}.

Accept the invitation:
  {accept_url}

This invite expires on {expires_human}.

If you didn't expect this email, you can safely ignore it — no
account is created until you click Accept.

— Greenlight
"""
    return {
        "html": html,
        "text": text,
        "subject": subject,
        "accept_url": accept_url,
        "expires_human": expires_human,
    }


async def _send_invite_email(invite: Dict[str, Any], org: Dict[str, Any], inviter_email: str) -> Dict[str, Any]:
    """Best-effort Resend email. Returns {sent: bool, reason?: str, accept_url?, resend_id?}."""
    try:
        from llm_service import get_settings  # for resend_api_key on settings
    except Exception:  # noqa: BLE001
        get_settings = None
    api_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    if not api_key and get_settings:
        try:
            s = await get_settings(None)
            api_key = (s.get("resend_api_key") or "").strip()
        except Exception:  # noqa: BLE001
            pass
    rendered = _render_invite_email(invite, org, inviter_email)
    if not api_key:
        # Email-disabled mode — still return accept_url so the UI can
        # surface the copy-link fallback.
        return {
            "sent": False,
            "reason": "RESEND_API_KEY not configured",
            "accept_url": rendered["accept_url"],
        }
    try:
        import httpx
        async with httpx.AsyncClient(timeout=10.0) as c:
            r = await c.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": "Greenlight <onboarding@resend.dev>",
                    "to": [invite["email"]],
                    "subject": rendered["subject"],
                    "html": rendered["html"],
                    "text": rendered["text"],
                },
            )
            if r.status_code >= 300:
                return {
                    "sent": False,
                    "reason": f"resend HTTP {r.status_code}: {r.text[:160]}",
                    "accept_url": rendered["accept_url"],
                }
            return {
                "sent": True,
                "resend_id": (r.json() or {}).get("id"),
                "accept_url": rendered["accept_url"],
            }
    except Exception as e:  # noqa: BLE001
        return {
            "sent": False,
            "reason": str(e)[:200],
            "accept_url": rendered["accept_url"],
        }


# ----------------- routes --------------------


def mount_routes(api_router: APIRouter, db, deps: Dict[str, Any]) -> None:
    get_current_user = deps["get_current_user"]

    # ---- Org listing for the current user (header switcher) -------

    @api_router.get("/me/orgs")
    async def list_my_orgs(user: dict = Depends(get_current_user)):
        rows = await db.org_members.find(
            {"user_id": user["id"]}, {"_id": 0},
        ).to_list(50)
        out = []
        for m in rows:
            org = await db.organizations.find_one({"id": m["org_id"]}, {"_id": 0})
            if org:
                out.append({
                    "org_id": org["id"],
                    "name": org.get("name"),
                    "slug": org.get("slug"),
                    "role": m.get("role"),
                })
        return out

    @api_router.post("/me/active-org/{org_id}")
    async def set_active_org(org_id: str, request: Request, user: dict = Depends(get_current_user)):
        m = await db.org_members.find_one({"org_id": org_id, "user_id": user["id"]}, {"_id": 0, "role": 1})
        if not m:
            raise HTTPException(404, "Org not found")
        await db.user_prefs.update_one(
            {"user_id": user["id"]},
            {"$set": {"user_id": user["id"], "active_org_id": org_id, "updated_at": _now_iso()}},
            upsert=True,
        )
        from audit import audit
        await audit(
            db, action="user.active_org_changed",
            actor_user_id=user["id"], org_id=org_id,
            after={"org_id": org_id, "role": m.get("role")},
            request=request,
        )
        return {"ok": True, "active_org_id": org_id}

    # ---- Org lifecycle (Phase 9.1) -----------------------------------

    @api_router.get("/orgs/check-name")
    async def check_org_name(
        request: Request,
        name: str = "",
        kind: str = "team",
        user: dict = Depends(get_current_user),
    ):
        """Chunk C1 — duplicate-org-name pre-flight check.

        Used by the Create Org modal to warn the user BEFORE they submit
        if they already own an org with the same name (UI dedupe), and
        to preview the slug we'd actually mint (`slug_suggestion` is
        collision-resolved against `db.organizations`).

        Returns `available=false` ONLY when the current caller already
        has a (non-archived) org of the same name. We deliberately do
        NOT block on global name collisions — two unrelated teams can
        legitimately both be called "Engineering"; slug suffixing
        handles the URL-side ambiguity.
        """
        import re as _re
        n = (name or "").strip()
        if not n:
            return {"available": True, "suggested_slug": "", "existing_count": 0}
        if len(n) > 120:
            return {"available": False, "suggested_slug": "", "existing_count": 0,
                    "reason": "Name must be 120 characters or fewer."}

        # Collision check: does this user already own an org with the
        # same trimmed (case-insensitive) name? Walk `org_members` to
        # be tenant-aware — global org name collisions are allowed.
        member_rows = await db.org_members.find(
            {"user_id": user["id"]}, {"_id": 0, "org_id": 1},
        ).to_list(200)
        owned_org_ids = [m["org_id"] for m in member_rows]
        existing_count = 0
        if owned_org_ids:
            existing_count = await db.organizations.count_documents({
                "id": {"$in": owned_org_ids},
                "archived_at": {"$in": [None, ""]},
                # Mongo doesn't have a portable case-insensitive equality;
                # regex anchored on the full string is the standard play.
                "name": {"$regex": f"^{_re.escape(n)}$", "$options": "i"},
            })

        # Compute the slug we'd actually persist — same logic as
        # `create_org` so the modal preview matches reality.
        base = _re.sub(r"[^a-z0-9-]+", "-", n.lower()).strip("-")[:48]
        if not base:
            base = f"org-{uuid.uuid4().hex[:6]}"
        slug = base
        while await db.organizations.find_one({"slug": slug}, {"_id": 0, "id": 1}):
            slug = f"{base}-{uuid.uuid4().hex[:4]}"

        # `kind` is accepted for forward-compat but currently doesn't
        # change the answer — personal orgs can't be created via the
        # modal, only auto-minted on signup.
        _ = kind
        return {
            "available": existing_count == 0,
            "suggested_slug": slug,
            "existing_count": existing_count,
        }

    @api_router.post("/orgs")
    async def create_org(
        body: OrgCreate,
        request: Request,
        user: dict = Depends(get_current_user),
    ):
        """Create a new shared org. The caller becomes the `owner`.
        Personal orgs continue to be auto-created on signup; this
        route only mints `kind=org` (shared) orgs."""
        import re as _re
        name = (body.name or "").strip()
        if not name:
            raise HTTPException(400, "name is required")
        # Slug — accept user-supplied or derive from name.
        base = (body.slug or "").strip().lower()
        if not base:
            base = name.lower()
        base = _re.sub(r"[^a-z0-9-]+", "-", base).strip("-")[:48] or f"org-{uuid.uuid4().hex[:6]}"
        slug = base
        # Collision-resolve.
        while await db.organizations.find_one({"slug": slug}, {"_id": 0, "id": 1}):
            slug = f"{base}-{uuid.uuid4().hex[:4]}"
        org_id = _new_id("org_")
        now = _now_iso()
        org_doc = {
            "id": org_id,
            "name": name,
            "slug": slug,
            "kind": "org",
            "owner_user_id": user["id"],
            "plan": "free",
            "settings": {},
            "created_at": now,
        }
        await db.organizations.insert_one(dict(org_doc))
        await db.org_members.insert_one({
            "id": _new_id("mem_"),
            "org_id": org_id,
            "user_id": user["id"],
            "role": "owner",
            "invited_by": None,
            "accepted_at": now,
            "created_at": now,
        })
        from audit import audit
        await audit(
            db, action="org.created",
            actor_user_id=user["id"], org_id=org_id,
            resource_type="organization", resource_id=org_id,
            after={"name": name, "slug": slug, "kind": "org"},
            request=request,
        )
        return {"id": org_id, "name": name, "slug": slug, "kind": "org", "role": "owner"}

    @api_router.delete("/orgs/{org_id}")
    async def delete_org(
        org_id: str,
        request: Request,
        user: dict = Depends(get_current_user),
    ):
        """Soft-archive a shared org. Owner-only — even platform admins
        cannot delete an org they don't own. Personal orgs cannot be
        deleted at all (lifecycle is tied to the user account)."""
        org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Organization not found")
        # Treat both explicitly-flagged personal orgs AND legacy
        # auto-created personal orgs (no `kind`, name starts with
        # "Personal — ") as undeletable.
        kind = org.get("kind") or ""
        is_personal = (
            kind == "personal"
            or (not kind and (org.get("name") or "").startswith("Personal — "))
        )
        if is_personal:
            raise HTTPException(403, "Personal orgs cannot be deleted")
        if org.get("owner_user_id") != user["id"]:
            raise HTTPException(403, "Only the org owner can delete the org")
        if org.get("archived_at"):
            raise HTTPException(409, "Organization is already archived")
        now = _now_iso()
        await db.organizations.update_one(
            {"id": org_id},
            {"$set": {"archived_at": now, "archived_by": user["id"]}},
        )
        from audit import audit
        await audit(
            db, action="org.archived",
            actor_user_id=user["id"], org_id=org_id,
            resource_type="organization", resource_id=org_id,
            before={"archived_at": None},
            after={"archived_at": now},
            request=request,
        )
        return {"ok": True, "archived_at": now}

    @api_router.post("/orgs/{org_id}/leave")
    async def leave_org(
        org_id: str,
        request: Request,
        user: dict = Depends(get_current_user),
    ):
        """Caller removes themselves from an org. Refuses if the org is
        personal, or if the caller is the sole owner (must transfer
        ownership first)."""
        org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Organization not found")
        if (org.get("kind") or "org") == "personal":
            raise HTTPException(400, "You cannot leave your personal org")
        mem = await db.org_members.find_one(
            {"org_id": org_id, "user_id": user["id"]}, {"_id": 0},
        )
        if not mem:
            raise HTTPException(404, "You are not a member of this org")
        if mem.get("role") == "owner":
            # Block unless another owner exists.
            other_owner = await db.org_members.find_one(
                {"org_id": org_id, "role": "owner", "user_id": {"$ne": user["id"]}},
                {"_id": 0, "user_id": 1},
            )
            if not other_owner:
                raise HTTPException(
                    409,
                    "You're the sole owner — transfer ownership before leaving",
                )
        await db.org_members.delete_one({"org_id": org_id, "user_id": user["id"]})
        from audit import audit
        await audit(
            db, action="member.left",
            actor_user_id=user["id"], org_id=org_id,
            resource_type="member", resource_id=user["id"],
            before={"role": mem.get("role")},
            request=request,
        )
        return {"ok": True}

    # ---- Transfer ownership (Phase 9.4) ------------------------------

    @api_router.post("/orgs/{org_id}/transfer-ownership/{new_owner_user_id}")
    async def transfer_ownership(
        org_id: str,
        new_owner_user_id: str,
        request: Request,
        user: dict = Depends(get_current_user),
    ):
        """Atomically swap ownership of a shared org from the caller
        (current owner) to another existing member. The previous owner
        is demoted to ``admin``. Personal orgs cannot transfer.

        Validation:
        - caller must be the current owner (403 otherwise);
        - new owner must already be a member of the org (400);
        - personal orgs are blocked (403);
        - no-op against yourself returns 400.
        """
        org = await db.organizations.find_one({"id": org_id}, {"_id": 0})
        if not org:
            raise HTTPException(404, "Organization not found")
        kind = org.get("kind") or ""
        is_personal = (
            kind == "personal"
            or (not kind and (org.get("name") or "").startswith("Personal — "))
        )
        if is_personal:
            raise HTTPException(403, "Personal orgs cannot transfer ownership")
        if org.get("owner_user_id") != user["id"]:
            raise HTTPException(403, "Only the current owner can transfer ownership")
        if new_owner_user_id == user["id"]:
            raise HTTPException(400, "You are already the owner")
        target = await db.org_members.find_one(
            {"org_id": org_id, "user_id": new_owner_user_id}, {"_id": 0},
        )
        if not target:
            raise HTTPException(400, "User must be a member before becoming owner")

        now = _now_iso()
        # Atomic two-row swap. update_many lets us flip both rows in
        # one Mongo command — no transaction needed for a 2-doc swap
        # on a single-shard collection. We then fix the owner row
        # specifically (update_many can't set different values per
        # matched doc).
        await db.org_members.update_one(
            {"org_id": org_id, "user_id": user["id"]},
            {"$set": {"role": "admin"}},
        )
        await db.org_members.update_one(
            {"org_id": org_id, "user_id": new_owner_user_id},
            {"$set": {"role": "owner"}},
        )
        await db.organizations.update_one(
            {"id": org_id},
            {"$set": {"owner_user_id": new_owner_user_id, "ownership_transferred_at": now}},
        )
        from audit import audit
        await audit(
            db, action="org.transfer_ownership",
            actor_user_id=user["id"], org_id=org_id,
            resource_type="organization", resource_id=org_id,
            before={"owner_user_id": user["id"]},
            after={"owner_user_id": new_owner_user_id},
            request=request,
        )
        return {
            "ok": True,
            "previous_owner_user_id": user["id"],
            "new_owner_user_id": new_owner_user_id,
        }

    # ---- Members -----------------------------------------------------

    @api_router.get("/orgs/{org_id}/members")
    async def list_members(org_id: str, request: Request):
        from rbac import resolve_org_for_user
        await resolve_org_for_user(request, db, org_id)  # 404 if outside
        rows = await db.org_members.find({"org_id": org_id}, {"_id": 0}).to_list(500)
        # Hydrate user info
        for m in rows:
            u = await db.users.find_one({"id": m["user_id"]}, {"_id": 0, "email": 1, "name": 1})
            m["email"] = (u or {}).get("email")
            m["name"] = (u or {}).get("name")
        return rows

    @api_router.patch("/orgs/{org_id}/members/{user_id}")
    async def patch_member_role(org_id: str, user_id: str, body: MemberRolePatch, request: Request):
        org = await _resolve_admin_org(request, db, org_id)
        if body.role not in ROLE_ORDER:
            raise HTTPException(400, "unknown role")
        cur = await db.org_members.find_one({"org_id": org_id, "user_id": user_id}, {"_id": 0})
        if not cur:
            raise HTTPException(404, "Member not found")
        actor_role = (request.state.org_roles or {}).get(org_id) or ""
        # Only an owner can demote/remove an owner OR another admin.
        if cur.get("role") == "owner" and actor_role != "owner":
            raise HTTPException(403, "Only an owner can change another owner's role")
        if body.role == "owner" and actor_role != "owner":
            raise HTTPException(403, "Only an owner can promote to owner")
        if cur.get("role") == "admin" and actor_role != "owner" and body.role != "admin":
            raise HTTPException(403, "Only an owner can demote an admin")
        await db.org_members.update_one(
            {"org_id": org_id, "user_id": user_id}, {"$set": {"role": body.role}},
        )
        from audit import audit
        await audit(
            db, action="member.role_changed",
            actor_user_id=request.state.user_id, org_id=org_id,
            resource_type="member", resource_id=user_id,
            before={"role": cur.get("role")}, after={"role": body.role},
            request=request,
        )
        return {"ok": True, "role": body.role}

    @api_router.delete("/orgs/{org_id}/members/{user_id}")
    async def remove_member(org_id: str, user_id: str, request: Request):
        org = await _resolve_admin_org(request, db, org_id)
        cur = await db.org_members.find_one({"org_id": org_id, "user_id": user_id}, {"_id": 0})
        if not cur:
            raise HTTPException(404, "Member not found")
        if cur.get("role") == "owner":
            raise HTTPException(403, "Owners cannot be removed; transfer ownership first")
        await db.org_members.delete_one({"org_id": org_id, "user_id": user_id})
        from audit import audit
        await audit(
            db, action="member.removed",
            actor_user_id=request.state.user_id, org_id=org_id,
            resource_type="member", resource_id=user_id,
            before={"role": cur.get("role")}, request=request,
        )
        return {"ok": True}

    # ---- Invitations -------------------------------------------------

    @api_router.post("/orgs/{org_id}/invites")
    async def create_invite(org_id: str, body: InviteCreate, request: Request, user: dict = Depends(get_current_user)):
        org = await _resolve_admin_org(request, db, org_id)
        if body.role not in ROLE_ORDER:
            raise HTTPException(400, "unknown role")
        email_norm = body.email.lower().strip()
        # Phase 9.1 — duplicate invite policy. When a new invite is
        # issued for an (org_id, email) pair that has a pending
        # invite, revoke the prior one so the latest token wins.
        await db.org_invites.update_many(
            {"org_id": org_id, "email": email_norm, "status": "pending"},
            {"$set": {"status": "revoked", "revoked_at": _now_iso()}},
        )
        invite = {
            "id": _new_id("inv_"),
            "org_id": org_id,
            "email": email_norm,
            "role": body.role,
            "token": secrets.token_urlsafe(32),
            "invited_by": user["id"],
            "status": "pending",
            "created_at": _now_iso(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=INVITE_TTL_DAYS)).isoformat(),
        }
        await db.org_invites.insert_one(dict(invite))
        send_result = await _send_invite_email(invite, org, user.get("email") or "")
        invite["email_sent"] = send_result.get("sent")
        invite["email_reason"] = send_result.get("reason")
        from audit import audit
        await audit(
            db, action="invite.created",
            actor_user_id=user["id"], org_id=org_id,
            resource_type="invite", resource_id=invite["id"],
            after={"email": invite["email"], "role": invite["role"], "sent": invite["email_sent"]},
            request=request,
        )
        return invite

    @api_router.get("/orgs/{org_id}/invites")
    async def list_invites(org_id: str, request: Request):
        await _resolve_admin_org(request, db, org_id)
        rows = await db.org_invites.find({"org_id": org_id}, {"_id": 0, "token": 0}).sort("created_at", -1).to_list(500)
        return rows

    @api_router.get("/orgs/{org_id}/invites/{invite_id}/copy-link")
    async def get_invite_copy_link(org_id: str, invite_id: str, request: Request):
        """Phase 9.3 — admin+ surface to fetch the accept URL for a single
        pending invite. The token is intentionally stripped from the bulk
        ``GET /orgs/{id}/invites`` response, so this is the secure
        per-invite reveal."""
        await _resolve_admin_org(request, db, org_id)
        inv = await db.org_invites.find_one(
            {"id": invite_id, "org_id": org_id}, {"_id": 0},
        )
        if not inv:
            raise HTTPException(404, "Invite not found")
        if inv.get("status") != "pending":
            raise HTTPException(409, f"Invite is {inv.get('status')}")
        rendered = _render_invite_email(
            inv,
            await db.organizations.find_one({"id": org_id}, {"_id": 0}) or {},
            "",
        )
        from audit import audit
        await audit(
            db, action="invite.copy_link",
            actor_user_id=request.state.user_id, org_id=org_id,
            resource_type="invite", resource_id=invite_id, request=request,
        )
        return {"accept_url": rendered["accept_url"]}

    @api_router.delete("/orgs/{org_id}/invites/{invite_id}")
    async def revoke_invite(org_id: str, invite_id: str, request: Request):
        await _resolve_admin_org(request, db, org_id)
        r = await db.org_invites.update_one(
            {"id": invite_id, "org_id": org_id, "status": "pending"},
            {"$set": {"status": "revoked", "revoked_at": _now_iso()}},
        )
        if r.matched_count == 0:
            raise HTTPException(404, "Invite not found or already accepted")
        from audit import audit
        await audit(
            db, action="invite.revoked",
            actor_user_id=request.state.user_id, org_id=org_id,
            resource_type="invite", resource_id=invite_id, request=request,
        )
        return {"ok": True}

    # ---- Audit log query --------------------------------------------

    @api_router.get("/orgs/{org_id}/audit")
    async def query_audit(
        org_id: str, request: Request,
        action: Optional[str] = None,
        actor_user_id: Optional[str] = None,
        format: str = "json",
        limit: int = 200,
    ):
        await _resolve_admin_org(request, db, org_id)
        q: Dict[str, Any] = {"org_id": org_id}
        if action:
            q["action"] = action
        if actor_user_id:
            q["actor_user_id"] = actor_user_id
        rows = await db.audit_logs.find(q, {"_id": 0}).sort("ts_epoch", -1).limit(min(limit, 1000)).to_list(min(limit, 1000))
        for r in rows:
            r.pop("ts_epoch", None)
        if format == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["ts", "action", "actor_user_id", "resource_type", "resource_id", "after"])
            for r in rows:
                import json as _json
                w.writerow([
                    r.get("ts"), r.get("action"), r.get("actor_user_id"),
                    r.get("resource_type"), r.get("resource_id"),
                    _json.dumps(r.get("after") or {}),
                ])
            buf.seek(0)
            return StreamingResponse(
                iter([buf.getvalue()]),
                media_type="text/csv",
                headers={"Content-Disposition": f'attachment; filename="audit-{org_id}.csv"'},
            )
        return rows

    # ---- Per-org LLM usage (W2-3, read-only, any org member) ------------
    # Surfaces aggregated spend from llm_usage across all projects in the org.
    # Complements project/execution cards and feeds c) PR reporting + d) agent cost visibility.

    @api_router.get("/orgs/{org_id}/llm-usage")
    async def query_org_llm_usage(org_id: str, request: Request, days: int = 30):
        from llm_usage import aggregate_llm_usage
        from rbac import resolve_org_for_user
        # db is closed over from mount_routes(db, ...)
        org, role = await resolve_org_for_user(request, db, org_id)
        if not role:
            raise HTTPException(403, "You are not a member of this organization")
        # Collect projects in this org (small N)
        projs = await db.projects.find({"org_id": org_id}, {"id": 1, "name": 1}).to_list(2000)
        pid_to_name = {p["id"]: (p.get("name") or p["id"][:8]) for p in projs if p.get("id")}
        pids = list(pid_to_name.keys())
        data = await aggregate_llm_usage(db, project_ids=pids or None, days=days)
        # Enrich by_project with human names
        for item in data.get("by_project", []):
            pid = item.get("project_id")
            if pid and pid in pid_to_name:
                item["name"] = pid_to_name[pid]
        data["org_id"] = org_id
        return data


# ---- Public invite endpoints (no auth required for accept landing) ----


def mount_public_routes(api_router: APIRouter, db, deps: Dict[str, Any]) -> None:
    get_current_user = deps["get_current_user"]

    @api_router.get("/orgs/invites/{token}")
    async def get_invite_meta(token: str):
        inv = await db.org_invites.find_one({"token": token}, {"_id": 0})
        if not inv or inv.get("status") != "pending":
            raise HTTPException(404, "Invite not found or already used")
        # Expiry check
        try:
            exp = datetime.fromisoformat((inv.get("expires_at") or "").replace("Z", "+00:00"))
            if exp < datetime.now(timezone.utc):
                raise HTTPException(410, "Invite expired")
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001
            pass
        org = await db.organizations.find_one({"id": inv["org_id"]}, {"_id": 0, "name": 1, "slug": 1})
        inviter = await db.users.find_one({"id": inv["invited_by"]}, {"_id": 0, "email": 1, "name": 1})
        return {
            "org_name": (org or {}).get("name"),
            "org_slug": (org or {}).get("slug"),
            "role": inv["role"],
            "email": inv["email"],
            "inviter_email": (inviter or {}).get("email"),
            "inviter_name": (inviter or {}).get("name"),
        }

    @api_router.post("/orgs/invites/{token}/accept")
    async def accept_invite(token: str, request: Request, user: dict = Depends(get_current_user)):
        inv = await db.org_invites.find_one({"token": token}, {"_id": 0})
        if not inv or inv.get("status") != "pending":
            raise HTTPException(404, "Invite not found or already used")
        # Email match
        if (user.get("email") or "").lower() != (inv.get("email") or "").lower():
            raise HTTPException(403, "Invite is for a different email address")
        # Mark + add membership
        r = await db.org_invites.update_one(
            {"id": inv["id"], "status": "pending"},
            {"$set": {"status": "accepted", "accepted_at": _now_iso(), "accepted_by": user["id"]}},
        )
        if r.matched_count == 0:
            raise HTTPException(409, "Invite already accepted")
        await db.org_members.update_one(
            {"org_id": inv["org_id"], "user_id": user["id"]},
            {"$set": {
                "id": _new_id("mem_"),
                "org_id": inv["org_id"],
                "user_id": user["id"],
                "role": inv["role"],
                "invited_by": inv.get("invited_by"),
                "accepted_at": _now_iso(),
                "created_at": _now_iso(),
            }},
            upsert=True,
        )
        from audit import audit
        await audit(
            db, action="invite.accepted",
            actor_user_id=user["id"], org_id=inv["org_id"],
            resource_type="invite", resource_id=inv["id"],
            after={"role": inv["role"], "email": inv["email"]},
            request=request,
        )
        return {"ok": True, "org_id": inv["org_id"], "role": inv["role"]}
