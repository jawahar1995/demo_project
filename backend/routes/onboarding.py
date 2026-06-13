"""Phase 8 — Onboarding wizard routes.

Single endpoint backing the wizard's auto-execute step:

  POST /api/onboarding/start-first-run
      body: { project_id: str }
      side-effect: enqueues an execution for the project AND
                   marks the user as onboarded + bumps the
                   free-run counter so the wizard can't be
                   weaponised against arbitrary URLs.

Rate-limit model: **1 free wizard-triggered run per user_id**.
After the first call, `user_prefs.onboarding_runs_used` is 1 and
subsequent calls return 409 with a clear "use the regular Projects
page" message. (Users can still trigger executions normally via
`POST /api/projects/{id}/execute` — the cap only applies to the
wizard endpoint.)

Email-verification assumption: there is no live email-verify gate
in the auth path today (`auth_routes.py:auth_register` returns a
session cookie immediately). Document here so a future gate slots
in cleanly — guard the wizard call on `user.verified == True` once
that lands.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from routes.dependencies import get_db
from utils.helpers import now_iso

router = APIRouter()

MAX_FREE_WIZARD_RUNS = 1

# Chunk C1 — Onboarding wizard step persistence.
# Allowed status transitions captured here as a constant so both the
# PATCH route and the tests stay in sync.
ONBOARDING_STATUSES = {"in_progress", "completed", "skipped"}


class StartFirstRunBody(BaseModel):
    project_id: str


class OnboardingStatePatch(BaseModel):
    """Body for PATCH /api/me/onboarding.

    `step` is the LATEST step the user has REACHED in the wizard
    (1-indexed). `status` records terminal state — `in_progress`
    while the user is still inside the wizard, `completed` once
    they finish the final step, `skipped` if they tapped Skip.
    """
    step: int = Field(..., ge=0, le=20)
    status: str = Field(...)


@router.post("/onboarding/start-first-run")
async def onboarding_start_first_run(body: StartFirstRunBody, request: Request):
    """Auto-execute the first run as part of the wizard.

    Guards:
      • user must be authenticated (request.state.user_id),
      • `user_prefs.onboarding_runs_used` < MAX_FREE_WIZARD_RUNS,
      • project must exist and be reachable by the user (delegates
        to `rbac.resolve_project_for_user`),
      • the project must have a non-empty plan (otherwise the
        execute route below will 400 — we re-raise its message).

    Side effects on success:
      • bumps `onboarding_runs_used`,
      • sets `onboarded_at` if not yet set,
      • enqueues an execution and returns the execution_id.
    """
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required")

    # Hard cap — 1 free wizard run per user_id.
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    used = int(prefs.get("onboarding_runs_used") or 0)
    if used >= MAX_FREE_WIZARD_RUNS:
        raise HTTPException(
            409,
            "You've used your free first run. Head to the Projects page to "
            "trigger more executions from there.",
        )

    # Delegate execution start to the canonical route — same auth, same
    # CSRF check, same audit log. We import inline to avoid a circular
    # import at module load.
    from rbac import resolve_project_for_user, _role_at_least
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines
    from utils.helpers import _resolve_plan, new_id

    project, role = await resolve_project_for_user(request, db, body.project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(
            403,
            f"Forbidden — requires editor role on this project (you are {role}).",
        )
    plan = await _resolve_plan(body.project_id, None)
    if not plan or not plan.get("modules"):
        raise HTTPException(
            400,
            "Project has no test plan yet — finish the wizard's plan step first.",
        )

    requested_engines = normalize_engines(
        None, project_default=(project.get("browser_engine") or "chromium"),
    )
    execution_id = new_id("exec_")
    ts = now_iso()
    await db.executions.insert_one(
        {
            "id": execution_id,
            "project_id": body.project_id,
            "plan_id": plan.get("id"),
            "status": "queued",
            "started_at": ts,
            "trigger": "wizard",
            "case_runs": [],
            "owner_id": user_id,
        }
    )
    await enqueue_execution(
        db,
        execution_id=execution_id,
        project_id=body.project_id,
        plan_id=plan.get("id"),
        parallelism=project.get("parallelism") or 1,
        requested_engines=requested_engines,
    )

    # Mark onboarded + bump the counter atomically.
    await db.user_prefs.update_one(
        {"user_id": user_id},
        {
            "$set": {"onboarded_at": ts},
            "$inc": {"onboarding_runs_used": 1},
        },
        upsert=True,
    )

    return {"execution_id": execution_id, "project_id": body.project_id}


@router.post("/onboarding/skip")
async def onboarding_skip(request: Request):
    """User clicked Skip on the wizard. Mark them onboarded so we
    don't pester them on next login. Does NOT bump
    `onboarding_runs_used` — they didn't burn a run."""
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required")
    await db.user_prefs.update_one(
        {"user_id": user_id},
        {"$set": {"onboarded_at": now_iso()}},
        upsert=True,
    )
    return {"ok": True}


