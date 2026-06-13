"""Change-driven testing — commit/PR diff → understanding → targeted
plan update → execution on the right environment.

The pipeline (v1.1.0, user priority c+):

  change set (one commit / a PR / a commit range / "recent commits")
        │  fetched via github_service (patches capped) or taken from
        │  the webhook payload when no API token is configured
        ▼
  LLM change analysis (text diff; vision model NOT needed here)
        │  → {summary, impacted_areas[], test_focus[], risk, ui_change}
        ▼
  optional plan update — `orchestrate_plan_generation(mode=append)`
        │  with a focused instruction built from the analysis, so the
        │  AI authors cases for WHAT CHANGED instead of re-crawling
        │  the whole app blindly. Human-editable like any plan.
        ▼
  execution enqueued on the matched environment (branch rule env →
  explicit env_id → project's active env → project URL)
        ▼
  existing reporting fans out (PR comment, check run, Slack/Teams
  summaries, agent summary) — nothing new needed there.

Every run writes a `change_analyses` doc so the UI/Teams agent can
answer "what did you test for commit X and why".
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("greenlight.change_analysis")

CHANGE_ANALYSIS_SYSTEM = """You are Greenlight's QA change analyst. You receive a code diff
(commit messages + changed files + patch excerpts) for a web application that has an
existing end-to-end test plan. Decide what the change affects and what should be tested.

Return ONLY valid JSON:
{
  "summary": "2-3 sentence plain-language description of what changed",
  "impacted_areas": ["user-facing areas/flows likely affected, e.g. 'checkout payment form'"],
  "test_focus": ["3-8 concrete test objectives targeting the change, imperative phrasing"],
  "ui_change": true|false,
  "risk": "high"|"medium"|"low",
  "skip_testing": true|false   // true ONLY for pure docs/CI/comment changes with zero runtime impact
}

