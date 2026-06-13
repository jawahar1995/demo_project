"""Slack/Discord/generic webhook notifications for stuck-cases threshold alerts."""
from __future__ import annotations

import os
import logging
from typing import Optional, List, Dict, Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

SLACK_HOSTS = {"hooks.slack.com"}
DISCORD_HOSTS = {"discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"}
# Microsoft Teams — legacy "Office 365 Connector" webhooks
TEAMS_LEGACY_HOST_SUFFIXES = (".webhook.office.com", "outlook.office.com", "outlook.office365.com")
# Microsoft Teams — new "Workflows" via Power Automate (replacing legacy connectors)
TEAMS_WORKFLOW_HOST_SUFFIXES = (".logic.azure.com",)


def _rule_matches_case(rule: Dict[str, Any], case: Dict[str, Any]) -> bool:
    """Return True if the routing rule matches the given stuck case.

    A rule matches when BOTH of its non-empty filters match:
      - match_priority (case-insensitive exact match on case.priority)
      - match_tag (case tag list contains this tag)
    A rule with no filters matches nothing (would be too noisy).
    """
    mp = (rule.get("match_priority") or "").strip().lower()
    mt = (rule.get("match_tag") or "").strip()
    if not mp and not mt:
        return False
    if mp and (case.get("priority") or "").lower() != mp:
        return False
    if mt and mt not in (case.get("tags") or []):
        return False
    return True


def _split_csv(raw: str) -> List[str]:
    if not raw:
        return []
    parts = [p.strip() for p in raw.replace(";", ",").replace("\n", ",").split(",")]
    return [p for p in parts if p]


