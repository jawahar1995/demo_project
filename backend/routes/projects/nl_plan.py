"""Phase 7.4 — Natural-language → Plan route.

Surfaces `backend/nl_case_generator.generate_plan_from_nl` to the
frontend so users can type "Sign up, log in, add a credit card, place
an order" and get a generated plan.

Single endpoint, two modes (commit boolean):

  • {"description": str, "commit": false}
        → calls LLM, mints ids on every module/group/case, returns the
          tree. NOT persisted. Client caches it.

  • {"plan": tree, "commit": true}
        → persists the client-supplied tree (no LLM call). Replaces the
          active plan's modules with the tree.

Why split: the LLM is non-deterministic. If commit re-fired generation
on the original prose, the committed plan would differ from what the
user previewed. Trust violation. By passing the previewed tree on
commit, the persisted plan is byte-identical to what the user saw.

Mode is REPLACE only — the UI only surfaces NL composer on plans with
zero modules (true empty-state onboarding). Append-mode is YAGNI for
7.4; it'll come with the future "add cases from description" feature.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from routes.dependencies import get_db
from utils.helpers import now_iso, new_id, _resolve_plan, _ensure_default_plan
from utils.mongo_serialize import serialize_mongo
from action_registry import (
    ACTION_REGISTRY,
    ALLOWED_ACTIONS,
    step_validation_error as _step_validation_error,
    validate_plan_modules as _validate_plan_modules,
)

import os

from fastapi.responses import JSONResponse
from rate_limit import check_rate_limit, parse_limit_from_env

router = APIRouter()


MIN_DESCRIPTION_LEN = 10

# Chunk C2 — NL→Plan rate limit. Default: 10 calls per 60s per user.
# Override via env var. Set to 0 to disable (tests, dev). Admin users
# bypass the limit (see `_is_admin_user` below).
NL_PLAN_RATE_LIMIT_PER_MIN = parse_limit_from_env(
    os.environ.get("NL_PLAN_RATE_LIMIT_PER_MIN"), default=10,
)
NL_PLAN_RATE_WINDOW_SECONDS = 60


def _is_admin_user(request: Request) -> bool:
    """Admin role bypasses the rate limit — operators, not end users.

    Reads `request.state.user_role` which is the canonical key set by
    the auth middleware in `server.py` (both the session-cookie path
    L562 and the bearer-token path L584 stamp it). The legacy
    `request.state.user` lookup we tried first never resolves because
    the middleware doesn't stash the full user doc — it only forwards
    discrete claims to keep request scope lean.
    """
    return getattr(request.state, "user_role", None) == "admin"


class NlGeneratePlanRequest(BaseModel):
    """Mode is decided by `commit`.

    `description` is required when `commit=false`; `plan` is required when
    `commit=true`. Both can be sent but the off-mode field is ignored —
    we don't quietly fall back from one mode to the other, every request
    knows which mode it's in.
    """

    description: Optional[str] = Field(default=None, max_length=8000)
    plan: Optional[Dict[str, Any]] = None
    commit: bool = False


def _mint_ids(modules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Walk the tree and mint stable ids where missing. Idempotent:
    any module/group/case that already carries an `id` is left alone so
    the commit step doesn't churn the ids the user just reviewed."""
    out = []
    for m in modules or []:
        m = dict(m)
        m.setdefault("id", new_id("mod_"))
        # The generator returns `module_name` but the canonical plan
        # shape uses `name`. Translate both directions for robustness.
        if "name" not in m and "module_name" in m:
            m["name"] = m.pop("module_name")
        elif "module_name" in m and "name" in m:
            m.pop("module_name", None)
        new_groups = []
        for g in m.get("groups", []) or []:
            g = dict(g)
            g.setdefault("id", new_id("grp_"))
            if "name" not in g and "group_name" in g:
                g["name"] = g.pop("group_name")
            elif "group_name" in g and "name" in g:
                g.pop("group_name", None)
            new_cases = []
            for c in g.get("cases", []) or []:
                c = dict(c)
                c.setdefault("id", new_id("case_"))
                if "name" not in c and "case_name" in c:
                    c["name"] = c.pop("case_name")
                elif "case_name" in c and "name" in c:
                    c.pop("case_name", None)
                new_cases.append(c)
            g["cases"] = new_cases
            new_groups.append(g)
        m["groups"] = new_groups
        out.append(m)
    return out


