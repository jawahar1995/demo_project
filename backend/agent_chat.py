"""Phase D1 — Greenlight chat agent core (Microsoft Teams MVP).

Implements the inbound conversational surface specced in
`planning/analysis-3.0/teams-avatar-feature.md`:

  Teams outgoing-webhook  →  /api/agent/teams/messages
        │ HMAC verify (security token from Teams)
        ▼
  identity binding (chat user ↔ Greenlight user, via one-time code)
        ▼
  intent router (deterministic commands first, LLM fallback)
        ▼
  safe action wrappers — status / report / run / generate-plan / usage
        ▼
  reply text (markdown) + `agent_actions` audit row

Personality guardrails (01-product-personality.md, enforced here):
  * propose-not-auto — `run` and `generate plan` create a pending
    approval on the conversation; nothing executes until the user
    replies "approve" in the same thread.
  * sovereign data — all state lives in the user's Mongo
    (`agent_bindings`, `agent_conversations`, `agent_actions`).
  * explainable — every reply carries deep links into Greenlight and,
    where relevant, the LLM cost of producing it.
  * RBAC — every action re-validates the bound user's org role; the
    binding never escalates beyond what the user can do in the UI.

Transport notes: Teams *outgoing webhooks* can only REPLY to a
message that @mentioned the bot — they cannot post proactively. The
existing outbound notify_service webhooks remain the proactive path
(run-finished cards); this module is the inbound "ask me" path. The
activity shape is Bot-Framework-compatible so a future Azure Bot
registration can reuse `handle_teams_activity` unchanged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("greenlight.agent_chat")

APPROVAL_TTL_MINUTES = 10
BINDING_CODE_TTL_MINUTES = 15
# Non-ambiguous alphabet (no 0/O/1/I) — codes get typed by hand in Teams.
_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"

INTENTS = (
    "status", "report", "run", "generate_plan", "usage",
    "projects", "help", "smalltalk", "test_changes", "qa_monitor",
)

INTENT_SYSTEM = """You are the intent router for Greenlight, an AI QA platform.
Map the user's chat message to one intent and (optionally) a project name.

Intents:
  status        — asks how the latest test run went / what's running
  report        — asks for a test report, summary, release readiness
  run           — asks to run / execute / start tests
  test_changes  — asks to analyze/test recent commits, a PR, or code changes
  generate_plan — asks to discover the app, create/write/generate a test plan
  qa_monitor    — describes a NEW feature request, bug report, or code change that needs QA testing (e.g. "We need to add X", "Bug: Y crashes", "Feature: implement Z"). The message IS the requirement, not a command.
  usage         — asks about LLM cost / spend / token usage
  projects      — asks which projects exist / are available
  help          — asks what you can do
  smalltalk     — greeting or anything that is none of the above

Return ONLY valid JSON: {"intent": "<one of the intents>", "project": "<project name mentioned, or null>"}"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


# ---------------------------------------------------------------------------
# Transport: Teams outgoing-webhook HMAC
# ---------------------------------------------------------------------------

def teams_webhook_secrets() -> List[str]:
    """Security tokens from Teams (base64), comma-separated to support
    multiple teams/channels pointing at one deployment."""
    raw = os.environ.get("TEAMS_OUTGOING_WEBHOOK_SECRETS", "") or ""
    return [s.strip() for s in raw.split(",") if s.strip()]


def verify_teams_hmac(secrets_b64: List[str], body: bytes, auth_header: Optional[str]) -> bool:
    """Teams signs the raw body with HMAC-SHA256 keyed by the
    base64-DECODED security token and sends `Authorization: HMAC <b64digest>`."""
    if not auth_header or not secrets_b64:
        return False
    parts = auth_header.strip().split()
    if len(parts) != 2 or parts[0].upper() != "HMAC":
        return False
    provided = parts[1]
    for secret in secrets_b64:
        try:
            key = base64.b64decode(secret)
        except Exception:  # noqa: BLE001 — try the next configured secret
            logger.debug("undecodable HMAC secret in allowlist — skipped")
            continue
        digest = base64.b64encode(hmac.new(key, body, hashlib.sha256).digest()).decode()
        if hmac.compare_digest(digest, provided):
            return True
    return False