def compute_routing(
    routes: List[Dict[str, Any]],
    stuck_cases: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Return {mentions: "@handle1 @team", emails: [addr, ...], matched_cases: [...]}.

    Unions every mention string + email list across all rules that match at
    least one stuck case. Duplicates removed, original order preserved.
    """
    mention_order: List[str] = []
    mention_set = set()
    email_order: List[str] = []
    email_set = set()
    matched_cases: List[Dict[str, Any]] = []
    if not routes or not stuck_cases:
        return {"mentions": "", "emails": [], "matched_cases": []}
    matched_case_ids = set()
    for rule in routes:
        case_hits = [c for c in stuck_cases if _rule_matches_case(rule, c)]
        if not case_hits:
            continue
        for m in _split_csv(rule.get("slack_mentions") or ""):
            if m not in mention_set:
                mention_set.add(m)
                mention_order.append(m)
        for e in _split_csv(rule.get("email_recipients") or ""):
            if "@" in e and e not in email_set:
                email_set.add(e)
                email_order.append(e)
        for c in case_hits:
            cid = c.get("case_id")
            if cid not in matched_case_ids:
                matched_case_ids.add(cid)
                matched_cases.append(c)
    return {
        "mentions": " ".join(mention_order),
        "emails": email_order,
        "matched_cases": matched_cases,
    }


def detect_provider(url: str) -> str:
    """Return 'slack' | 'discord' | 'teams' | 'teams_workflow' | 'generic'.

    Microsoft Teams webhooks come in two flavours:
      - 'teams'           — legacy Office 365 Connector (MessageCard payload)
      - 'teams_workflow'  — new Power Automate Workflow (Adaptive Card payload)
    """
    if not url:
        return "generic"
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "generic"
    if host in SLACK_HOSTS:
        return "slack"
    if host in DISCORD_HOSTS:
        return "discord"
    for suf in TEAMS_LEGACY_HOST_SUFFIXES:
        if host == suf.lstrip(".") or host.endswith(suf):
            return "teams"
    for suf in TEAMS_WORKFLOW_HOST_SUFFIXES:
        if host.endswith(suf):
            return "teams_workflow"
    return "generic"


def _truncate(text: str, n: int = 200) -> str:
    text = text or ""
    return text if len(text) <= n else text[: n - 1] + "…"


def build_slack_payload(
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    open_url: Optional[str],
    mentions: Optional[str] = None,
) -> Dict[str, Any]:
    project_name = project.get("name", "Project")
    header = f":rotating_light: Greenlight: {len(stuck_cases)} stuck cases on {project_name}"
    lines = []
    if mentions:
        lines.append(mentions)
    lines.extend([
        f"*{header}*",
        f"Threshold *{threshold}* exceeded · {len(stuck_cases)} stuck / {total_failures} total failures",
    ])
    if open_url:
        lines.append(f"<{open_url}|Open execution>")
    sample = stuck_cases[:5]
    for c in sample:
        name = _truncate(c.get("case_name") or "case", 80)
        err = _truncate(c.get("error") or "", 160)
        prio = c.get("priority") or ""
        prefix = f"[{prio.upper()}] " if prio in ("critical", "high") else ""
        lines.append(f"• {prefix}*{name}* — `{err}`")
    if len(stuck_cases) > len(sample):
        lines.append(f"_…and {len(stuck_cases) - len(sample)} more_")
    return {"text": "\n".join(lines)}


def build_discord_payload(
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    open_url: Optional[str],
    mentions: Optional[str] = None,
) -> Dict[str, Any]:
    project_name = project.get("name", "Project")
    sample = stuck_cases[:5]
    field_value_lines = []
    for c in sample:
        name = _truncate(c.get("case_name") or "case", 80)
        err = _truncate(c.get("error") or "", 140)
        prio = c.get("priority") or ""
        prefix = f"[{prio.upper()}] " if prio in ("critical", "high") else ""
        field_value_lines.append(f"• {prefix}**{name}** — `{err}`")
    if len(stuck_cases) > len(sample):
        field_value_lines.append(f"…and {len(stuck_cases) - len(sample)} more")
    embed = {
        "title": f"🚨 Greenlight: {len(stuck_cases)} stuck cases on {project_name}",
        "description": (
            f"Threshold **{threshold}** exceeded · {len(stuck_cases)} stuck "
            f"/ {total_failures} total failures"
        ),
        "color": 0xEF4444,
        "fields": [{
            "name": "Stuck cases",
            "value": "\n".join(field_value_lines)[:1024] or "—",
            "inline": False,
        }],
    }
    if open_url:
        embed["url"] = open_url
    payload: Dict[str, Any] = {"embeds": [embed]}
    if mentions:
        payload["content"] = mentions
    return payload


def build_teams_payload(
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    open_url: Optional[str],
    mentions: Optional[str] = None,
) -> Dict[str, Any]:
    """Legacy Office 365 Connector MessageCard for incoming Teams webhooks
    from `*.webhook.office.com`. Limited to 25KB; we cap the case list at 5."""
    project_name = project.get("name", "Project")
    sample = stuck_cases[:5]
    fact_lines = []
    for c in sample:
        name = _truncate(c.get("case_name") or "case", 80)
        err = _truncate(c.get("error") or "", 140)
        prio = (c.get("priority") or "").upper()
        prefix = f"[{prio}] " if prio in ("CRITICAL", "HIGH") else ""
        fact_lines.append({"name": f"{prefix}{name}", "value": err or "—"})
    if len(stuck_cases) > len(sample):
        fact_lines.append({
            "name": "More",
            "value": f"…and {len(stuck_cases) - len(sample)} more",
        })
    summary_text = (
        f"Threshold **{threshold}** exceeded · "
        f"{len(stuck_cases)} stuck / {total_failures} total failures"
    )
    if mentions:
        summary_text = f"{mentions}\n\n{summary_text}"
    card: Dict[str, Any] = {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "summary": f"Greenlight: {len(stuck_cases)} stuck cases on {project_name}",
        "themeColor": "EF4444",
        "title": f"🚨 Greenlight: {len(stuck_cases)} stuck cases on {project_name}",
        "text": summary_text,
        "sections": [{"facts": fact_lines}] if fact_lines else [],
    }
    if open_url:
        card["potentialAction"] = [{
            "@type": "OpenUri",
            "name": "Open execution",
            "targets": [{"os": "default", "uri": open_url}],
        }]
    return card


def build_teams_workflow_payload(
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    open_url: Optional[str],
    mentions: Optional[str] = None,
) -> Dict[str, Any]:
    """Adaptive Card payload for the new Teams "Workflows" webhooks
    (`*.logic.azure.com`). Power Automate expects {type:'message', attachments:[…]}."""
    project_name = project.get("name", "Project")
    sample = stuck_cases[:5]
    body: List[Dict[str, Any]] = [
        {
            "type": "TextBlock",
            "size": "Large",
            "weight": "Bolder",
            "color": "Attention",
            "text": f"🚨 Greenlight: {len(stuck_cases)} stuck cases on {project_name}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "spacing": "None",
            "isSubtle": True,
            "text": (
                f"Threshold **{threshold}** exceeded · "
                f"{len(stuck_cases)} stuck / {total_failures} total failures"
            ),
            "wrap": True,
        },
    ]
    if mentions:
        body.insert(0, {"type": "TextBlock", "text": mentions, "wrap": True})
    facts: List[Dict[str, str]] = []
    for c in sample:
        name = _truncate(c.get("case_name") or "case", 80)
        err = _truncate(c.get("error") or "", 140)
        prio = (c.get("priority") or "").upper()
        prefix = f"[{prio}] " if prio in ("CRITICAL", "HIGH") else ""
        facts.append({"title": f"{prefix}{name}", "value": err or "—"})
    if len(stuck_cases) > len(sample):
        facts.append({
            "title": "More",
            "value": f"…and {len(stuck_cases) - len(sample)} more",
        })
    if facts:
        body.append({"type": "FactSet", "facts": facts})
    actions: List[Dict[str, Any]] = []
    if open_url:
        actions.append({
            "type": "Action.OpenUrl",
            "title": "Open execution",
            "url": open_url,
        })
    card: Dict[str, Any] = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
    }
    if actions:
        card["actions"] = actions
    return {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": card,
        }],
    }


def build_generic_payload(
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    open_url: Optional[str],
) -> Dict[str, Any]:
    return {
        "event": "stuck_threshold_exceeded",
        "project_id": project.get("id"),
        "project_name": project.get("name"),
        "execution_id": execution_id,
        "stuck_count": len(stuck_cases),
        "total_failures": total_failures,
        "threshold": threshold,
        "open_url": open_url,
        "stuck_cases": [
            {
                "case_id": c.get("case_id"),
                "case_name": c.get("case_name"),
                "module_name": c.get("module_name"),
                "error": _truncate(c.get("error") or "", 240),
            }
            for c in stuck_cases[:25]
        ],
    }


async def _post_payload(webhook_url: str, payload: Dict[str, Any], context: str) -> bool:
    """Shared HTTP transport for any provider-specific payload. Returns True on 2xx."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as cx:
            r = await cx.post(webhook_url, json=payload)
            ok = 200 <= r.status_code < 300
            if not ok:
                logger.warning(
                    "Notification webhook failed (%s): %s — %s",
                    context, r.status_code, _truncate(r.text or "", 200),
                )
            return ok
    except Exception as e:
        logger.warning("Notification webhook exception (%s): %s", context, e)
        return False


# ----------------------- Customer-Service ticket alerts ---------------------
# Reuses the same Slack/Teams/Discord/generic provider detection as the project
# stuck-case alerts; only the payload shape changes (a ticket has different
# fields from an execution).

def _ticket_summary(event: str, ticket: Dict[str, Any]) -> str:
    sub = _truncate(ticket.get("subject") or "(no subject)", 120)
    prio = (ticket.get("priority") or "medium").upper()
    if event == "new_ticket":
        return f"🎫 New ticket [{prio}]: {sub}"
    if event == "new_message":
        return f"💬 New reply on [{prio}]: {sub}"
    if event == "status_change":
        return f"🔁 Status changed on [{prio}]: {sub}"
    return f"Ticket update [{prio}]: {sub}"


def build_ticket_slack_payload(
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]],
    body_preview: Optional[str],
    open_url: Optional[str],
) -> Dict[str, Any]:
    title = _ticket_summary(event, ticket)
    fields = [
        {"type": "mrkdwn", "text": f"*From:*\n{ticket.get('user_email') or '—'}"},
        {"type": "mrkdwn", "text": f"*Status:*\n{(ticket.get('status') or 'open').replace('_', ' ')}"},
    ]
    if actor and event == "new_message":
        role = (actor.get("role") or "user").upper()
        fields.append({"type": "mrkdwn", "text": f"*Reply by:*\n{actor.get('email') or '—'} ({role})"})
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": title}},
        {"type": "section", "fields": fields},
    ]
    if body_preview:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": f"> {_truncate(body_preview, 600)}"},
        })
    if open_url:
        blocks.append({
            "type": "actions",
            "elements": [{
                "type": "button",
                "text": {"type": "plain_text", "text": "Open ticket"},
                "url": open_url,
                "style": "primary",
            }],
        })
    return {"text": title, "blocks": blocks}


