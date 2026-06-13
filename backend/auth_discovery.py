"""Auth-aware test discovery: login → crawl post-login pages → cluster into
modules → label each cluster with a *user journey* → AI-name modules and
generate test cases per module → append to the existing active plan
(preserves hand-edits).

The journey-labelling step is new: it runs before the LLM call so the
generator can think in intent terms ("this is a checkout") rather than
URL-prefix terms ("this is /api/v2/cart"). Labels also flow onto the
resulting module so the UI can group cases by journey, and the runner
can populate `case.semantic_role` automatically.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from browser_bootstrap import launch_chromium
from journey_labeller import (
    JourneyLabel,
    label_cluster,
    journey_to_semantic_role,
)

logger = logging.getLogger(__name__)


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


AUTH_DISCOVER_SYSTEM = """You are a senior QA Automation Engineer building a test plan for an authenticated SaaS app.

You're given several pages discovered AFTER login that share a common URL prefix, plus the structure of every <form> on those pages. Decide:
  1. A semantic module name (Title Case, 2-4 words, e.g. "Employee Directory", "Leave Management") that captures the *function* — never use the raw URL prefix as the module name.
  2. A short module description.
  3. 2-3 test groups inside this module (e.g. List view, Detail view, Create/edit, Delete, Filter, Search).
  4. 1-3 cases per group covering the core happy-path AND at least one edge/error case per form (validation error, boundary, invalid format).

For every form you see, generate REALISTIC test data — never use placeholder strings like "test" or "abc". For example:
  - email/email-like → "qa.lead+demo@makerbay.xyz"
  - name/full_name → "Priya Sharma"
  - phone → "+91-9876543210"
  - amount/price → respect min/max if present
  - dates → today + 7 days for future fields, today - 30 for past
  - select fields → pick from `options[]`
  - constrained by minlength/maxlength/pattern → comply with the constraint
For edge cases, intentionally violate ONE constraint (invalid email, blank required, exceeding maxlength) and assert the error.

Each case MUST:
  - Start with a navigate step to one of the discovered URLs.
  - Prefer SEMANTIC steps over CSS where the page has clear accessible names:
      {"action": "semantic_action", "op": "click", "target": {"role": "button", "name": "Sign in"}}
      {"action": "semantic_action", "op": "fill", "target": {"role": "textbox", "name": "Email"}, "value": "..."}
      {"action": "semantic_assert", "target": {"role": "alert", "name_contains": "invalid"}, "expect": "visible"}
    Fall back to CSS only if the page has no accessible name (e.g. icon-only buttons with no aria-label).
  - When you do use CSS, prefer text=, role=, [name=], [aria-label=] — never deep #foo > .bar > span chains.
  - End with assert_text, assert_url, or semantic_assert verifying success/error.
  - Set `semantic_role` on the case (e.g. "auth.signin", "commerce.checkout", "feature.create").
  - Be 3-8 steps. NEVER include a login step (the runner logs in automatically before each case).

Output STRICT JSON only — no prose, no fences:
{
  "module": {
    "name": "Module Name",
    "description": "...",
    "groups": [{
      "name": "Group Name",
      "description": "...",
      "cases": [{
        "name": "Case Name (e.g. 'Create employee — happy path' or 'Reject empty email')",
        "description": "what is verified",
        "priority": "high|medium|low",
        "type": "functional|smoke|regression|e2e",
        "semantic_role": "auth.signin|auth.signup|commerce.checkout|feature.create|feature.edit|navigation.list|navigation.detail|navigation.search|feature",
        "tags": ["happy-path"|"edge-case"|"validation"],
        "steps": [
          {"action": "navigate", "url": "/path", "description": "..."},
          {"action": "semantic_action", "op": "click", "target": {"role": "button", "name": "Add employee"}, "description": "Open create modal"},
          {"action": "semantic_action", "op": "fill", "target": {"role": "textbox", "name": "Email"}, "value": "qa+demo@makerbay.xyz"},
          {"action": "semantic_action", "op": "fill", "target": {"role": "textbox", "name": "Full name"}, "value": "Priya Sharma"},
          {"action": "semantic_action", "op": "click", "target": {"role": "button", "name": "Save"}},
          {"action": "semantic_assert", "target": {"role": "status", "name_contains": "saved"}, "expect": "visible"}
        ]
      }]
    }]
  }
}
"""


async def _ai_describe_module(db, project: dict, cluster: dict, journey: Optional[JourneyLabel] = None) -> Optional[dict]:
    from llm_service import llm_complete, extract_json

    pages_blob_lines = []
    for p in cluster["pages"][:8]:
        pages_blob_lines.append(
            f"- {p.get('title') or '(no title)'} — {p['url']}\n  snippet: {(p.get('text_snippet') or '')[:300]}"
        )
        for form in (p.get("forms") or [])[:3]:
            inp_lines = []
            for inp in (form.get("inputs") or [])[:12]:
                bits = [
                    f"{inp.get('type','text')}",
                    f"name={inp.get('name','')}" if inp.get("name") else "",
                    f"label={inp.get('label','')[:40]}" if inp.get("label") else "",
                    "required" if inp.get("required") else "",
                    f"pattern={inp.get('pattern')}" if inp.get("pattern") else "",
                    f"max={inp.get('maxlength') or inp.get('max')}" if (inp.get("maxlength") or inp.get("max")) else "",
                    f"options={inp.get('options')}" if inp.get("options") else "",
                ]
                inp_lines.append("    · " + ", ".join(b for b in bits if b))
            pages_blob_lines.append(
                f"  FORM ({form.get('method','POST')}) submit='{form.get('submit_text','')}':"
            )
            pages_blob_lines.extend(inp_lines)
    pages_blob = "\n".join(pages_blob_lines)

    journey_hint = ""
    if journey and journey.journey != "feature":
        journey_hint = (
            f"\nDetected user journey: **{journey.journey}** "
            f"(confidence {journey.score}). Treat the cases as part of "
            f"that journey — name the module, groups, and cases so the "
            f"intent is obvious to a reader. Each generated case should "
            f"include `semantic_role: \"{journey_to_semantic_role(journey.journey)}\"` "
            f"and prefer semantic targets (`{{role, name}}`) over CSS "
            f"selectors when the page exposes a clear accessible name."
        )

    user_prompt = f"""Project: {project.get('name','')} ({project.get('url','')})
