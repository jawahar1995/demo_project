"""Stripe Checkout — Greenlight PRO (Wave 1)."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/billing", tags=["billing"])

PRO_DISPLAY_NAME = "Greenlight PRO"
PRO_ACTIVE_STATUSES = frozenset({"active", "trialing", "past_due", "canceling"})


def _max_seats() -> int:
    try:
        return max(1, min(500, int(os.environ.get("STRIPE_MAX_SEATS", "50"))))
    except ValueError:
        return 50


def _max_projects() -> int:
    try:
        return max(1, min(500, int(os.environ.get("STRIPE_MAX_PROJECTS", "50"))))
    except ValueError:
        return 50


def _normalize_seats_projects(seats: int, projects: int) -> tuple[int, int, int]:
    s = max(1, int(seats))
    p = max(1, int(projects))
    if s > _max_seats():
        raise HTTPException(400, detail=f"Seats cannot exceed {_max_seats()}.")
    if p > _max_projects():
        raise HTTPException(400, detail=f"Projects cannot exceed {_max_projects()}.")
    return s, p, s * p


def _billing_dims_from_meta(meta: Optional[dict], quantity: int = 1) -> tuple[int, int, int]:
    """Resolve seats/projects from Stripe metadata, else infer 1 × quantity."""
    meta = meta or {}
    try:
        s = int(meta.get("billing_seats") or meta.get("seats") or 0)
        p = int(meta.get("billing_projects") or meta.get("projects") or 0)
    except (TypeError, ValueError):
        s, p = 0, 0
    if s >= 1 and p >= 1:
        return _normalize_seats_projects(s, p)
    q = max(1, int(quantity or 1))
    return _normalize_seats_projects(1, q)


def _stripe_metadata(user_id: str, seats: int, projects: int, units: int) -> dict[str, str]:
    return {
        "user_id": user_id,
        "greenlight_product": "pro",
        "billing_seats": str(seats),
        "billing_projects": str(projects),
        "billing_units": str(units),
    }


def _stripe_enabled() -> bool:
    return bool(
        os.environ.get("STRIPE_SECRET_KEY", "").strip()
        and os.environ.get("STRIPE_PRICE_ID", "").strip()
    )


def _price_label() -> str:
    return (os.environ.get("STRIPE_PRICE_LABEL") or PRO_DISPLAY_NAME).strip()


def _unit_price_display() -> str:
    return (os.environ.get("STRIPE_UNIT_PRICE_LABEL") or "A$399 / seat / project / month").strip()


def _frontend_base(request: Request) -> str:
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin:
        parsed = urlparse(origin)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return origin
    fe = (os.environ.get("FRONTEND_PUBLIC_URL") or "").strip().rstrip("/")
    if fe:
        parsed = urlparse(fe)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return fe
    base = str(request.base_url).rstrip("/")
    return base[:-4] if base.endswith("/api") else base


def _absolute_checkout_url(raw: Optional[str], *, base: str, default_path: str) -> str:
    url = (raw or "").strip()
    if not url:
        url = f"{base.rstrip('/')}{default_path}"
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        url = f"{base.rstrip('/')}/{url.lstrip('/')}"
        parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid checkout redirect URL ({url!r}). Use an absolute http(s) URL.",
        )
    return url


def _is_pro_prefs(prefs: dict) -> bool:
    plan = (prefs.get("plan") or "free").strip().lower()
    status = (prefs.get("stripe_status") or "").strip().lower()
    return plan == "pro" and status in PRO_ACTIVE_STATUSES


async def _subscription_payload(db, user_id: str) -> dict:
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    is_pro = _is_pro_prefs(prefs)
    status = (prefs.get("stripe_status") or "").strip().lower() or None
    try:
        seats = max(1, int(prefs.get("billing_seats") or 1))
        projects = max(1, int(prefs.get("billing_projects") or 1))
    except (TypeError, ValueError):
        seats, projects = 1, 1
    units = int(prefs.get("billing_units") or seats * projects)
    return {
        "plan": "pro" if is_pro else "free",
        "plan_display": PRO_DISPLAY_NAME if is_pro else "Free (NC)",
        "stripe_status": status,
        "commercial_license": is_pro,
        "checkout_enabled": _stripe_enabled(),
        "price_label": _price_label(),
        "unit_price_label": _unit_price_display(),
        "billing_model": "seats_times_projects",
        "seats": seats,
        "projects": projects,
        "billing_units": units,
        "max_seats": _max_seats(),
        "max_projects": _max_projects(),
        "can_manage_billing": bool(prefs.get("stripe_customer_id")),
        "can_edit_quantity": is_pro and bool(prefs.get("stripe_subscription_id")),
        "cancel_at_period_end": status == "canceling",
    }


async def _activate_pro(
    db,
    user_id: str,
    *,
    stripe_status: str = "active",
    stripe_customer_id: Optional[str] = None,
    stripe_subscription_id: Optional[str] = None,
    billing_seats: Optional[int] = None,
    billing_projects: Optional[int] = None,
    billing_units: Optional[int] = None,
) -> None:
    patch: dict[str, Any] = {
        "plan": "pro",
        "stripe_status": stripe_status,
        "pro_activated_at": datetime.now(timezone.utc).isoformat(),
    }
    if stripe_customer_id:
        patch["stripe_customer_id"] = stripe_customer_id
    if stripe_subscription_id:
        patch["stripe_subscription_id"] = stripe_subscription_id
    if billing_seats is not None and billing_projects is not None:
        s, p, u = _normalize_seats_projects(billing_seats, billing_projects)
        patch["billing_seats"] = s
        patch["billing_projects"] = p
        patch["billing_units"] = billing_units if billing_units is not None else u
    elif billing_units is not None:
        s, p, u = _billing_dims_from_meta({}, billing_units)
        patch["billing_seats"] = s
        patch["billing_projects"] = p
        patch["billing_units"] = u
    await db.user_prefs.update_one({"user_id": user_id}, {"$set": patch}, upsert=True)


async def _deactivate_pro(db, user_id: str, *, stripe_status: str = "canceled") -> None:
    await db.user_prefs.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "plan": "free",
                "stripe_status": stripe_status,
            }
        },
        upsert=True,
    )


def _user_id_from_object(obj: dict) -> Optional[str]:
    ref = (obj.get("client_reference_id") or "").strip()
    if ref:
        return ref
    meta = obj.get("metadata") or {}
    if isinstance(meta, dict):
        uid = (meta.get("user_id") or "").strip()
        if uid:
            return uid
    return None


async def _user_id_for_stripe_object(db, obj: dict) -> Optional[str]:
    uid = _user_id_from_object(obj)
    if uid:
        return uid
    sub_id = obj.get("subscription") or (
        obj.get("id") if obj.get("object") == "subscription" else None
    )
    if sub_id:
        row = await db.user_prefs.find_one(
            {"stripe_subscription_id": sub_id},
            {"_id": 0, "user_id": 1},
        )
        if row:
            return row["user_id"]
    cust = obj.get("customer")
    if cust:
        row = await db.user_prefs.find_one(
            {"stripe_customer_id": cust},
            {"_id": 0, "user_id": 1},
        )
        if row:
            return row["user_id"]
    return None


def _quantity_from_subscription_obj(obj: dict) -> int:
    items = obj.get("items") or {}
    data = items.get("data") if isinstance(items, dict) else None
    if data and len(data) > 0:
        try:
            return max(1, int(data[0].get("quantity") or 1))
        except (TypeError, ValueError):
            pass
    return 1


async def _apply_subscription_object(db, obj: dict) -> None:
    user_id = await _user_id_for_stripe_object(db, obj)
    if not user_id:
        return
    status = (obj.get("status") or "").strip().lower()
    cancel_at_end = bool(obj.get("cancel_at_period_end"))
    customer_id = obj.get("customer")
    sub_id = obj.get("id") if obj.get("object") == "subscription" else obj.get("subscription")
    meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    qty = _quantity_from_subscription_obj(obj)
    seats, projects, units = _billing_dims_from_meta(meta, qty)

    if status in ("active", "trialing", "past_due"):
        stripe_status = "canceling" if cancel_at_end else status
        await _activate_pro(
            db,
            user_id,
            stripe_status=stripe_status,
            stripe_customer_id=customer_id if isinstance(customer_id, str) else None,
            stripe_subscription_id=sub_id if isinstance(sub_id, str) else None,
            billing_seats=seats,
            billing_projects=projects,
            billing_units=units,
        )
    elif status in ("canceled", "unpaid", "incomplete_expired"):
        await _deactivate_pro(db, user_id, stripe_status=status or "canceled")


@router.get("/config")
async def billing_config():
    return {
        "enabled": _stripe_enabled(),
        "publishable_key": os.environ.get("STRIPE_PUBLISHABLE_KEY", "").strip() or None,
        "price_label": _price_label(),
        "unit_price_label": _unit_price_display(),
        "billing_model": "seats_times_projects",
        "billing_model_summary": (
            "Commercial use is billed per active seat × active project per month."
        ),
        "max_seats": _max_seats(),
        "max_projects": _max_projects(),
    }


@router.get("/subscription")
async def billing_subscription(request: Request):
    user_id = (getattr(request.state, "user_id", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    from routes.dependencies import get_db

    return await _subscription_payload(get_db(), user_id)


class CheckoutBody(BaseModel):
    success_url: Optional[str] = Field(None, max_length=2048)
    cancel_url: Optional[str] = Field(None, max_length=2048)
    seats: int = Field(1, ge=1, le=500)
    projects: int = Field(1, ge=1, le=500)


class UpdateQuantityBody(BaseModel):
    seats: int = Field(..., ge=1, le=500)
    projects: int = Field(..., ge=1, le=500)


class ConfirmSessionBody(BaseModel):
    session_id: str = Field(..., min_length=8, max_length=256)


@router.post("/checkout-session")
async def create_checkout_session(body: CheckoutBody, request: Request):
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured on this deployment.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    email = (getattr(request.state, "user_email", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to subscribe.")
    if not email:
        from routes.dependencies import get_db

        db = get_db()
        row = await db.users.find_one({"id": user_id}, {"_id": 0, "email": 1})
        email = ((row or {}).get("email") or "").strip()
    if not email:
        raise HTTPException(status_code=401, detail="Sign in to subscribe.")

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    frontend = _frontend_base(request)
    success = _absolute_checkout_url(
        body.success_url
        or os.environ.get("STRIPE_SUCCESS_URL")
        or f"{frontend}/billing?success=1&session_id={{CHECKOUT_SESSION_ID}}",
        base=frontend,
        default_path="/billing?success=1&session_id={CHECKOUT_SESSION_ID}",
    )
    cancel = _absolute_checkout_url(
        body.cancel_url or os.environ.get("STRIPE_CANCEL_URL"),
        base=frontend,
        default_path="/billing?canceled=1",
    )

    seats, projects, units = _normalize_seats_projects(body.seats, body.projects)
    meta = _stripe_metadata(user_id, seats, projects, units)

    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            line_items=[
                {"price": os.environ["STRIPE_PRICE_ID"].strip(), "quantity": units},
            ],
            success_url=success,
            cancel_url=cancel,
            customer_email=email,
            client_reference_id=user_id,
            metadata=meta,
            subscription_data={"metadata": meta},
            allow_promotion_codes=True,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc

    return {"url": session.url, "session_id": session.id}


@router.post("/confirm-session")
async def confirm_checkout_session(body: ConfirmSessionBody, request: Request):
    """Activate PRO after Checkout — works without webhooks (local dev)."""
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    from routes.dependencies import get_db

    db = get_db()
    try:
        session = stripe.checkout.Session.retrieve(
            body.session_id.strip(),
            expand=["subscription"],
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid checkout session: {exc}") from exc

    status = getattr(session, "status", None) or (session.get("status") if isinstance(session, dict) else None)
    payment_status = getattr(session, "payment_status", None) or (
        session.get("payment_status") if isinstance(session, dict) else None
    )
    if status != "complete" and payment_status not in ("paid", "no_payment_required"):
        raise HTTPException(status_code=400, detail="Checkout has not completed yet.")

    ref = getattr(session, "client_reference_id", None) or session.get("client_reference_id")
    meta = getattr(session, "metadata", None) or session.get("metadata") or {}
    owner = (ref or (meta.get("user_id") if isinstance(meta, dict) else "") or "").strip()
    if owner != user_id:
        raise HTTPException(status_code=403, detail="Checkout session does not match your account.")

    customer_id = getattr(session, "customer", None) or session.get("customer")
    sub = getattr(session, "subscription", None) or session.get("subscription")
    sub_id = sub.id if hasattr(sub, "id") else (sub if isinstance(sub, str) else None)
    sub_status = "active"
    if sub is not None:
        sub_status = (getattr(sub, "status", None) or "active") if not isinstance(sub, dict) else (
            sub.get("status") or "active"
        )

    sess_meta = meta if isinstance(meta, dict) else {}
    sub_qty = 1
    if sub is not None and not isinstance(sub, dict):
        sub_meta = getattr(sub, "metadata", None) or {}
        if isinstance(sub_meta, dict):
            sess_meta = {**sess_meta, **sub_meta}
        if hasattr(sub, "items") and sub.items and sub.items.data:
            sub_qty = int(sub.items.data[0].quantity or 1)
    else:
        try:
            lines = stripe.checkout.Session.list_line_items(body.session_id.strip(), limit=5)
            for li in lines.data or []:
                sub_qty = max(sub_qty, int(li.quantity or 1))
        except Exception:
            pass
    seats, projects, units = _billing_dims_from_meta(sess_meta, sub_qty)

    await _activate_pro(
        db,
        user_id,
        stripe_status=sub_status if sub_status in PRO_ACTIVE_STATUSES else "active",
        stripe_customer_id=customer_id if isinstance(customer_id, str) else None,
        stripe_subscription_id=sub_id,
        billing_seats=seats,
        billing_projects=projects,
        billing_units=units,
    )
    return await _subscription_payload(db, user_id)


@router.post("/sync")
async def sync_billing_from_stripe(request: Request):
    """Reconcile plan from Stripe by account email (recovery when webhooks missed)."""
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    email = (getattr(request.state, "user_email", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    if not email:
        from routes.dependencies import get_db

        db = get_db()
        row = await db.users.find_one({"id": user_id}, {"_id": 0, "email": 1})
        email = ((row or {}).get("email") or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="No email on account.")

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    from routes.dependencies import get_db

    db = get_db()
    try:
        customers = stripe.Customer.list(email=email, limit=5)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc

    for cust in customers.data or []:
        try:
            subs = stripe.Subscription.list(customer=cust.id, status="all", limit=10)
        except Exception:
            continue
        for sub in subs.data or []:
            st = (sub.status or "").lower()
            if st in ("active", "trialing", "past_due"):
                canceling = bool(getattr(sub, "cancel_at_period_end", False))
                sub_meta = sub.metadata if hasattr(sub, "metadata") else {}
                qty = 1
                if sub.items and sub.items.data:
                    qty = int(sub.items.data[0].quantity or 1)
                seats, projects, units = _billing_dims_from_meta(
                    sub_meta if isinstance(sub_meta, dict) else dict(sub_meta or {}),
                    qty,
                )
                await _activate_pro(
                    db,
                    user_id,
                    stripe_status="canceling" if canceling else st,
                    stripe_customer_id=cust.id,
                    stripe_subscription_id=sub.id,
                    billing_seats=seats,
                    billing_projects=projects,
                    billing_units=units,
                )
                return await _subscription_payload(db, user_id)

    raise HTTPException(
        status_code=404,
        detail="No active Stripe subscription found for this email. Use the same email you paid with.",
    )


@router.post("/update-quantity")
async def update_subscription_quantity(body: UpdateQuantityBody, request: Request):
    """Change seats × projects on an active Stripe subscription (prorated)."""
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    seats, projects, units = _normalize_seats_projects(body.seats, body.projects)
    from routes.dependencies import get_db

    db = get_db()
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    sub_id = (prefs.get("stripe_subscription_id") or "").strip()
    if not sub_id or not _is_pro_prefs(prefs):
        raise HTTPException(status_code=400, detail="No active PRO subscription to update.")

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    meta = _stripe_metadata(user_id, seats, projects, units)
    try:
        sub = stripe.Subscription.retrieve(sub_id)
        items = sub.get("items", {}).get("data", []) if isinstance(sub, dict) else sub.items.data
        if not items:
            raise HTTPException(502, detail="Subscription has no line items.")
        item_id = items[0]["id"] if isinstance(items[0], dict) else items[0].id
        stripe.Subscription.modify(
            sub_id,
            items=[{"id": item_id, "quantity": units}],
            metadata=meta,
            proration_behavior="create_prorations",
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc

    await _activate_pro(
        db,
        user_id,
        stripe_status=(prefs.get("stripe_status") or "active"),
        billing_seats=seats,
        billing_projects=projects,
        billing_units=units,
    )
    return await _subscription_payload(db, user_id)


@router.post("/portal-session")
async def create_portal_session(request: Request):
    """Stripe Customer Portal — cancel, update payment method, invoices."""
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    from routes.dependencies import get_db

    db = get_db()
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    customer_id = (prefs.get("stripe_customer_id") or "").strip()
    if not customer_id:
        raise HTTPException(
            status_code=400,
            detail="No Stripe customer on file. Complete checkout or run confirm-session after paying.",
        )

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    frontend = _frontend_base(request)
    return_url = f"{frontend.rstrip('/')}/billing"
    try:
        portal = stripe.billing_portal.Session.create(
            customer=customer_id,
            return_url=return_url,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc

    return {"url": portal.url}


@router.get("/invoices")
async def list_invoices(request: Request, limit: int = 24):
    """The caller's Stripe invoices — number, amount, status, and both
    the hosted page and direct-PDF links so users can self-serve
    receipts without going through the portal."""
    if not _stripe_enabled():
        raise HTTPException(status_code=503, detail="Stripe is not configured.")

    user_id = (getattr(request.state, "user_id", None) or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    from routes.dependencies import get_db

    db = get_db()
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    customer_id = (prefs.get("stripe_customer_id") or "").strip()
    if not customer_id:
        return {"invoices": []}

    import stripe

    stripe.api_key = os.environ["STRIPE_SECRET_KEY"].strip()
    limit = max(1, min(int(limit or 24), 100))
    try:
        rows = stripe.Invoice.list(customer=customer_id, limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Stripe error: {exc}") from exc

    out = []
    for inv in rows.get("data", []):
        out.append({
            "id": inv.get("id"),
            "number": inv.get("number"),
            "created": inv.get("created"),
            "status": inv.get("status"),
            "currency": (inv.get("currency") or "").upper(),
            "amount_due": inv.get("amount_due"),
            "amount_paid": inv.get("amount_paid"),
            "hosted_invoice_url": inv.get("hosted_invoice_url"),
            "invoice_pdf": inv.get("invoice_pdf"),
        })
    return {"invoices": out}


@router.post("/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    wh_secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()

    import stripe

    stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()

    if wh_secret:
        try:
            event = stripe.Webhook.construct_event(payload, sig, wh_secret)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid payload") from exc
        except stripe.error.SignatureVerificationError as exc:
            raise HTTPException(status_code=400, detail="Invalid signature") from exc
    else:
        import json

        try:
            event = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON") from exc

    from routes.dependencies import get_db

    db = get_db()
    etype = event.get("type") if isinstance(event, dict) else getattr(event, "type", "")
    data = event.get("data", {}) if isinstance(event, dict) else event.data
    obj = data.get("object", {}) if isinstance(data, dict) else data.object
    if not isinstance(obj, dict):
        obj = obj.to_dict() if hasattr(obj, "to_dict") else dict(obj)

    if etype == "checkout.session.completed":
        user_id = await _user_id_for_stripe_object(db, obj)
        if user_id:
            sm = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
            seats, projects, units = _billing_dims_from_meta(sm, 1)
            await _activate_pro(
                db,
                user_id,
                stripe_customer_id=obj.get("customer"),
                stripe_subscription_id=obj.get("subscription"),
                billing_seats=seats,
                billing_projects=projects,
                billing_units=units,
            )
    elif etype in (
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    ):
        await _apply_subscription_object(db, obj)

    return {"received": True}