def build_ticket_discord_payload(
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]],
    body_preview: Optional[str],
    open_url: Optional[str],
) -> Dict[str, Any]:
    title = _ticket_summary(event, ticket)
    color = (
        0xEF4444 if (ticket.get("priority") or "").lower() in ("high", "urgent")
        else 0xF59E0B if event == "new_ticket"
        else 0x10B981
    )
    fields = [
        {"name": "From", "value": ticket.get("user_email") or "—", "inline": True},
        {"name": "Status", "value": (ticket.get("status") or "open").replace("_", " "), "inline": True},
    ]
    if actor and event == "new_message":
        fields.append({
            "name": "Reply by",
            "value": f"{actor.get('email') or '—'} ({(actor.get('role') or 'user').upper()})",
            "inline": True,
        })
    embed: Dict[str, Any] = {"title": title, "color": color, "fields": fields}
    if body_preview:
        embed["description"] = _truncate(body_preview, 1500)
    if open_url:
        embed["url"] = open_url
    return {"embeds": [embed]}


def build_ticket_teams_payload(
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]],
    body_preview: Optional[str],
    open_url: Optional[str],
) -> Dict[str, Any]:
    """Legacy Office 365 Connector MessageCard."""
    title = _ticket_summary(event, ticket)
    facts = [
        {"name": "From", "value": ticket.get("user_email") or "—"},
        {"name": "Status", "value": (ticket.get("status") or "open").replace("_", " ")},
    ]
    if actor and event == "new_message":
        facts.append({
            "name": "Reply by",
            "value": f"{actor.get('email') or '—'} ({(actor.get('role') or 'user').upper()})",
        })
    color = (
        "EF4444" if (ticket.get("priority") or "").lower() in ("high", "urgent")
        else "F59E0B" if event == "new_ticket"
        else "10B981"
    )
    card: Dict[str, Any] = {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "summary": title,
        "themeColor": color,
        "title": title,
        "sections": [{"facts": facts}],
    }
    if body_preview:
        card["text"] = _truncate(body_preview, 1500)
    if open_url:
        card["potentialAction"] = [{
            "@type": "OpenUri",
            "name": "Open ticket",
            "targets": [{"os": "default", "uri": open_url}],
        }]
    return card