@router.post("/projects/{project_id}/nl-generate-plan")
async def nl_generate_plan(project_id: str, body: NlGeneratePlanRequest, request: Request):
    from rbac import resolve_project_for_user, _role_at_least
    db = get_db()
    project, role = await resolve_project_for_user(request, db, project_id)
    if not _role_at_least(role, "editor"):
        raise HTTPException(403, f"Forbidden — requires editor role (you are {role})")

    # Chunk C2 — rate limit (admins bypass). Counts both preview AND
    # commit calls in the same bucket — they share the LLM cost
    # surface (commit is a no-LLM call today, but preview can be
    # fired ad-infinitum and that's the actual cost-bomb vector).
    user_id = getattr(request.state, "user_id", None) or "anonymous"
    if NL_PLAN_RATE_LIMIT_PER_MIN > 0 and not _is_admin_user(request):
        decision = await check_rate_limit(
            db,
            user_id=user_id,
            bucket="nl_plan",
            limit=NL_PLAN_RATE_LIMIT_PER_MIN,
            window_seconds=NL_PLAN_RATE_WINDOW_SECONDS,
        )
        if not decision.allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": {
                        "error": "rate_limited",
                        "retry_after_seconds": decision.retry_after_seconds,
                        "limit": decision.limit,
                        "window_seconds": decision.window_seconds,
                    },
                },
                headers={"Retry-After": str(decision.retry_after_seconds)},
            )

    # ── COMMIT mode ──────────────────────────────────────────────────
    if body.commit:
        if not body.plan or not isinstance(body.plan.get("modules"), list):
            raise HTTPException(
                400,
                "commit=true requires `plan.modules` (the previewed tree).",
            )
        if not body.plan["modules"]:
            raise HTTPException(400, "Refusing to commit a plan with zero modules.")

        # Phase 11 / Chunk B1 — reject malformed steps before persisting.
        err = _validate_plan_modules(body.plan["modules"])
        if err:
            raise HTTPException(
                422,
                detail={
                    "error": "invalid_step",
                    "module_index": err["module_index"],
                    "group_index": err["group_index"],
                    "case_index": err["case_index"],
                    "step_index": err["step_index"],
                    "action": err["action"],
                    "reason": err["detail"],
                },
            )

        target = await _resolve_plan(project_id) or await _ensure_default_plan(project_id)
        modules = _mint_ids(body.plan["modules"])
        plan_name = (body.plan.get("plan_name") or body.plan.get("name") or target.get("name") or "Default")
        plan_desc = body.plan.get("plan_description") or body.plan.get("description") or ""

        await db.test_plans.update_one(
            {"id": target["id"]},
            {
                "$set": {
                    "name": plan_name,
                    "description": plan_desc,
                    "modules": modules,
                    "ai_generated": True,
                    "nl_generated": True,
                    "updated_at": now_iso(),
                }
            },
        )
        saved = await db.test_plans.find_one({"id": target["id"]}, {"_id": 0})
        return serialize_mongo(saved)

    # ── PREVIEW mode ─────────────────────────────────────────────────
    desc = (body.description or "").strip()
    if len(desc) < MIN_DESCRIPTION_LEN:
        raise HTTPException(
            400,
            f"Need at least a sentence to generate a plan ({MIN_DESCRIPTION_LEN}+ chars).",
        )

    # Late imports so the module loads cleanly even if the LLM service
    # is misconfigured at startup.
    from llm_service import AIUnavailable
    from nl_case_generator import generate_plan_from_nl

    try:
        result = await generate_plan_from_nl(
            db, project, desc, usage_tags={"project_id": project_id, "kind": "nl_plan"}
        )
    except AIUnavailable:
        # Re-raise so the existing global AIUnavailable handler returns
        # 503 with the structured hint the frontend's toast pipeline
        # already understands.
        raise
    except ValueError as e:
        # `generate_plan_from_nl` raises ValueError for "zero modules"
        # — that's a 400 (prompt too vague), not a 500.
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"NL plan generation failed: {e}")

    modules = _mint_ids(result.get("modules") or [])
    if not modules:
        raise HTTPException(400, "AI returned a plan with no modules — try a clearer description.")

    # Phase 11 / Chunk B1 — validate before returning the preview.
    # If the LLM hallucinated an action name or dropped a required
    # param, surface a 422 with coordinates instead of silently
    # handing the client a broken plan to commit.
    err = _validate_plan_modules(modules)
    if err:
        raise HTTPException(
            422,
            detail={
                "error": "invalid_step",
                "module_index": err["module_index"],
                "group_index": err["group_index"],
                "case_index": err["case_index"],
                "step_index": err["step_index"],
                "action": err["action"],
                "reason": err["detail"],
            },
        )

    out = {
        "plan_name": result.get("plan_name") or f"NL plan — {project.get('name', '')}",
        "plan_description": result.get("plan_description") or "",
        "modules": modules,
    }
    return serialize_mongo(out)