Ground every area/objective in the diff — do not invent features. Backend-only changes still
need UI verification of the flows that call the changed code paths."""

MAX_FILES_FOR_LLM = 40
MAX_PATCH_CHARS_TOTAL = 24000


def resolve_github_token(project: dict) -> str:
    """Token lives in two historical spots; try both."""
    gh_cfg = (project.get("integrations") or {}).get("github") or {}
    enc = gh_cfg.get("token")
    if enc:
        try:
            from crypto_service import decrypt_secret
            tok = decrypt_secret(enc)
            if tok:
                return tok
        except Exception:
            pass
    return project.get("github_token") or ""


def summarize_change_set(change_set: Dict[str, Any]) -> str:
    """Render a change set into a budgeted prompt block."""
    lines: List[str] = []
    src = change_set.get("source") or "manual"
    lines.append(f"Source: {src}")
    if change_set.get("repo"):
        lines.append(f"Repository: {change_set['repo']}")
    if change_set.get("branch"):
        lines.append(f"Branch: {change_set['branch']}")
    if change_set.get("pr_number"):
        lines.append(f"Pull request: #{change_set['pr_number']} {change_set.get('title', '')}")
    msg = (change_set.get("message") or "").strip()
    if msg:
        lines.append(f"Commit message(s):\n{msg[:2000]}")

    files = change_set.get("files") or []
    lines.append(f"\nChanged files ({len(files)}):")
    budget = MAX_PATCH_CHARS_TOTAL
    for f in files[:MAX_FILES_FOR_LLM]:
        lines.append(f"--- {f.get('status', 'modified')}: {f.get('filename')} "
                     f"(+{f.get('additions', 0)}/-{f.get('deletions', 0)})")
        patch = f.get("patch") or ""
        if patch and budget > 0:
            chunk = patch[: min(len(patch), budget, 3000)]
            budget -= len(chunk)
            lines.append(chunk)
    if len(files) > MAX_FILES_FOR_LLM:
        lines.append(f"...and {len(files) - MAX_FILES_FOR_LLM} more files (omitted)")
    return "\n".join(lines)


async def analyze_change_set(db, project: dict, change_set: Dict[str, Any]) -> Dict[str, Any]:
    """LLM pass over the diff. Falls back to a permissive default when
    the AI is unavailable so a webhook-triggered run still happens."""
    from llm_service import llm_complete, extract_json, AIUnavailable

    prompt = summarize_change_set(change_set)
    try:
        raw = await llm_complete(
            db, CHANGE_ANALYSIS_SYSTEM, prompt[:30000], json_mode=True,
            usage_tags={
                "feature": "change_analysis",
                "project_id": project.get("id"),
            },
        )
        parsed = extract_json(raw) or {}
    except AIUnavailable:
        return {
            "summary": "AI unavailable — running the existing plan unmodified.",
            "impacted_areas": [],
            "test_focus": [],
            "ui_change": True,
            "risk": "medium",
            "skip_testing": False,
            "ai_unavailable": True,
        }
    except Exception:
        logger.exception("change analysis LLM call failed")
        return {
            "summary": "Analysis failed — running the existing plan unmodified.",
            "impacted_areas": [], "test_focus": [],
            "ui_change": True, "risk": "medium", "skip_testing": False,
        }
    return {
        "summary": str(parsed.get("summary") or "")[:1000],
        "impacted_areas": [str(a)[:200] for a in (parsed.get("impacted_areas") or [])[:10]],
        "test_focus": [str(t)[:300] for t in (parsed.get("test_focus") or [])[:10]],
        "ui_change": bool(parsed.get("ui_change", True)),
        "risk": parsed.get("risk") if parsed.get("risk") in ("high", "medium", "low") else "medium",
        "skip_testing": bool(parsed.get("skip_testing", False)),
    }


def _resolve_env_for_run(project: dict, envs: List[dict], branch: str,
                         explicit_env_id: Optional[str]) -> Optional[dict]:
    """Branch rule env → explicit env_id → project's active env → None
    (None = run against project.url, the Default environment)."""
    rules = project.get("branch_rules") or []
    if branch and rules:
        import fnmatch
        for r in rules:
            pat = r.get("pattern") or ""
            if pat and (fnmatch.fnmatch(branch, pat)
                        or fnmatch.fnmatch(branch, pat.replace("**", "*"))):
                for key in ("env_id",):
                    if r.get(key):
                        for e in envs:
                            if e.get("id") == r[key]:
                                return e
                if r.get("env_name"):
                    for e in envs:
                        if (e.get("name") or "").lower() == str(r["env_name"]).lower():
                            return e
    if explicit_env_id:
        for e in envs:
            if e.get("id") == explicit_env_id:
                return e
    active = project.get("active_env_id")
    if active:
        for e in envs:
            if e.get("id") == active:
                return e
    return None


async def _append_targeted_cases(db, project: dict, analysis: Dict[str, Any]) -> bool:
    """Run the plan orchestrator in append mode with a change-focused
    instruction. Returns True if the plan was updated."""
    from utils.helpers import now_iso, new_id, _resolve_plan, _ensure_default_plan
    from progress_tracker import progress
    from plan_orchestrator import orchestrate_plan_generation

    focus = analysis.get("test_focus") or []
    areas = analysis.get("impacted_areas") or []
    if not focus and not areas:
        return False
    instruction = (
        "A code change just landed. Author ONLY test cases that verify this change — "
        "do not re-cover areas the existing plan already tests.\n"
        f"Change summary: {analysis.get('summary', '')}\n"
        f"Impacted areas: {'; '.join(areas)}\n"
        f"Test objectives: {'; '.join(focus)}"
    )
    try:
        target = await _resolve_plan(project["id"]) or await _ensure_default_plan(project["id"])
        async with progress(db, project["id"], kind="generate") as track:
            plan_json = await orchestrate_plan_generation(
                db, project,
                existing_plan=target,
                instruction=instruction,
                progress_tracker=track,
            )
        if not isinstance(plan_json, dict) or plan_json.get("_awaiting_review"):
            return False
        new_modules = plan_json.get("modules") or []
        if not new_modules:
            return False
        for m in new_modules:
            m.setdefault("id", new_id("mod_"))
            for g in m.get("groups", []):
                g.setdefault("id", new_id("grp_"))
                for c in g.get("cases", []):
                    c.setdefault("id", new_id("case_"))
        # Append semantics — merge into existing modules by name.
        existing_modules = target.get("modules", []) or []
        existing_by_name = {m.get("name", "").lower(): m for m in existing_modules}
        for nm in new_modules:
            key = nm.get("name", "").lower()
            if key in existing_by_name:
                existing_by_name[key].setdefault("groups", []).extend(nm.get("groups", []) or [])
            else:
                existing_modules.append(nm)
        await db.test_plans.update_one(
            {"id": target["id"]},
            {"$set": {
                "modules": existing_modules,
                "ai_generated": True,
                "updated_at": now_iso(),
            }},
        )
        return True
    except Exception:
        logger.exception("targeted plan append failed for %s", project.get("id"))
        return False


async def run_change_driven_testing(
    db,
    project: dict,
    change_set: Dict[str, Any],
    *,
    requested_by: Optional[str] = None,
    env_id: Optional[str] = None,
    update_plan: Optional[bool] = None,
    agent_thread: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Full pipeline. Returns the persisted change_analyses doc.

    Safe to run as a background task — every phase degrades gracefully
    (no AI → run existing plan; no plan → analysis only, no run).
    """
    from utils.helpers import now_iso, new_id, _resolve_plan
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines

    doc_id = new_id("chg_")
    doc: Dict[str, Any] = {
        "id": doc_id,
        "project_id": project["id"],
        "source": change_set.get("source") or "manual",
        "repo": change_set.get("repo"),
        "branch": change_set.get("branch"),
        "pr_number": change_set.get("pr_number"),
        "shas": change_set.get("shas") or ([change_set["sha"]] if change_set.get("sha") else []),
        "requested_by": requested_by,
        "status": "analyzing",
        "created_at": now_iso(),
    }
    await db.change_analyses.insert_one(dict(doc))

    analysis = await analyze_change_set(db, project, change_set)
    doc["analysis"] = analysis

    if analysis.get("skip_testing"):
        doc["status"] = "skipped"
        doc["skip_reason"] = "No runtime impact (docs/CI-only change)."
        await db.change_analyses.update_one({"id": doc_id}, {"$set": doc})
        return doc

    # Optional targeted plan update.
    if update_plan is None:
        update_plan = bool(project.get("commit_testing_update_plan", True))
    plan_updated = False
    if update_plan and not analysis.get("ai_unavailable"):
        plan_updated = await _append_targeted_cases(db, project, analysis)
    doc["plan_updated"] = plan_updated

    # Resolve plan + environment, then enqueue.
    plan = await _resolve_plan(project["id"])
    if not plan or not plan.get("modules"):
        doc["status"] = "no_plan"
        await db.change_analyses.update_one({"id": doc_id}, {"$set": doc})
        return doc

    envs = await db.environments.find(
        {"project_id": project["id"]}, {"_id": 0},
    ).to_list(50)
    env = _resolve_env_for_run(project, envs, change_set.get("branch") or "", env_id)

    execution_id = new_id("exec_")
    ts = now_iso()
    github_meta = {}
    if change_set.get("source", "").startswith("github") or change_set.get("source", "").startswith("local"):
        github_meta = {
            "pr_number": change_set.get("pr_number"),
            "branch": change_set.get("branch"),
            "sha": change_set.get("sha") or (doc["shas"][0] if doc["shas"] else None),
            "repo": change_set.get("repo"),
        }
    await db.executions.insert_one({
        "id": execution_id,
        "project_id": project["id"],
        "plan_id": plan.get("id"),
        "plan_name": plan.get("name"),
        "status": "queued",
        "trigger": f"change_testing:{doc['source']}",
        "change_analysis_id": doc_id,
        "github": github_meta,
        "env_id": (env or {}).get("id"),
        "env_name": (env or {}).get("name") or "Default",
        "started_at": ts,
        "created_at": ts,
        "case_runs": [],
        "owner_id": requested_by,
        "total_cases": 0, "passed": 0, "failed": 0,
        # D2 — chat-requested runs post their result back into the
        # requesting Teams thread when the bot transport is configured.
        "agent_thread": agent_thread,
    })
    await enqueue_execution(
        db,
        execution_id=execution_id,
        project_id=project["id"],
        plan_id=plan.get("id"),
        parallelism=project.get("parallelism") or 1,
        requested_engines=normalize_engines(
            None, project_default=(project.get("browser_engine") or "chromium"),
        ),
        override_url=(env or {}).get("url") or None,
    )
    doc["status"] = "running"
    doc["execution_id"] = execution_id
    doc["env_name"] = (env or {}).get("name") or "Default"
    await db.change_analyses.update_one({"id": doc_id}, {"$set": doc})
    return doc