def build_ticket_teams_workflow_payload(
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]],
    body_preview: Optional[str],
    open_url: Optional[str],
) -> Dict[str, Any]:
    """Adaptive Card payload for new Teams Workflows."""
    title = _ticket_summary(event, ticket)
    facts = [
        {"title": "From", "value": ticket.get("user_email") or "—"},
        {"title": "Status", "value": (ticket.get("status") or "open").replace("_", " ")},
    ]
    if actor and event == "new_message":
        facts.append({
            "title": "Reply by",
            "value": f"{actor.get('email') or '—'} ({(actor.get('role') or 'user').upper()})",
        })
    color = (
        "Attention" if (ticket.get("priority") or "").lower() in ("high", "urgent")
        else "Warning" if event == "new_ticket"
        else "Good"
    )
    body = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder", "color": color, "text": title, "wrap": True},
        {"type": "FactSet", "facts": facts},
    ]
    if body_preview:
        body.append({
            "type": "TextBlock",
            "wrap": True,
            "isSubtle": True,
            "text": _truncate(body_preview, 1500),
        })
    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
    }
    if open_url:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open ticket", "url": open_url}]
    return {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": card,
        }],
    }


def build_ticket_generic_payload(
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]],
    body_preview: Optional[str],
    open_url: Optional[str],
) -> Dict[str, Any]:
    return {
        "platform": "greenlight",
        "kind": "support_ticket",
        "event": event,
        "ticket": {
            "id": ticket.get("id"),
            "subject": ticket.get("subject"),
            "priority": ticket.get("priority"),
            "status": ticket.get("status"),
            "user_email": ticket.get("user_email"),
        },
        "actor": ({"email": actor.get("email"), "role": actor.get("role")} if actor else None),
        "body_preview": body_preview and _truncate(body_preview, 1500),
        "open_url": open_url,
    }


async def post_ticket_alert(
    webhook_url: str,
    event: str,
    ticket: Dict[str, Any],
    actor: Optional[Dict[str, Any]] = None,
    body_preview: Optional[str] = None,
) -> bool:
    """Fire-and-forget notification for a Customer Service ticket event.

    `event` is one of: "new_ticket", "new_message", "status_change".
    `actor` is the user who caused the event (the ticket creator for new_ticket,
    the comment author for new_message). Routes through the same provider
    detection as the project stuck-case notifier so a single webhook URL works
    for both surfaces.
    """
    if not webhook_url or not ticket:
        return False
    provider = detect_provider(webhook_url)
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    open_url = (
        f"{base}/support/tickets/{ticket.get('id')}"
        if base and ticket.get("id")
        else None
    )
    if provider == "slack":
        payload = build_ticket_slack_payload(event, ticket, actor, body_preview, open_url)
    elif provider == "discord":
        payload = build_ticket_discord_payload(event, ticket, actor, body_preview, open_url)
    elif provider == "teams":
        payload = build_ticket_teams_payload(event, ticket, actor, body_preview, open_url)
    elif provider == "teams_workflow":
        payload = build_ticket_teams_workflow_payload(event, ticket, actor, body_preview, open_url)
    else:
        payload = build_ticket_generic_payload(event, ticket, actor, body_preview, open_url)
    return await _post_payload(webhook_url, payload, f"ticket:{provider}")