def clean_activity_text(text: Optional[str]) -> str:
    """Strip the <at>Bot</at> mention, residual HTML and entities Teams
    wraps around the typed message."""
    if not text:
        return ""
    text = re.sub(r"<at>.*?</at>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_chat_identity(activity: Dict[str, Any]) -> Dict[str, str]:
    frm = activity.get("from") or {}
    conv = activity.get("conversation") or {}
    tenant = ((activity.get("channelData") or {}).get("tenant") or {})
    return {
        "chat_user_id": str(frm.get("id") or ""),
        "chat_user_name": str(frm.get("name") or "")[:120],
        "thread_id": str(conv.get("id") or ""),
        "tenant_id": str(tenant.get("id") or ""),
    }


# ---------------------------------------------------------------------------
# Indexes
# ---------------------------------------------------------------------------

async def ensure_agent_indexes(db) -> None:
    """Idempotent — called once at server startup."""
    try:
        await db.agent_binding_codes.create_index("code", unique=True, background=True)
        await db.agent_binding_codes.create_index(
            "expires_dt", expireAfterSeconds=0, background=True, name="ttl_binding_codes",
        )
        await db.agent_bindings.create_index(
            [("provider", 1), ("chat_user_id", 1), ("tenant_id", 1)],
            unique=True, background=True, name="binding_identity",
        )
        await db.agent_bindings.create_index("user_id", background=True)
        await db.agent_conversations.create_index(
            [("provider", 1), ("thread_id", 1), ("chat_user_id", 1)],
            unique=True, background=True, name="conv_identity",
        )
        await db.agent_actions.create_index(
            [("user_id", 1), ("created_at", -1)], background=True,
        )
        await db.agent_actions.create_index("project_id", background=True)
        # Optional audit retention — AGENT_ACTIONS_TTL_DAYS > 0 reaps
        # rows after N days via a TTL index on the datetime mirror
        # field. Default is 0 = keep forever (the audit trail is a
        # compliance artifact; deletion is an explicit operator choice).
        try:
            ttl_days = int(os.environ.get("AGENT_ACTIONS_TTL_DAYS") or 0)
        except (TypeError, ValueError):
            ttl_days = 0
        if ttl_days > 0:
            await db.agent_actions.create_index(
                "created_dt",
                expireAfterSeconds=ttl_days * 86400,
                background=True,
                name="ttl_agent_actions",
            )
    except Exception:  # noqa: BLE001 — index races are non-fatal, but B7: never silent
        logger.warning("agent_actions TTL index creation failed — audit rows may never expire", exc_info=True)


# ---------------------------------------------------------------------------
# Binding lifecycle
# ---------------------------------------------------------------------------

def _new_binding_code() -> str:
    body = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
    return f"GL-{body}"


async def create_binding_code(db, user_id: str) -> Dict[str, Any]:
    """Mint a one-time code the user pastes in Teams (`link GL-XXXXXX`)."""
    code = _new_binding_code()
    expires = now_utc() + timedelta(minutes=BINDING_CODE_TTL_MINUTES)
    await db.agent_binding_codes.insert_one({
        "code": code,
        "user_id": user_id,
        "created_at": _iso(now_utc()),
        "expires_at": _iso(expires),
        "expires_dt": expires,  # TTL index target
        "used": False,
    })
    return {"code": code, "expires_at": _iso(expires)}


async def consume_binding_code(db, code: str, identity: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Atomically burn a code and create/refresh the binding. Returns the
    binding doc, or None if the code is unknown/expired/used."""
    doc = await db.agent_binding_codes.find_one_and_update(
        {"code": code.upper(), "used": False, "expires_at": {"$gte": _iso(now_utc())}},
        {"$set": {"used": True, "used_at": _iso(now_utc())}},
    )
    if not doc:
        return None
    from utils.helpers import new_id
    binding = {
        "id": new_id("agb_"),
        "provider": "teams",
        "chat_user_id": identity["chat_user_id"],
        "chat_user_name": identity["chat_user_name"],
        "tenant_id": identity["tenant_id"],
        "user_id": doc["user_id"],
        "default_project_id": None,
        "created_at": _iso(now_utc()),
        "last_used_at": _iso(now_utc()),
    }
    # Re-linking replaces the previous binding for this chat identity.
    await db.agent_bindings.replace_one(
        {
            "provider": "teams",
            "chat_user_id": identity["chat_user_id"],
            "tenant_id": identity["tenant_id"],
        },
        binding,
        upsert=True,
    )
    return binding


async def get_binding(db, identity: Dict[str, str]) -> Optional[Dict[str, Any]]:
    return await db.agent_bindings.find_one(
        {
            "provider": "teams",
            "chat_user_id": identity["chat_user_id"],
            "tenant_id": identity["tenant_id"],
        },
        {"_id": 0},
    )


# ---------------------------------------------------------------------------
# Access helpers (bound-user RBAC — no Request object available here)
# ---------------------------------------------------------------------------

async def list_projects_for_user(db, user: Dict[str, Any], cap: int = 100) -> List[Dict[str, Any]]:
    proj_fields = {"_id": 0, "id": 1, "name": 1, "url": 1, "org_id": 1,
                   "parallelism": 1, "browser_engine": 1}
    if user.get("is_superadmin") or user.get("role") == "admin":
        return await db.projects.find({}, proj_fields).sort("name", 1).to_list(cap)
    org_ids = [
        m["org_id"]
        async for m in db.org_members.find({"user_id": user["id"]}, {"_id": 0, "org_id": 1})
    ]
    if not org_ids:
        return []
    return await db.projects.find(
        {"org_id": {"$in": org_ids}}, proj_fields,
    ).sort("name", 1).to_list(cap)


async def role_for_project(db, user: Dict[str, Any], project: Dict[str, Any]) -> Optional[str]:
    if user.get("is_superadmin") or user.get("role") == "admin":
        return "admin"
    org_id = project.get("org_id")
    if not org_id:
        return None
    m = await db.org_members.find_one(
        {"org_id": org_id, "user_id": user["id"]}, {"_id": 0, "role": 1},
    )
    return (m or {}).get("role")


def resolve_project_by_hint(
    projects: List[Dict[str, Any]],
    hint: Optional[str],
    default_project_id: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Pick a project from a free-text hint. Returns (project, error_text)."""
    if hint:
        h = hint.strip().lower()
        exact = [p for p in projects if (p.get("name") or "").lower() == h]
        if len(exact) == 1:
            return exact[0], None
        partial = [p for p in projects if h in (p.get("name") or "").lower()]
        if len(partial) == 1:
            return partial[0], None
        if len(partial) > 1:
            names = ", ".join(f"**{p['name']}**" for p in partial[:5])
            return None, f"That matches several projects ({names}). Which one did you mean?"
        return None, (
            f"I couldn't find a project matching “{hint}”. "
            "Say **projects** to see what I can access."
        )
    if default_project_id:
        for p in projects:
            if p["id"] == default_project_id:
                return p, None
    if len(projects) == 1:
        return projects[0], None
    if not projects:
        return None, "You don't have access to any projects yet — create one in Greenlight first."
    return None, (
        "Which project? Say **projects** to list them, or set a default with "
        "**use <project name>**."
    )


def frontend_url() -> str:
    return (os.environ.get("FRONTEND_PUBLIC_URL", "http://localhost:3000") or "").rstrip("/")


def _exec_link(project_id: str, execution_id: str) -> str:
    return f"{frontend_url()}/projects/{project_id}/executions/{execution_id}"


def _project_link(project_id: str) -> str:
    return f"{frontend_url()}/projects/{project_id}"


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------

async def log_agent_action(
    db,
    *,
    user_id: str,
    conversation_id: Optional[str],
    intent: str,
    input_text: str,
    output_summary: str,
    approval_state: str = "n/a",
    project_id: Optional[str] = None,
    linked_execution_id: Optional[str] = None,
) -> None:
    from utils.helpers import new_id
    try:
        await db.agent_actions.insert_one({
            "id": new_id("aga_"),
            "user_id": user_id,
            "project_id": project_id,
            "conversation_id": conversation_id,
            "provider": "teams",
            "intent": intent,
            "input_text": (input_text or "")[:500],
            "output_summary": (output_summary or "")[:500],
            "approval_state": approval_state,
            "linked_execution_id": linked_execution_id,
            "created_at": _iso(now_utc()),
            # Datetime mirror for the optional TTL index (Mongo TTL
            # can't expire on ISO strings).
            "created_dt": now_utc(),
        })
    except Exception:  # noqa: BLE001 — audit must never break the reply
        logger.exception("agent action audit insert failed")


# ---------------------------------------------------------------------------
# Intent routing
# ---------------------------------------------------------------------------

HELP_TEXT = (
    "**Greenlight QA agent** — here's what I can do in this chat:\n\n"
    "- **status** [project] — how the latest run went / what's running now\n"
    "- **report** [project] — plain-language release readout of the last run\n"
    "- **run** [project] — propose a test run (you approve before anything executes)\n"
    "- **test pr 42** [project] / **test last 3 commits** [project] — analyze the diff, add targeted cases, run them\n"
    "- **generate plan** [project] — propose AI discovery + test-plan generation\n"
    "- **usage** [project] — LLM spend over the last 30 days\n"
    "- **projects** — list the projects I can see for you\n"
    "- **use** <project> — set your default project for this chat\n"
    "- **unlink** — disconnect this chat from your Greenlight account\n\n"
    "🤖 **Auto QA Monitor** — prefix a message with `bug:`, `feature:`, `feature request:`, "
    "`qa this:`, or `test this:` and I'll automatically extract QA requirements, generate a full "
    "test plan (positive, negative, edge & regression cases), and schedule execution — "
    "no approval needed for these self-describing requirement messages.\n\n"
    "_For run/plan proposals I propose, you approve — I never run or change anything without your explicit OK._"
)

NOT_LINKED_TEXT = (
    "This chat isn't linked to a Greenlight account yet.\n\n"
    "1. In Greenlight, open **Settings → Teams agent** and click **Generate link code**.\n"
    "2. Reply here with: **link GL-XXXXXX**\n\n"
    "The code expires in 15 minutes and only grants what your Greenlight role already allows."
)

_RE_LINK = re.compile(r"^link\s+(GL-[A-Z0-9]{4,12})$", re.IGNORECASE)
_RE_USE = re.compile(r"^use\s+(.{1,80})$", re.IGNORECASE)
# "<verb> [for|on|in] <project>" tail extraction for regex-routed intents.
_RE_TAIL = re.compile(r"^(?:status|report|summary|run|test|tests|usage|cost|spend)\s+(?:of\s+|for\s+|on\s+|in\s+)?(.{1,80})$", re.IGNORECASE)
_RE_TEST_PR = re.compile(r"\btest\s+(?:pr|pull\s*request)\s*#?(\d+)", re.IGNORECASE)
_RE_TEST_RECENT = re.compile(
    r"^test\s+(?:the\s+)?(?:recent|last|latest)\s*(\d+)?\s*(?:commits?|prs?|pull\s*requests?|changes?)\s*(?:on\s+|for\s+|in\s+)?(.{0,80})$",
    re.IGNORECASE,
)


# QA-monitor fast-path prefixes: messages that ARE requirement descriptions.
_RE_QA_MONITOR = re.compile(
    r"^(?:"
    r"bug[:\s]|feature[:\s]|feature request[:\s]|fr[:\s]|"
    r"qa this[:\s]*|test this[:\s]*|qa request[:\s]*|"
    r"we need to|we should add|implement|please add|please fix|"
    r"can we add|add feature|new feature|new bug"
    r")",
    re.IGNORECASE,
)


def route_intent_fast(text: str) -> Optional[Dict[str, Any]]:
    """Deterministic router — keeps the common paths LLM-free (fast,
    zero-cost, works even when OpenRouter is down)."""
    t = text.strip()
    low = t.lower()
    if not low or low in ("hi", "hello", "hey"):
        return {"intent": "help"}
    if low in ("help", "?", "what can you do", "what can you do?"):
        return {"intent": "help"}
    if low == "unlink":
        return {"intent": "unlink"}
    m = _RE_LINK.match(t)
    if m:
        return {"intent": "link", "code": m.group(1).upper()}
    if low in ("projects", "list projects", "my projects"):
        return {"intent": "projects"}
    if low in ("approve", "yes", "confirm", "go", "go ahead", "do it"):
        return {"intent": "approve"}
    if low in ("cancel", "no", "stop", "abort", "reject"):
        return {"intent": "cancel"}
    m = _RE_USE.match(t)
    if m and not low.startswith("use case"):
        return {"intent": "use", "project": m.group(1).strip()}

    # QA monitor fast-path: prefixed requirement/bug/feature messages.
    if _RE_QA_MONITOR.match(t) and len(t) > 20:
        return {"intent": "qa_monitor"}

    # Change testing: "test pr 42 on acme", "test recent commits",
    # "test last 5 commits on billing".
    m = _RE_TEST_PR.search(t)
    if m:
        rest = _RE_TEST_PR.sub("", t).strip()
        proj = re.sub(r"^(?:on|for|in)\s+", "", rest).strip() or None
        return {"intent": "test_changes", "pr_number": int(m.group(1)), "project": proj}
    m = _RE_TEST_RECENT.match(t)
    if m:
        n = int(m.group(1)) if m.group(1) else 3
        proj = (m.group(2) or "").strip() or None
        return {"intent": "test_changes", "recent": max(1, min(n, 10)), "project": proj}

    tail = None
    m = _RE_TAIL.match(t)
    if m:
        tail = m.group(1).strip()
    first = low.split()[0]
    if first in ("status",):
        return {"intent": "status", "project": tail}
    if first in ("report", "summary"):
        return {"intent": "report", "project": tail}
    if first in ("run", "execute") or low.startswith("run tests"):
        return {"intent": "run", "project": tail}
    if first in ("usage", "cost", "spend"):
        return {"intent": "usage", "project": tail}
    if "generate plan" in low or "test plan" in low or first in ("discover", "discovery"):
        return None  # let the LLM extract the project cleanly
    return None


async def route_intent_llm(db, text: str, project_names: List[str], user_id: str) -> Dict[str, Any]:
    from llm_service import llm_complete, extract_json, AIUnavailable
    user_prompt = (
        f"Known projects: {', '.join(project_names[:30]) or '(none)'}\n"
        f"Message: {text[:500]}"
    )
    try:
        raw = await llm_complete(
            db, INTENT_SYSTEM, user_prompt, json_mode=True,
            usage_tags={"feature": "agent_chat_intent", "user_id": user_id},
        )
        parsed = extract_json(raw) or {}
    except AIUnavailable:
        return {"intent": "smalltalk", "project": None, "ai_down": True}
    except Exception:
        logger.exception("agent intent LLM routing failed")
        return {"intent": "smalltalk", "project": None}
    intent = parsed.get("intent")
    if intent not in INTENTS:
        intent = "smalltalk"
    project = parsed.get("project")
    return {"intent": intent, "project": project if isinstance(project, str) else None}


# ---------------------------------------------------------------------------
# Conversation state
# ---------------------------------------------------------------------------

async def _get_conversation(db, identity: Dict[str, str], binding: Dict[str, Any]) -> Dict[str, Any]:
    from utils.helpers import new_id
    key = {
        "provider": "teams",
        "thread_id": identity["thread_id"],
        "chat_user_id": identity["chat_user_id"],
    }
    conv = await db.agent_conversations.find_one(key, {"_id": 0})
    if conv:
        return conv
    conv = {
        **key,
        "id": new_id("agc_"),
        "binding_id": binding["id"],
        "user_id": binding["user_id"],
        "pending_approval": None,
        "created_at": _iso(now_utc()),
        "updated_at": _iso(now_utc()),
    }
    await db.agent_conversations.update_one(key, {"$setOnInsert": conv}, upsert=True)
    return conv


async def _set_pending(db, conv: Dict[str, Any], pending: Optional[Dict[str, Any]]) -> None:
    await db.agent_conversations.update_one(
        {"id": conv["id"]},
        {"$set": {"pending_approval": pending, "updated_at": _iso(now_utc())}},
    )


# ---------------------------------------------------------------------------
# Action handlers
# ---------------------------------------------------------------------------

def _fmt_exec_line(e: Dict[str, Any]) -> str:
    status = e.get("status", "unknown")
    badge = {"passed": "✅", "failed": "❌", "running": "🟡", "queued": "⏳",
             "paused": "⏸️", "stopped": "⏹️"}.get(status, "ℹ️")
    total = e.get("total_cases") or 0
    passed = e.get("passed") or 0
    failed = e.get("failed") or 0
    counts = f" — {passed}/{total} passed, {failed} failed" if total else ""
    return f"{badge} **{status.upper()}**{counts}"


async def _latest_execution(db, project_id: str, finished_only: bool = False) -> Optional[Dict[str, Any]]:
    q: Dict[str, Any] = {"project_id": project_id}
    if finished_only:
        q["status"] = {"$in": ["passed", "failed", "stopped"]}
    rows = await db.executions.find(q, {"_id": 0}).sort("started_at", -1).to_list(1)
    return rows[0] if rows else None


async def handle_status(db, project: Dict[str, Any]) -> str:
    e = await _latest_execution(db, project["id"])
    if not e:
        return (
            f"**{project['name']}** has no runs yet. Say **run {project['name']}** "
            f"and I'll propose one, or open {_project_link(project['id'])}"
        )
    line = _fmt_exec_line(e)
    trigger = e.get("trigger") or "manual"
    started = (e.get("started_at") or "")[:19].replace("T", " ")
    gh = e.get("github") or {}
    pr_line = ""
    if gh.get("pr_number"):
        pr_line = f"\nTriggered by PR **#{gh['pr_number']}** on `{gh.get('branch', '?')}`."
    return (
        f"Latest run for **{project['name']}**: {line}\n"
        f"Started {started} UTC · trigger: {trigger}{pr_line}\n"
        f"[Open the replay viewer]({_exec_link(project['id'], e['id'])})"
    )


async def handle_report(db, project: Dict[str, Any]) -> str:
    e = await _latest_execution(db, project["id"], finished_only=True)
    if not e:
        return (
            f"**{project['name']}** has no finished runs to report on yet. "
            f"Say **run {project['name']}** to propose one."
        )
    from agent_summary_service import generate_execution_agent_summary
    summary = e.get("agent_summary")
    if not summary or summary.get("error"):
        summary = await generate_execution_agent_summary(db, e["id"], force=False)
    line = _fmt_exec_line(e)
    parts = [f"**{project['name']}** — last run: {line}"]
    if summary and summary.get("headline"):
        parts.append(f"\n_{summary['headline']}_")
        for b in (summary.get("bullets") or [])[:5]:
            parts.append(f"- {b}")
        rr = summary.get("release_ready")
        if rr is not None:
            parts.append(
                f"\n**Release ready:** {'yes' if rr else 'no'} "
                f"(confidence: {summary.get('confidence', 'medium')})"
            )
        if summary.get("top_failure"):
            parts.append(f"**Fix first:** {summary['top_failure']}")
    parts.append(f"\n[Full report & timeline]({_exec_link(project['id'], e['id'])})")
    return "\n".join(parts)


async def propose_run(db, conv: Dict[str, Any], user: Dict[str, Any], project: Dict[str, Any]) -> str:
    role = await role_for_project(db, user, project)
    from rbac import _role_at_least
    if not _role_at_least(role, "editor"):
        return (
            f"You're **{role or 'not a member'}** on **{project['name']}** — running tests "
            "needs the editor role. Ask an org admin to upgrade you."
        )
    from utils.helpers import _resolve_plan
    plan = await _resolve_plan(project["id"])
    if not plan or not plan.get("modules"):
        return (
            f"**{project['name']}** has no test plan yet. Say "
            f"**generate plan {project['name']}** and I'll propose AI discovery + plan generation."
        )
    case_count = sum(
        len(g.get("cases", []))
        for m in plan.get("modules", [])
        for g in m.get("groups", [])
    )
    expires = now_utc() + timedelta(minutes=APPROVAL_TTL_MINUTES)
    await _set_pending(db, conv, {
        "kind": "run",
        "project_id": project["id"],
        "project_name": project.get("name"),
        "plan_id": plan.get("id"),
        "plan_name": plan.get("name") or "Default",
        "case_count": case_count,
        "created_at": _iso(now_utc()),
        "expires_at": _iso(expires),
    })
    return (
        f"**Proposed:** run plan **{plan.get('name') or 'Default'}** "
        f"({case_count} cases) on **{project['name']}** in real Chromium.\n"
        f"Reply **approve** within {APPROVAL_TTL_MINUTES} minutes to start, or **cancel**.\n"
        f"_I never start a run without your OK._"
    )


async def propose_generate_plan(db, conv: Dict[str, Any], user: Dict[str, Any], project: Dict[str, Any]) -> str:
    role = await role_for_project(db, user, project)
    from rbac import _role_at_least
    if not _role_at_least(role, "editor"):
        return (
            f"You're **{role or 'not a member'}** on **{project['name']}** — generating a plan "
            "needs the editor role. Ask an org admin to upgrade you."
        )
    expires = now_utc() + timedelta(minutes=APPROVAL_TTL_MINUTES)
    await _set_pending(db, conv, {
        "kind": "generate_plan",
        "project_id": project["id"],
        "project_name": project.get("name"),
        "created_at": _iso(now_utc()),
        "expires_at": _iso(expires),
    })
    return (
        f"**Proposed:** AI discovery + test-plan generation for **{project['name']}** "
        f"({project.get('url', 'no URL set')}).\n"
        f"I'll crawl the app, identify test areas, and draft a structured plan you can edit "
        f"in Greenlight before anything runs.\n"
        f"Reply **approve** within {APPROVAL_TTL_MINUTES} minutes to start, or **cancel**."
    )


async def propose_test_changes(
    db, conv: Dict[str, Any], user: Dict[str, Any], project: Dict[str, Any],
    intent_info: Dict[str, Any],
) -> str:
    """Propose change-driven testing of a PR or the last N commits."""
    role = await role_for_project(db, user, project)
    from rbac import _role_at_least
    if not _role_at_least(role, "editor"):
        return (
            f"You're **{role or 'not a member'}** on **{project['name']}** — change testing "
            "needs the editor role."
        )
    from change_analysis import resolve_github_token
    repo = "".join((project.get("github_repo") or "").split())
    token = resolve_github_token(project)
    if not repo or not token:
        return (
            f"**{project['name']}** has no GitHub repo + token configured. "
            f"Set them in Project settings → GitHub first: {_project_link(project['id'])}"
        )
    pr_number = intent_info.get("pr_number")
    recent = intent_info.get("recent")
    if pr_number:
        what = f"PR **#{pr_number}**"
        pending_payload = {"pr_number": int(pr_number)}
    else:
        recent = max(1, min(int(recent or 3), 10))
        what = f"the last **{recent}** commit(s)"
        pending_payload = {"recent": recent}
    expires = now_utc() + timedelta(minutes=APPROVAL_TTL_MINUTES)
    await _set_pending(db, conv, {
        "kind": "test_changes",
        "project_id": project["id"],
        "project_name": project.get("name"),
        **pending_payload,
        "created_at": _iso(now_utc()),
        "expires_at": _iso(expires),
    })
    return (
        f"**Proposed:** analyze {what} on `{repo}` for **{project['name']}** — "
        f"I'll read the diff, add targeted test cases for what changed, and run them "
        f"on the branch-matched environment.\n"
        f"Reply **approve** within {APPROVAL_TTL_MINUTES} minutes to start, or **cancel**."
    )


async def _approve_test_changes(
    db, user: Dict[str, Any], pending: Dict[str, Any],
    agent_thread: Optional[Dict[str, Any]] = None,
) -> str:
    from change_analysis import (
        resolve_github_token, schedule_change_driven_testing,
    )
    from github_service import fetch_pr_changes, fetch_recent_commits, fetch_commit_changes

    project = await db.projects.find_one({"id": pending["project_id"]}, {"_id": 0})
    if not project:
        return "That project no longer exists — proposal cancelled."
    repo = "".join((project.get("github_repo") or "").split())
    token = resolve_github_token(project)
    if not repo or not token:
        return "GitHub repo/token is no longer configured on that project."

    change_set = None
    if pending.get("pr_number"):
        change_set = await fetch_pr_changes(token, repo, int(pending["pr_number"]))
        if change_set:
            change_set["source"] = "teams_chat_pr"
    else:
        commits = await fetch_recent_commits(token, repo, limit=int(pending.get("recent") or 3))
        if commits:
            files, msgs = [], []
            for c in commits:
                rich = await fetch_commit_changes(token, repo, c["sha"])
                if rich:
                    msgs.append(rich.get("message") or "")
                    files.extend(rich.get("files") or [])
            change_set = {
                "source": "teams_chat_recent",
                "sha": commits[0]["sha"],
                "shas": [c["sha"] for c in commits],
                "message": "\n".join(msgs),
                "files": files,
            }
    if not change_set:
        return f"I couldn't fetch those changes from `{repo}` — check the token's permissions."
    change_set.setdefault("repo", repo)

    schedule_change_driven_testing(
        db, project, change_set, requested_by=user["id"],
        agent_thread=agent_thread,
    )
    return (
        f"🔍 Started change analysis + testing for **{project['name']}** "
        f"({len(change_set.get('files') or [])} changed files). I'll analyze the diff, "
        f"add targeted cases, and run them.\n"
        f"[Watch progress]({_project_link(project['id'])}) — ask me "
        f"**status {project['name']}** for updates."
    )


async def _approve_run(
    db, user: Dict[str, Any], pending: Dict[str, Any],
    agent_thread: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Optional[str]]:
    """Enqueue the approved execution. Returns (reply, execution_id)."""
    from utils.helpers import now_iso, new_id
    from runner.queue import enqueue_execution
    from runner.engine_keys import normalize_engines

    project = await db.projects.find_one({"id": pending["project_id"]}, {"_id": 0})
    if not project:
        return ("That project no longer exists — proposal cancelled.", None)
    requested_engines = normalize_engines(
        None, project_default=(project.get("browser_engine") or "chromium"),
    )
    execution_id = new_id("exec_")
    ts = now_iso()
    await db.executions.insert_one({
        "id": execution_id,
        "project_id": project["id"],
        "plan_id": pending.get("plan_id"),
        "status": "queued",
        "started_at": ts,
        "trigger": "teams_chat",
        "case_runs": [],
        "owner_id": user["id"],
        # D2 — lets the bot transport post the result back into the
        # thread that approved this run (no-op on the D1 transport).
        "agent_thread": agent_thread,
    })
    await enqueue_execution(
        db,
        execution_id=execution_id,
        project_id=project["id"],
        plan_id=pending.get("plan_id"),
        parallelism=project.get("parallelism") or 1,
        requested_engines=requested_engines,
    )
    reply = (
        f"🚀 Started run **{pending.get('plan_name', 'Default')}** on "
        f"**{project['name']}** ({pending.get('case_count', '?')} cases).\n"
        f"[Watch it live]({_exec_link(project['id'], execution_id)}) — "
        f"ask me **status {project['name']}** anytime."
    )
    return reply, execution_id


async def _approve_generate_plan(db, user: Dict[str, Any], pending: Dict[str, Any]) -> str:
    """Kick plan generation off in the background — it takes minutes, and
    a Teams outgoing-webhook reply must be immediate."""
    import asyncio

    project = await db.projects.find_one({"id": pending["project_id"]}, {"_id": 0})
    if not project:
        return "That project no longer exists — proposal cancelled."

    async def _bg():
        from utils.helpers import now_iso, new_id, _resolve_plan, _ensure_default_plan
        from progress_tracker import progress
        from plan_orchestrator import orchestrate_plan_generation
        try:
            target = await _resolve_plan(project["id"]) or await _ensure_default_plan(project["id"])
            async with progress(db, project["id"], kind="generate") as track:
                plan_json = await orchestrate_plan_generation(
                    db, project, existing_plan=None, instruction=None,
                    progress_tracker=track,
                )
            if isinstance(plan_json, dict) and plan_json.get("_awaiting_review"):
                return
            modules = plan_json.get("modules", [])
            for m in modules:
                m.setdefault("id", new_id("mod_"))
                for g in m.get("groups", []):
                    g.setdefault("id", new_id("grp_"))
                    for c in g.get("cases", []):
                        c.setdefault("id", new_id("case_"))
            await db.test_plans.update_one(
                {"id": target["id"]},
                {"$set": {
                    "modules": modules,
                    "ai_generated": True,
                    "updated_at": now_iso(),
                }},
            )
        except Exception:
            logger.exception("chat-triggered plan generation failed for %s", project["id"])

    asyncio.get_running_loop().create_task(_bg())
    return (
        f"🔍 Started AI discovery + plan generation for **{project['name']}**. "
        f"This usually takes a few minutes.\n"
        f"[Watch progress / edit the draft]({_project_link(project['id'])}) — "
        f"the plan is a proposal until you review it."
    )


async def handle_usage(db, user: Dict[str, Any], project: Optional[Dict[str, Any]], projects: List[Dict[str, Any]]) -> str:
    from llm_usage import aggregate_llm_usage
    if project:
        scope_ids = [project["id"]]
        scope_label = f"**{project['name']}**"
    else:
        scope_ids = [p["id"] for p in projects]
        scope_label = f"your {len(scope_ids)} project(s)"
    if not scope_ids:
        return "No projects in scope — nothing to report."
    agg = await aggregate_llm_usage(db, project_ids=scope_ids, days=30)
    t = agg.get("totals") or {}
    if not t.get("calls"):
        return f"No LLM usage recorded for {scope_label} in the last 30 days."
    lines = [
        f"**LLM usage for {scope_label}** (last 30 days):",
        f"- {t.get('calls', 0)} calls · {t.get('total', 0):,} tokens · ~${t.get('cost_usd', 0.0):.2f}",
    ]
    for row in (agg.get("by_op") or [])[:4]:
        lines.append(f"- {row.get('op')}: ~${row.get('cost_usd', 0.0):.2f} ({row.get('calls', 0)} calls)")
    lines.append(f"\nFull breakdown: {frontend_url()}/settings")
    return "\n".join(lines)


def handle_projects_list(projects: List[Dict[str, Any]], default_project_id: Optional[str]) -> str:
    if not projects:
        return (
            "I can't see any projects for your account yet. Create one in Greenlight "
            f"({frontend_url()}/projects) and ask me again."
        )
    lines = ["**Projects I can access for you:**"]
    for p in projects[:20]:
        star = " ⭐ _(default)_" if p["id"] == default_project_id else ""
        lines.append(f"- **{p['name']}** — {p.get('url', '')}{star}")
    if len(projects) > 20:
        lines.append(f"…and {len(projects) - 20} more.")
    lines.append("\nSet a default with **use <project name>**.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main entry — one inbound activity → one reply
# ---------------------------------------------------------------------------

async def handle_teams_activity(db, activity: Dict[str, Any]) -> str:
    identity = parse_chat_identity(activity)
    text = clean_activity_text(activity.get("text"))
    if not identity["chat_user_id"]:
        return "I couldn't identify you from this message — try again from a Teams channel."

    fast = route_intent_fast(text)

    # --- unbound paths: link / everything else gets onboarding text ----
    binding = await get_binding(db, identity)
    if fast and fast["intent"] == "link":
        # v1.1.1 security pass — brute-force guard on link codes. The
        # code space is large (31^6), but this path runs BEFORE any
        # binding exists, so it gets its own per-chat-identity limiter
        # (5 attempts / 10 min) instead of the per-user chat limit.
        from rate_limit import check_rate_limit, parse_limit_from_env
        link_limit = parse_limit_from_env(
            os.environ.get("AGENT_LINK_ATTEMPTS_PER_10MIN"), 5,
        )
        link_decision = await check_rate_limit(
            db,
            user_id=f"agent_link:{identity['tenant_id']}:{identity['chat_user_id']}",
            bucket="agent_link",
            limit=link_limit,
            window_seconds=600,
        )
        if not link_decision.allowed:
            return (
                f"⏳ Too many link attempts. Try again in "
                f"{link_decision.retry_after_seconds}s with a fresh code."
            )
        new_binding = await consume_binding_code(db, fast["code"], identity)
        if not new_binding:
            return (
                "That code is invalid or expired. Generate a fresh one in "
                "Greenlight → **Settings → Teams agent** (codes last 15 minutes)."
            )
        user = await db.users.find_one({"id": new_binding["user_id"]}, {"_id": 0, "password_hash": 0})
        name = (user or {}).get("name") or (user or {}).get("email") or "your account"
        await log_agent_action(
            db, user_id=new_binding["user_id"], conversation_id=None, intent="link",
            input_text=text, output_summary="chat identity bound",
        )
        return (
            f"✅ Linked! This chat now acts as **{name}** (scoped to your existing "
            f"Greenlight role — nothing more).\nSay **help** to see what I can do, "
            f"or **projects** to get started."
        )
    if not binding:
        return NOT_LINKED_TEXT

    user = await db.users.find_one({"id": binding["user_id"]}, {"_id": 0, "password_hash": 0})
    if not user:
        await db.agent_bindings.delete_one({"id": binding["id"]})
        return "The Greenlight account this chat was linked to no longer exists. Link again with a new code."

    await db.agent_bindings.update_one(
        {"id": binding["id"]}, {"$set": {"last_used_at": _iso(now_utc())}},
    )

    # --- rate limit (per bound Greenlight user) -------------------------
    from rate_limit import check_rate_limit, parse_limit_from_env
    limit = parse_limit_from_env(os.environ.get("AGENT_CHAT_RATE_LIMIT_PER_MIN"), 20)
    decision = await check_rate_limit(
        db, user_id=user["id"], bucket="agent_chat", limit=limit, window_seconds=60,
    )
    if not decision.allowed:
        return (
            f"⏳ You're sending messages faster than my rate limit "
            f"({decision.limit}/min). Try again in {decision.retry_after_seconds}s."
        )

    conv = await _get_conversation(db, identity, binding)
    projects = await list_projects_for_user(db, user)
    default_pid = binding.get("default_project_id")

    intent_info = fast or route_intent_fast(text)
    if intent_info is None:
        intent_info = await route_intent_llm(
            db, text, [p.get("name") or "" for p in projects], user["id"],
        )
    intent = intent_info["intent"]

    async def _audit(output: str, approval_state: str = "n/a",
                     project_id: Optional[str] = None,
                     linked_execution_id: Optional[str] = None) -> str:
        await log_agent_action(
            db, user_id=user["id"], conversation_id=conv["id"], intent=intent,
            input_text=text, output_summary=output, approval_state=approval_state,
            project_id=project_id, linked_execution_id=linked_execution_id,
        )
        return output

    # --- session intents -------------------------------------------------
    if intent == "help":
        return HELP_TEXT
    if intent == "unlink":
        await db.agent_bindings.delete_one({"id": binding["id"]})
        await _set_pending(db, conv, None)
        return await _audit("🔓 Unlinked. This chat no longer has access to your Greenlight account.")
    if intent == "projects":
        return await _audit(handle_projects_list(projects, default_pid))
    if intent == "use":
        project, err = resolve_project_by_hint(projects, intent_info.get("project"))
        if err:
            return err
        await db.agent_bindings.update_one(
            {"id": binding["id"]}, {"$set": {"default_project_id": project["id"]}},
        )
        return await _audit(
            f"⭐ Default project for this chat is now **{project['name']}**.",
            project_id=project["id"],
        )

    # --- approval flow ----------------------------------------------------
    if intent == "approve":
        pending = conv.get("pending_approval")
        # Re-read in case another message updated it.
        fresh = await db.agent_conversations.find_one({"id": conv["id"]}, {"_id": 0, "pending_approval": 1})
        pending = (fresh or {}).get("pending_approval") or pending
        if not pending:
            return "There's nothing waiting for approval. Ask me to **run** or **generate plan** first."
        if pending.get("expires_at", "") < _iso(now_utc()):
            await _set_pending(db, conv, None)
            return "That proposal expired. Ask me again and I'll re-propose it."
        await _set_pending(db, conv, None)
        # D2 — where to post the run-finished card. Only useful when a
        # Bot Framework conversation reference exists for this thread;
        # harmless on the D1 outgoing-webhook transport.
        agent_thread = {"provider": "teams", "thread_id": identity["thread_id"]}
        if pending["kind"] == "run":
            reply, execution_id = await _approve_run(db, user, pending, agent_thread)
            return await _audit(reply, approval_state="approved",
                                project_id=pending.get("project_id"),
                                linked_execution_id=execution_id)
        if pending["kind"] == "generate_plan":
            reply = await _approve_generate_plan(db, user, pending)
            return await _audit(reply, approval_state="approved",
                                project_id=pending.get("project_id"))
        if pending["kind"] == "test_changes":
            reply = await _approve_test_changes(db, user, pending, agent_thread)
            return await _audit(reply, approval_state="approved",
                                project_id=pending.get("project_id"))
        return "I don't recognise that pending proposal — it's been cleared."
    if intent == "cancel":
        had = bool(conv.get("pending_approval"))
        fresh = await db.agent_conversations.find_one({"id": conv["id"]}, {"_id": 0, "pending_approval": 1})
        had = bool((fresh or {}).get("pending_approval")) or had
        await _set_pending(db, conv, None)
        return await _audit("👍 Cancelled." if had else "Nothing to cancel.",
                            approval_state="rejected" if had else "n/a")

    # --- QA monitor intent — auto-pipeline from Teams message ---------------
    if intent == "qa_monitor":
        # Find the project: use hint, default, or single accessible project.
        hint = intent_info.get("project")
        project, err = resolve_project_by_hint(projects, hint, default_pid)
        if err:
            # Can't resolve project — fall back to the default-project
            # message so the user can set one with `use <project>`.
            return await _audit(err, project_id=None)

        # Check editor role before launching anything.
        role = await role_for_project(db, user, project)
        from rbac import _role_at_least
        if not _role_at_least(role, "editor"):
            return await _audit(
                f"You're **{role or 'not a member'}** on **{project['name']}** — "
                "auto-QA monitoring needs the editor role. Ask an org admin to upgrade you.",
                project_id=project["id"]
            )

        # Build a synthetic Teams message document and fire the monitor
        # pipeline in the background so we can reply immediately.
        import asyncio
        from utils.helpers import new_id, now_iso
        msg_id = new_id("msg_webhook_")
        thread_id = identity["thread_id"] or new_id("thread_webhook_")
        synthetic_msg = {
            "message_id": msg_id,
            "thread_id": thread_id,
            "project_id": project["id"],
            "content": text,
            "author": identity["chat_user_name"] or "Teams User",
            "created_at": now_iso(),
        }

        async def _run_monitor():
            try:
                from teams_monitor import process_single_message
                await process_single_message(db, project, synthetic_msg)
            except Exception:
                logger.exception(
                    "QA monitor pipeline failed for webhook message %s", msg_id
                )

        asyncio.get_running_loop().create_task(_run_monitor())

        reply = (
            f"🤖 **QA Monitor activated** for **{project['name']}**!\n\n"
            f"I've received your requirement description and am generating a full test plan "
            f"covering **positive, negative, edge, and regression** scenarios.\n\n"
            f"- The test plan and execution will be scheduled automatically.\n"
            f"- Track progress: [{project['name']} executions]({_project_link(project['id'])})\n"
            f"- Ask me **status {project['name']}** once tests complete for results.\n\n"
            f"_No approval needed — your message was treated as a self-describing requirement._"
        )
        return await _audit(reply, approval_state="n/a", project_id=project["id"])

    # --- project-scoped intents --------------------------------------------
    if intent in ("status", "report", "run", "generate_plan", "usage", "test_changes"):
        hint = intent_info.get("project")
        project, err = resolve_project_by_hint(projects, hint, default_pid)
        if intent == "usage" and not project and not hint:
            return await _audit(await handle_usage(db, user, None, projects))
        if err:
            return err
        if intent == "test_changes":
            return await _audit(
                await propose_test_changes(db, conv, user, project, intent_info),
                approval_state="proposed", project_id=project["id"])
        if intent == "status":
            return await _audit(await handle_status(db, project), project_id=project["id"])
        if intent == "report":
            return await _audit(await handle_report(db, project), project_id=project["id"])
        if intent == "run":
            return await _audit(await propose_run(db, conv, user, project),
                                approval_state="proposed", project_id=project["id"])
        if intent == "generate_plan":
            return await _audit(await propose_generate_plan(db, conv, user, project),
                                approval_state="proposed", project_id=project["id"])
        if intent == "usage":
            return await _audit(await handle_usage(db, user, project, projects),
                                project_id=project["id"])

    # --- fallback -----------------------------------------------------------
    if intent_info.get("ai_down"):
        return (
            "I couldn't reach the AI router just now, but the basics still work: "
            "**status**, **report**, **run**, **projects**, **usage**. "
        )
    return (
        "I'm Greenlight's QA agent — I test apps, report results, and propose runs. "
        "Say **help** to see everything I can do."
    )