@router.post("/onboarding/reset")
async def onboarding_reset(request: Request):
    """Settings → AI tab → "Replay onboarding". Clears
    `onboarded_at` so the next /login redirect lands on /onboarding.
    Does NOT reset `onboarding_runs_used` — the free-run is
    permanently spent once used."""
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required")
    await db.user_prefs.update_one(
        {"user_id": user_id},
        {"$unset": {"onboarded_at": ""}},
        upsert=True,
    )
    return {"ok": True}


# ─────────────────────────────────────────────────────────────────────
# Chunk C1 — wizard step persistence
# ─────────────────────────────────────────────────────────────────────

@router.get("/me/onboarding")
async def get_my_onboarding(request: Request):
    """Return the caller's wizard progress so the frontend can hydrate
    on mount and the "Resume onboarding" banner can decide whether to
    render. Shape:
      { step: int, status: str|None, updated_at: str|None,
        onboarded_at: str|None }
    Missing prefs / unauthenticated → empty defaults so the UI degrades
    quietly instead of erroring on a never-seen account.
    """
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        return {"step": 0, "status": None, "updated_at": None, "onboarded_at": None}
    prefs = await db.user_prefs.find_one({"user_id": user_id}, {"_id": 0}) or {}
    return {
        "step": int(prefs.get("onboarding_step") or 0),
        "status": prefs.get("onboarding_status"),
        "updated_at": prefs.get("onboarding_updated_at"),
        "onboarded_at": prefs.get("onboarded_at"),
    }


@router.patch("/me/onboarding")
async def patch_my_onboarding(body: OnboardingStatePatch, request: Request):
    """Persist wizard progress between sessions. Called on every step
    transition + on Skip + on final-step completion. The route is
    intentionally permissive on `step` direction (forward or back)
    because the wizard's `set_step` action can both advance AND
    rewind (demo-mode jumps from 1 → 3, "Tweak & retry" can go back).

    `status` is validated against `ONBOARDING_STATUSES` so a typo in
    the client doesn't write garbage to user_prefs.
    """
    db = get_db()
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(401, "Authentication required")
    if body.status not in ONBOARDING_STATUSES:
        raise HTTPException(
            400,
            f"status must be one of {sorted(ONBOARDING_STATUSES)}",
        )
    now = now_iso()
    update = {
        "onboarding_step": int(body.step),
        "onboarding_status": body.status,
        "onboarding_updated_at": now,
    }
    # Final state — also stamp onboarded_at so any legacy "have you
    # done onboarding" check still passes for completed/skipped users.
    if body.status in ("completed", "skipped"):
        update["onboarded_at"] = now
    await db.user_prefs.update_one(
        {"user_id": user_id},
        {"$set": update},
        upsert=True,
    )
    return {
        "ok": True,
        "step": update["onboarding_step"],
        "status": update["onboarding_status"],
        "updated_at": now,
    }