async def post_stuck_alert(
    webhook_url: str,
    project: Dict[str, Any],
    execution_id: str,
    stuck_cases: List[Dict[str, Any]],
    total_failures: int,
    threshold: int,
    mentions: Optional[str] = None,
) -> bool:
    """POST a stuck-cases alert to Slack/Discord/generic webhook. Returns True on 2xx.

    mentions: optional string (e.g. "<@U123> <!channel>" for Slack, or
    "<@&role_id>" for Discord) prepended to the message so the right team is
    pinged based on priority / tag routing rules.
    """
    if not webhook_url or not stuck_cases:
        return False
    provider = detect_provider(webhook_url)
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    open_url = (
        f"{base}/projects/{project.get('id')}/executions/{execution_id}"
        if base and project.get("id") and execution_id
        else None
    )
    if provider == "slack":
        payload = build_slack_payload(
            project, execution_id, stuck_cases, total_failures, threshold, open_url, mentions
        )
    elif provider == "discord":
        payload = build_discord_payload(
            project, execution_id, stuck_cases, total_failures, threshold, open_url, mentions
        )
    elif provider == "teams":
        payload = build_teams_payload(
            project, execution_id, stuck_cases, total_failures, threshold, open_url, mentions
        )
    elif provider == "teams_workflow":
        payload = build_teams_workflow_payload(
            project, execution_id, stuck_cases, total_failures, threshold, open_url, mentions
        )
    else:
        payload = build_generic_payload(
            project, execution_id, stuck_cases, total_failures, threshold, open_url
        )
        if mentions:
            payload["mentions"] = mentions
    try:
        async with httpx.AsyncClient(timeout=10.0) as cx:
            r = await cx.post(webhook_url, json=payload)
            ok = 200 <= r.status_code < 300
            if not ok:
                logger.warning(
                    "Notification webhook failed (%s): %s — %s",
                    provider, r.status_code, _truncate(r.text or "", 200),
                )
            return ok
    except Exception as e:
        logger.warning("Notification webhook exception (%s): %s", provider, e)
        return False


async def post_routed_email_alert(
    db,
    project: Dict[str, Any],
    execution_id: str,
    matched_cases: List[Dict[str, Any]],
    emails: List[str],
) -> bool:
    """Send a targeted email digest listing only the stuck cases that matched
    a routing rule pointing at these recipients. Uses Resend via digest_service.
    """
    if not emails or not matched_cases:
        return False
    try:
        from digest_service import send_digest_email
    except Exception:
        return False
    proj_name = project.get("name") or "Project"
    subject = f"[Greenlight] {len(matched_cases)} critical stuck case(s) — {proj_name}"
    rows = []
    for c in matched_cases[:25]:
        name = _truncate(c.get("case_name") or "case", 100)
        err = _truncate(c.get("error") or "", 180)
        prio = (c.get("priority") or "").upper()
        tags = ", ".join(c.get("tags") or [])
        rows.append(
            f"<tr><td style='padding:6px 10px;border-bottom:1px solid #eee;"
            f"font-family:monospace'>{prio}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee'>{name}"
            f"<div style='font-size:11px;color:#666'>{tags}</div></td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;"
            f"font-family:monospace;color:#b91c1c'>{err}</td></tr>"
        )
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    open_url = f"{base}/projects/{project.get('id')}/executions/{execution_id}" if base else ""
    html = (
        f"<h2 style='font-family:system-ui'>Greenlight: {len(matched_cases)} stuck case(s) matched your routing rules</h2>"
        f"<p style='font-family:system-ui'>Project: <b>{proj_name}</b></p>"
        f"<table style='border-collapse:collapse;font-size:13px;"
        f"font-family:system-ui'>{''.join(rows)}</table>"
        + (f"<p><a href='{open_url}'>Open execution</a></p>" if open_url else "")
    )
    text_lines = [f"Greenlight: {len(matched_cases)} stuck case(s) on {proj_name}"]
    for c in matched_cases[:25]:
        text_lines.append(
            f"- [{(c.get('priority') or '').upper()}] {c.get('case_name')} "
            f"— {_truncate(c.get('error') or '', 180)}"
        )
    if open_url:
        text_lines.append(open_url)
    ok, _ = await send_digest_email(db, emails, subject, html, "\n".join(text_lines))
    return bool(ok)