Tech stack: {project.get('tech_stack','')}
Test data hints: {project.get('test_data_hints') or '(none)'}

URL prefix: /{cluster['prefix']}/...
Pages discovered ({cluster['page_count']} total):
{pages_blob}{journey_hint}

Generate the JSON for ONE module covering these pages. For every form listed above, include happy-path AND validation/edge cases that exercise the constraints (required, pattern, maxlength). Use realistic data per the system prompt — no 'test'/'abc' placeholders."""

    try:
        raw = await llm_complete(
            db,
            system_prompt=AUTH_DISCOVER_SYSTEM,
            user_prompt=user_prompt,
            json_mode=True,
            session_id=f"authdisc_{project['id']}_{cluster['prefix']}",
        )
        return extract_json(raw)
    except Exception as e:
        logger.warning("AI module description failed for %s: %s", cluster["prefix"], e)
        return None


def _shape_module(raw: dict, cluster: dict, journey: Optional[JourneyLabel] = None) -> dict:
    """Validate AI output and stamp ids. Falls back to a stub module if AI fails.

    When `journey` is supplied (non-"feature"), the module gains a
    `journey` field and every case inherits a `semantic_role` derived
    from the journey unless the LLM already picked one. This is what
    lets the UI group cases by user intent and the runner populate
    semantic targets automatically.
    """
    mod = (raw or {}).get("module") if raw else None
    if not isinstance(mod, dict) or not mod.get("name"):
        # fallback module
        title = (cluster.get("sample_titles") or [cluster["prefix"].title()])[0]
        mod = {
            "name": title.title()[:60] or cluster["prefix"].title(),
            "description": f"Auto-discovered module for /{cluster['prefix']}/* ({cluster['page_count']} pages)",
            "groups": [{
                "name": "Smoke",
                "description": "Auto-generated smoke checks",
                "cases": [{
                    "name": f"Open {cluster['prefix']}",
                    "description": "Verify page loads after login",
                    "priority": "medium",
                    "type": "smoke",
                    "steps": [
                        {"action": "navigate", "url": cluster["pages"][0]["url"], "description": "Open page"},
                        {"action": "assert_url", "contains": cluster["prefix"], "description": "Confirm URL"},
                    ],
                }],
            }],
        }
    journey_name = journey.journey if journey else None
    semantic_role_default = journey_to_semantic_role(journey_name) if journey_name else "feature"

    out = {
        "id": _new_id("mod_"),
        "name": str(mod.get("name", ""))[:80],
        "description": str(mod.get("description", ""))[:300],
        "discovered_via": "auth_crawl",
        "url_prefix": cluster["prefix"],
        "journey": journey_name,
        "journey_score": journey.score if journey else 0.0,
        "journey_signals": (journey.signals if journey else [])[:6],
        "groups": [],
    }
    for g in mod.get("groups", []) or []:
        if not isinstance(g, dict):
            continue
        gid = _new_id("grp_")
        cases = []
        for c in g.get("cases", []) or []:
            if not isinstance(c, dict) or not c.get("steps"):
                continue
            # Trust the LLM's semantic_role if it gave us one; otherwise
            # fall back to the journey-derived default.
            sem_role = c.get("semantic_role")
            if not isinstance(sem_role, str) or not sem_role:
                sem_role = semantic_role_default
            cases.append({
                "id": _new_id("case_"),
                "name": str(c.get("name", "Case"))[:120],
                "description": str(c.get("description", ""))[:300],
                "priority": c.get("priority") if c.get("priority") in ("high", "medium", "low") else "medium",
                "type": c.get("type") if c.get("type") in ("functional", "smoke", "regression", "e2e") else "functional",
                "tags": [t for t in (c.get("tags") or []) if isinstance(t, str)][:6],
                "semantic_role": sem_role,
                "steps": c["steps"],
            })
        if cases:
            out["groups"].append({
                "id": gid,
                "name": str(g.get("name", "Group"))[:80],
                "description": str(g.get("description", ""))[:300],
                "cases": cases,
            })
    return out


async def auth_aware_discover(db, project: dict, plan: dict, progress_tracker=None) -> Dict[str, Any]:
    """End-to-end pipeline:
      1. spin up Playwright
      2. login as configured
      3. crawl post-login pages
      4. cluster by URL path prefix
      5. label each cluster with a user journey
      6. AI-name each cluster + generate cases
      7. APPEND new modules to `plan` (skip clusters whose prefix is already a module url_prefix)

    `progress_tracker` (optional) is a `progress_tracker.ProgressTracker`
    instance from the calling endpoint. We push phase + journey labels +
    counters into it as work happens so the UI can show a stepped
    progress card.

    Returns {ok, modules_added, pages_crawled, clusters, message}.
    """
    from playwright.async_api import async_playwright
    from auth_runner import perform_login_if_configured, crawl_post_login, cluster_pages_into_modules

    auth_type = (project.get("auth_type") or "none").lower()
    if auth_type == "none":
        return {"ok": False, "message": "Authentication is not configured for this project"}

    existing_prefixes = {
        (m.get("url_prefix") or "").lower()
        for m in (plan.get("modules") or [])
        if m.get("url_prefix")
    }

    pages_crawled: List[Dict[str, Any]] = []
    new_modules: List[Dict[str, Any]] = []
    clusters_meta: List[Dict[str, Any]] = []

    async with async_playwright() as p:
        browser = await launch_chromium(
            p, headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            if progress_tracker:
                await progress_tracker.advance(
                    "starting", message="Logging in"
                )
            login_res = await perform_login_if_configured(ctx, page, project)
            if not login_res.get("ok"):
                return {"ok": False, "message": f"Login failed: {login_res.get('message','')}"}

            start_url = login_res.get("final_url") or project.get("url")
            if progress_tracker:
                await progress_tracker.advance(
                    "crawling_pages",
                    message=f"Crawling post-login pages from {start_url}",
                )
            pages_crawled = await crawl_post_login(page, start_url, max_pages=25, max_depth=2)
            clusters = cluster_pages_into_modules(pages_crawled)

            if progress_tracker:
                await progress_tracker.advance(
                    "labelling_journeys",
                    message=f"Identifying user journeys across {len(clusters)} URL clusters",
                )

            for cluster in clusters:
                prefix = cluster["prefix"].lower()
                if prefix in existing_prefixes:
                    clusters_meta.append({
                        "prefix": prefix, "page_count": cluster["page_count"],
                        "skipped": "already_exists",
                    })
                    continue
                # NEW: label the cluster with a user-journey before
                # asking the LLM to write cases for it. The label flows
                # into the LLM prompt and onto the resulting module.
                journey = label_cluster(cluster)
                if progress_tracker:
                    # Surface the semantic identification in real time so
                    # the user can see "checkout" / "signin" pop up as
                    # they're classified, before any LLM call returns.
                    await progress_tracker.add_journey({
                        "prefix": prefix,
                        "journey": journey.journey,
                        "score": journey.score,
                    })
                    await progress_tracker.advance(
                        "calling_llm",
                        message=f"Generating cases for /{prefix}/* ({journey.journey})",
                    )
                ai = await _ai_describe_module(db, project, cluster, journey=journey)
                module = _shape_module(ai, cluster, journey=journey)
                if module["groups"]:  # skip empty modules
                    new_modules.append(module)
                    if progress_tracker:
                        await progress_tracker.increment("modules_added")
                        cases_in_mod = sum(len(g["cases"]) for g in module["groups"])
                        await progress_tracker.increment("cases_added", by=cases_in_mod)
                    clusters_meta.append({
                        "prefix": prefix,
                        "page_count": cluster["page_count"],
                        "module_name": module["name"],
                        "journey": journey.journey,
                        "journey_score": journey.score,
                        "groups_added": len(module["groups"]),
                        "cases_added": sum(len(g["cases"]) for g in module["groups"]),
                    })
                else:
                    clusters_meta.append({
                        "prefix": prefix, "page_count": cluster["page_count"],
                        "journey": journey.journey,
                        "skipped": "ai_returned_empty",
                    })
        finally:
            try:
                await browser.close()
            except Exception:
                pass

    if new_modules:
        plan_modules = list(plan.get("modules", []))
        plan_modules.extend(new_modules)
        await db.test_plans.update_one(
            {"id": plan["id"]},
            {"$set": {"modules": plan_modules, "updated_at": _now_iso()}},
        )

    return {
        "ok": True,
        "pages_crawled": len(pages_crawled),
        "modules_added": len(new_modules),
        "groups_added": sum(len(m["groups"]) for m in new_modules),
        "cases_added": sum(len(g["cases"]) for m in new_modules for g in m["groups"]),
        "clusters": clusters_meta,
        "plan_id": plan["id"],
    }