def schedule_change_driven_testing(db, project: dict, change_set: Dict[str, Any], **kwargs) -> None:
    """Fire-and-forget wrapper for webhook handlers (they must return
    within the provider's delivery timeout)."""

    async def _run():
        try:
            await run_change_driven_testing(db, project, change_set, **kwargs)
        except Exception:
            logger.exception(
                "change-driven testing failed for project %s", project.get("id"),
            )

    try:
        asyncio.get_running_loop().create_task(_run())
    except RuntimeError:
        pass


async def build_change_set_from_push(project: dict, payload: Dict[str, Any],
                                     single_commit: bool = True) -> Dict[str, Any]:
    """Turn a GitHub `push` webhook payload into a change set.
    Uses the commits embedded in the payload (file lists, no patches);
    enriches the head commit with real patches when a token is set."""
    repo = (payload.get("repository") or {}).get("full_name") or ""
    branch = (payload.get("ref") or "").replace("refs/heads/", "")
    commits = payload.get("commits") or []
    head = payload.get("head_commit") or (commits[-1] if commits else {})
    chosen = [head] if (single_commit and head) else commits

    files: List[Dict[str, Any]] = []
    msgs: List[str] = []
    shas: List[str] = []
    for c in chosen:
        if not c:
            continue
        shas.append(c.get("id") or c.get("sha") or "")
        msgs.append((c.get("message") or "").split("\n")[0][:200])
        for status, names in (("added", c.get("added")), ("modified", c.get("modified")),
                              ("removed", c.get("removed"))):
            for n in names or []:
                files.append({"filename": n, "status": status,
                              "additions": 0, "deletions": 0, "patch": ""})

    change_set = {
        "source": "github_push",
        "repo": repo,
        "branch": branch,
        "sha": shas[0] if shas else "",
        "shas": [s for s in shas if s],
        "message": "\n".join(msgs),
        "files": files,
    }
    # Enrich with the real patch when we can talk to the API.
    token = resolve_github_token(project)
    if token and repo and change_set["sha"]:
        from github_service import fetch_commit_changes
        rich = await fetch_commit_changes(token, repo, change_set["sha"])
        if rich and rich.get("files"):
            change_set["files"] = rich["files"]
    return change_set