# P1 — Execution summary notification
# Unlike the stuck-case threshold alert (which fires mid-run when
# enough failures accumulate), this produces a single summary message
# AFTER an execution finishes. Useful for CI pipelines and "fire and
# forget" PR-triggered runs where a definitive pass/fail is the signal.

def build_execution_summary_slack_payload(
    execution: Dict[str, Any],
    project: Dict[str, Any],
    open_url: Optional[str] = None,
) -> Dict[str, Any]:
    total = int(execution.get("total_cases") or 0)
    passed = int(execution.get("passed") or 0)
    failed = int(execution.get("failed") or 0)
    skipped = int(execution.get("skipped") or 0)
    plan_name = execution.get("plan_name") or "Test Run"
    project_name = project.get("name") or "Project"

    if failed == 0:
        header = f"✅ Greenlight: {plan_name} passed on {project_name}"
        badge = "PASSED"
    else:
        header = f"❌ Greenlight: {plan_name} failed on {project_name}"
        badge = "FAILED"

    lines = []
    lines.append(header)
    lines.append(
        f"*{passed} passed* · *{failed} failed*"
        + (f" · {skipped} skipped" if skipped else "")
        + (f" of {total} total" if total else "")
    )
    if open_url:
        lines.append(f"<{open_url}|Open execution detail>")
    return {"text": "\n".join(lines)}


async def post_execution_summary_alert(
    webhook_url: str,
    execution: Dict[str, Any],
    project: Dict[str, Any],
) -> bool:
    """POST a pass/fail summary to Slack/Discord/Teams after an execution finishes."""
    if not webhook_url:
        return False
    provider = detect_provider(webhook_url)
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    open_url = (
        f"{base}/projects/{project.get('id')}/executions/{execution.get('id')}"
        if base and project.get("id") and execution.get("id")
        else None
    )

    if provider == "slack":
        payload = build_execution_summary_slack_payload(execution, project, open_url)
    elif provider == "discord":
        total = int(execution.get("total_cases") or 0)
        passed_n = int(execution.get("passed") or 0)
        failed_n = int(execution.get("failed") or 0)
        if failed_n == 0:
            color = 0x10B981
            title = f"✅ Greenlight: {execution.get('plan_name') or 'Test Run'} passed on {project.get('name')}"
        else:
            color = 0xEF4444
            title = f"❌ Greenlight: {execution.get('plan_name') or 'Test Run'} failed on {project.get('name')}"
        embed = {
            "title": title,
            "description": f"**{passed_n} passed** · **{failed_n} failed** of {total}",
            "color": color,
        }
        if open_url:
            embed["url"] = open_url
        payload = {"embeds": [embed]}
    elif provider == "teams":
        total = int(execution.get("total_cases") or 0)
        passed_n = int(execution.get("passed") or 0)
        failed_n = int(execution.get("failed") or 0)
        if failed_n == 0:
            color = "10B981"
            title = f"✅ Greenlight: {execution.get('plan_name') or 'Test Run'} passed on {project.get('name')}"
        else:
            color = "EF4444"
            title = f"❌ Greenlight: {execution.get('plan_name') or 'Test Run'} failed on {project.get('name')}"
        card: Dict[str, Any] = {
            "@type": "MessageCard",
            "@context": "https://schema.org/extensions",
            "summary": title,
            "themeColor": color,
            "title": title,
            "text": f"**{passed_n} passed** · **{failed_n} failed** of {total}",
        }
        if open_url:
            card["potentialAction"] = [{
                "@type": "OpenUri",
                "name": "Open execution",
                "targets": [{"os": "default", "uri": open_url}],
            }]
        payload = card
    else:
        payload = {
            "event": "execution_finished",
            "execution_id": execution.get("id"),
            "project_id": project.get("id"),
            "project_name": project.get("name"),
            "plan_name": execution.get("plan_name"),
            "status": execution.get("status"),
            "passed": execution.get("passed"),
            "failed": execution.get("failed"),
            "total": execution.get("total_cases"),
            "open_url": open_url,
        }

    return await _post_payload(webhook_url, payload, f"exec_summary:{provider}")
