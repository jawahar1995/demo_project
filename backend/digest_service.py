"""Daily/weekly digest emails.

Computes a summary per project (or a global rollup) and sends an HTML email
to a recipient list through the deployment email provider. Provider
credentials are read from deployment configuration, with stored settings kept
as a fallback for older installations.
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_FROM = "Greenlight <noreply@greenlightyourapp.com>"

# ---------- Settings access ----------
async def get_email_settings(db) -> Dict[str, Any]:
    """Return {resend_api_key, digest_from_email}. Missing fields -> empty/default."""
    s = await db.settings.find_one({"id": "global"}, {"_id": 0}) or {}
    stored_key = (s.get("resend_api_key") or "").strip()
    env_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    return {
        "resend_api_key": stored_key or env_key,
        "resend_key_source": "settings" if stored_key else ("env" if env_key else "none"),
        "digest_from_email": (s.get("digest_from_email") or DEFAULT_FROM).strip(),
        "digest_global_enabled": bool(s.get("digest_global_enabled")),
        "digest_global_frequency": s.get("digest_global_frequency") or "weekly",
        "digest_global_recipients": s.get("digest_global_recipients") or "",
    }


# ---------- Recipient parsing ----------
def parse_recipients(raw: str) -> List[str]:
    if not raw:
        return []
    parts = [p.strip() for p in raw.replace(";", ",").replace("\n", ",").split(",")]
    return [p for p in parts if "@" in p]


# ---------- Digest computation ----------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso_to_dt(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


async def compute_project_digest(db, project: Dict[str, Any], period: str) -> Dict[str, Any]:
    """Aggregate digest data for one project covering the last `period` window.

    period: "daily" → 1d window; anything else → 7d window.
    """
    days = 1 if period == "daily" else 7
    since = _now() - timedelta(days=days)
    since_iso = since.isoformat()

    execs = await db.executions.find(
        {"project_id": project["id"], "started_at": {"$gte": since_iso}},
        {"_id": 0},
    ).sort("started_at", 1).to_list(1000)

    exec_ids = [e["id"] for e in execs]
    runs: List[Dict[str, Any]] = []
    if exec_ids:
        runs = await db.case_runs.find(
            {"execution_id": {"$in": exec_ids}}, {"_id": 0}
        ).to_list(50000)

    total_runs_passed = sum(1 for r in runs if r.get("status") == "passed")
    total_runs_failed = sum(1 for r in runs if r.get("status") == "failed")
    total_run_count = total_runs_passed + total_runs_failed
    pass_rate = (
        round(100 * total_runs_passed / total_run_count) if total_run_count else 0
    )

    # Pass-rate trend by execution
    timeline = [
        {
            "started_at": e.get("started_at"),
            "passed": e.get("passed", 0),
            "failed": e.get("failed", 0),
            "status": e.get("status"),
        }
        for e in execs
    ]

    # Stuck modules: count runs that ended failed AND not self_healed, group by module_name
    stuck_by_module: Dict[str, int] = {}
    for r in runs:
        if r.get("status") == "failed" and not r.get("self_healed"):
            mod = r.get("module_name") or "Unknown"
            stuck_by_module[mod] = stuck_by_module.get(mod, 0) + 1
    top_stuck_modules = sorted(
        ({"module_name": k, "stuck": v} for k, v in stuck_by_module.items()),
        key=lambda x: x["stuck"],
        reverse=True,
    )[:5]

    # Stuck cases (top 5)
    stuck_by_case: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        if r.get("status") == "failed" and not r.get("self_healed"):
            cid = r.get("case_id")
            if not cid:
                continue
            d = stuck_by_case.setdefault(
                cid,
                {
                    "case_id": cid,
                    "case_name": r.get("case_name") or cid,
                    "module_name": r.get("module_name") or "",
                    "count": 0,
                },
            )
            d["count"] += 1
    top_stuck_cases = sorted(
        stuck_by_case.values(), key=lambda x: x["count"], reverse=True
    )[:5]

    # Self-heal recovery
    auto_recovered = sum(1 for r in runs if r.get("self_healed") is True)
    minutes_saved = 15 * auto_recovered
    recovery_rate = 0
    denom = auto_recovered + sum(
        1 for r in runs if r.get("status") == "failed" and not r.get("self_healed")
    )
    if denom > 0:
        recovery_rate = round(100 * auto_recovered / denom)

    # Slowest cases (avg duration finished_at - started_at)
    durations: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        if r.get("status") not in ("passed", "failed"):
            continue
        s_dt = _iso_to_dt(r.get("started_at"))
        f_dt = _iso_to_dt(r.get("finished_at"))
        if not s_dt or not f_dt:
            continue
        sec = max(0.0, (f_dt - s_dt).total_seconds())
        d = durations.setdefault(
            r["case_id"],
            {
                "case_id": r["case_id"],
                "case_name": r.get("case_name") or r["case_id"],
                "samples": 0,
                "total_seconds": 0.0,
            },
        )
        d["samples"] += 1
        d["total_seconds"] += sec
    slowest = []
    for d in durations.values():
        if d["samples"] == 0:
            continue
        slowest.append({
            "case_id": d["case_id"],
            "case_name": d["case_name"],
            "avg_seconds": round(d["total_seconds"] / d["samples"], 1),
            "samples": d["samples"],
        })
    slowest.sort(key=lambda x: x["avg_seconds"], reverse=True)
    slowest = slowest[:5]

    # Regressions = cases that PASSED in a prior window but FAILED in this window
    prior_since = (since - timedelta(days=days)).isoformat()
    prior_execs = await db.executions.find(
        {
            "project_id": project["id"],
            "started_at": {"$gte": prior_since, "$lt": since_iso},
        },
        {"_id": 0, "id": 1},
    ).to_list(1000)
    prior_ids = [e["id"] for e in prior_execs]
    prior_passed_cases: set = set()
    if prior_ids:
        async for r in db.case_runs.find(
            {"execution_id": {"$in": prior_ids}, "status": "passed"},
            {"_id": 0, "case_id": 1},
        ):
            prior_passed_cases.add(r["case_id"])
    regressions: List[Dict[str, Any]] = []
    seen_regr: set = set()
    for r in runs:
        if (
            r.get("status") == "failed"
            and r.get("case_id") in prior_passed_cases
            and r["case_id"] not in seen_regr
        ):
            seen_regr.add(r["case_id"])
            regressions.append({
                "case_id": r["case_id"],
                "case_name": r.get("case_name") or r["case_id"],
                "module_name": r.get("module_name") or "",
            })
    regressions = regressions[:10]

    # ---- Failure verdict breakdown (powers the "Product Health" block) ----
    # Classify each FAILED case_run using the same taxonomy as FailureClusters.jsx
    # so the weekly email summarises: "12 Product issues, 3 Test bugs, 5 Flaky".
    from exports_service import _classify_failure
    verdict_buckets: Dict[str, int] = {}
    verdict_examples: Dict[str, List[Dict[str, Any]]] = {}
    for r in runs:
        if r.get("status") != "failed":
            continue
        failed_step = next(
            (s for s in (r.get("step_results") or []) if s.get("status") == "failed"),
            None,
        ) or {}
        verdict = _classify_failure(
            failed_step.get("error", ""), failed_step.get("action", "")
        )
        key = verdict["verdict"]
        verdict_buckets[key] = verdict_buckets.get(key, 0) + 1
        if len(verdict_examples.setdefault(key, [])) < 3:
            verdict_examples[key].append({
                "case_id": r.get("case_id"),
                "case_name": r.get("case_name") or r.get("case_id"),
                "module_name": r.get("module_name") or "",
                "label": verdict["label"],
                "execution_id": r.get("execution_id"),
                "error_excerpt": (failed_step.get("error", "") or "")[:120],
            })
    verdict_breakdown = [
        {"verdict": k, "count": v, "examples": verdict_examples.get(k, [])}
        for k, v in sorted(verdict_buckets.items(), key=lambda kv: -kv[1])
    ]

    return {
        "project_id": project["id"],
        "project_name": project.get("name", "Project"),
        "project_url": project.get("url", ""),
        "period": period,
        "window_days": days,
        "executions_count": len(execs),
        "case_runs_count": total_run_count,
        "pass_rate": pass_rate,
        "passed": total_runs_passed,
        "failed": total_runs_failed,
        "timeline": timeline,
        "top_stuck_modules": top_stuck_modules,
        "top_stuck_cases": top_stuck_cases,
        "auto_recovered": auto_recovered,
        "recovery_rate": recovery_rate,
        "manual_minutes_saved": minutes_saved,
        "slowest_cases": slowest,
        "regressions": regressions,
        "verdict_breakdown": verdict_breakdown,
    }


# ---------- HTML rendering ----------
_BASE_STYLE = (
    "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
    "color:#111827;background:#FFFFFF;"
)
_TABLE_STYLE = "width:100%;border-collapse:collapse;font-size:13px;"
_TH_STYLE = (
    "text-align:left;font-size:10px;letter-spacing:0.15em;text-transform:uppercase;"
    "color:#6B7280;padding:6px 8px;border-bottom:1px solid #E5E7EB;font-weight:600;"
)
_TD_STYLE = "padding:8px;border-bottom:1px solid #F3F4F6;font-size:13px;"
_PILL = (
    "display:inline-block;padding:2px 8px;font-size:10px;letter-spacing:0.15em;"
    "text-transform:uppercase;font-weight:600;border-radius:9999px;"
)


def _stat_card(label: str, value: str, color: str = "#111827") -> str:
    return (
        f'<td valign="top" style="padding:0 8px 16px 0;">'
        f'<div style="border:1px solid #E5E7EB;padding:14px 16px;">'
        f'<div style="font-size:10px;letter-spacing:0.25em;text-transform:uppercase;color:#6B7280;">{escape(label)}</div>'
        f'<div style="font-size:30px;font-weight:900;line-height:1;color:{color};margin-top:6px;">{escape(value)}</div>'
        f"</div></td>"
    )


def render_project_digest_html(d: Dict[str, Any], open_url: Optional[str] = None) -> str:
    period_label = "Daily" if d.get("period") == "daily" else "Weekly"
    pass_color = "#10B981" if d.get("pass_rate", 0) >= 80 else (
        "#F59E0B" if d.get("pass_rate", 0) >= 50 else "#EF4444"
    )

    def _stuck_modules_html() -> str:
        rows = d.get("top_stuck_modules") or []
        if not rows:
            return '<div style="font-family:monospace;font-size:12px;color:#9CA3AF;">No stuck modules in this window.</div>'
        body = "".join(
            f'<tr><td style="{_TD_STYLE}">{escape(r["module_name"])}</td>'
            f'<td style="{_TD_STYLE};text-align:right;font-weight:700;color:#EF4444;">{r["stuck"]}</td></tr>'
            for r in rows
        )
        return (
            f'<table style="{_TABLE_STYLE}">'
            f'<tr><th style="{_TH_STYLE}">Module</th><th style="{_TH_STYLE};text-align:right;">Stuck</th></tr>'
            f"{body}</table>"
        )

    def _stuck_cases_html() -> str:
        rows = d.get("top_stuck_cases") or []
        if not rows:
            return '<div style="font-family:monospace;font-size:12px;color:#9CA3AF;">No stuck cases.</div>'
        body = "".join(
            f'<tr><td style="{_TD_STYLE}">{escape(r["case_name"])}'
            f'<div style="font-family:monospace;font-size:11px;color:#9CA3AF;">{escape(r.get("module_name",""))}</div></td>'
            f'<td style="{_TD_STYLE};text-align:right;font-weight:700;">×{r["count"]}</td></tr>'
            for r in rows
        )
        return (
            f'<table style="{_TABLE_STYLE}">'
            f'<tr><th style="{_TH_STYLE}">Case</th><th style="{_TH_STYLE};text-align:right;">Failures</th></tr>'
            f"{body}</table>"
        )

    def _slowest_html() -> str:
        rows = d.get("slowest_cases") or []
        if not rows:
            return '<div style="font-family:monospace;font-size:12px;color:#9CA3AF;">No timing samples.</div>'
        body = "".join(
            f'<tr><td style="{_TD_STYLE}">{escape(r["case_name"])}</td>'
            f'<td style="{_TD_STYLE};text-align:right;font-family:monospace;">{r["avg_seconds"]:.1f}s</td>'
            f'<td style="{_TD_STYLE};text-align:right;color:#9CA3AF;">×{r["samples"]}</td></tr>'
            for r in rows
        )
        return (
            f'<table style="{_TABLE_STYLE}">'
            f'<tr><th style="{_TH_STYLE}">Case</th><th style="{_TH_STYLE};text-align:right;">Avg</th>'
            f'<th style="{_TH_STYLE};text-align:right;">Runs</th></tr>'
            f"{body}</table>"
        )

    def _regressions_html() -> str:
        rows = d.get("regressions") or []
        if not rows:
            return f'<div style="{_PILL}background:#ECFDF5;color:#065F46;">No new regressions</div>'
        body = "".join(
            f'<tr><td style="{_TD_STYLE}">{escape(r["case_name"])}'
            f'<div style="font-family:monospace;font-size:11px;color:#9CA3AF;">{escape(r.get("module_name",""))}</div></td></tr>'
            for r in rows
        )
        return (
            f'<table style="{_TABLE_STYLE}">'
            f'<tr><th style="{_TH_STYLE}">Newly failing case</th></tr>'
            f"{body}</table>"
        )

    def _verdict_html() -> str:
        """Product-health block: 'Product issue: 12 · Test bug: 3 · Flaky: 5'."""
        rows = d.get("verdict_breakdown") or []
        if not rows:
            return (
                '<div style="font-size:12px;color:#9CA3AF;'
                'font-family:monospace;">No failures in this window — nice.</div>'
            )
        verdict_color = {
            "Product issue": "#DC2626",
            "Test bug": "#2563EB",
            "Likely flaky": "#D97706",
            "Config issue": "#7C3AED",
            "Unknown": "#6B7280",
        }
        pills = []
        for v in rows:
            c = verdict_color.get(v["verdict"], "#6B7280")
            pills.append(
                f'<span style="{_PILL}background:{c}22;color:{c};'
                f'border:1px solid {c}55;margin-right:6px;margin-bottom:6px;">'
                f'{escape(v["verdict"])} · {v["count"]}</span>'
            )
        # Example links
        example_rows = []
        for v in rows[:4]:
            label_color = verdict_color.get(v["verdict"], "#6B7280")
            for ex in (v.get("examples") or [])[:3]:
                url = (
                    f"{escape(open_url)}/projects/{escape(d.get('project_id',''))}"
                    f"/executions/{escape(ex.get('execution_id',''))}"
                    if open_url else ""
                )
                label_name = escape(ex.get("case_name", ""))
                if url:
                    label_name = f'<a href="{url}" style="color:#2563EB;text-decoration:none;">{label_name}</a>'
                example_rows.append(
                    f'<tr><td style="{_TD_STYLE}width:140px;">'
                    f'<span style="color:{label_color};font-weight:600;font-size:11px;">'
                    f'{escape(v["verdict"])}</span></td>'
                    f'<td style="{_TD_STYLE}">{label_name}'
                    f'<div style="font-size:11px;color:#6B7280;">'
                    f'{escape(ex.get("label", ""))} · {escape(ex.get("module_name", ""))}'
                    f'</div></td></tr>'
                )
        body = (
            f'<div style="margin-bottom:12px;">{"".join(pills)}</div>'
            + (
                f'<table style="{_TABLE_STYLE}">{"".join(example_rows)}</table>'
                if example_rows else ""
            )
        )
        return body

    open_btn = (
        f'<a href="{escape(open_url)}" style="display:inline-block;background:#2563EB;color:#FFFFFF;'
        f'text-decoration:none;padding:10px 18px;font-weight:700;font-size:13px;'
        f'letter-spacing:0.05em;text-transform:uppercase;">Open dashboard</a>'
        if open_url else ""
    )

    return f"""<!DOCTYPE html>
<html><body style="{_BASE_STYLE}margin:0;padding:0;">
<table align="center" width="640" cellpadding="0" cellspacing="0" style="margin:24px auto;border:1px solid #E5E7EB;">
  <tr><td style="padding:24px;border-bottom:1px solid #E5E7EB;">
    <div style="font-size:10px;letter-spacing:0.25em;text-transform:uppercase;color:#6B7280;">Greenlight · {escape(period_label)}</div>
    <h1 style="font-size:26px;font-weight:900;letter-spacing:-0.02em;margin:6px 0 0 0;color:#111827;">{escape(d.get('project_name','Project'))}</h1>
    <div style="font-family:monospace;font-size:12px;color:#6B7280;margin-top:4px;">last {d.get('window_days')}d · {d.get('executions_count',0)} runs · {d.get('case_runs_count',0)} cases</div>
  </td></tr>

  <tr><td style="padding:20px 24px 8px 24px;">
    <table cellpadding="0" cellspacing="0" style="width:100%;">
      <tr>
        {_stat_card('Pass rate', f"{d.get('pass_rate',0)}%", pass_color)}
        {_stat_card('Auto-recovered', str(d.get('auto_recovered',0)), '#10B981')}
        {_stat_card('Hours saved', f"{(d.get('manual_minutes_saved',0)/60):.1f}h", '#2563EB')}
        {_stat_card('Recovery rate', f"{d.get('recovery_rate',0)}%", '#111827')}
      </tr>
    </table>
  </td></tr>

  <tr><td style="padding:8px 24px;">
    <h3 style="font-size:14px;letter-spacing:0.02em;margin:16px 0 8px 0;">Product health — failure breakdown</h3>
    {_verdict_html()}
  </td></tr>

  <tr><td style="padding:8px 24px;">
    <h3 style="font-size:14px;letter-spacing:0.02em;margin:16px 0 8px 0;">Top stuck modules</h3>
    {_stuck_modules_html()}
  </td></tr>

  <tr><td style="padding:8px 24px;">
    <h3 style="font-size:14px;letter-spacing:0.02em;margin:16px 0 8px 0;">Top stuck cases</h3>
    {_stuck_cases_html()}
  </td></tr>

  <tr><td style="padding:8px 24px;">
    <h3 style="font-size:14px;letter-spacing:0.02em;margin:16px 0 8px 0;">Slowest cases</h3>
    {_slowest_html()}
  </td></tr>

  <tr><td style="padding:8px 24px;">
    <h3 style="font-size:14px;letter-spacing:0.02em;margin:16px 0 8px 0;">Regressions since last digest</h3>
    {_regressions_html()}
  </td></tr>

  <tr><td style="padding:24px;border-top:1px solid #E5E7EB;">{open_btn}</td></tr>
  <tr><td style="padding:14px 24px;background:#F9FAFB;color:#9CA3AF;font-size:11px;font-family:monospace;">
    You're getting this because email digests are enabled on this project. Update preferences in project settings → Notifications.
  </td></tr>
  <tr><td style="padding:10px 24px 14px;background:#F9FAFB;color:#9CA3AF;font-size:11px;font-family:sans-serif;text-align:center;border-top:1px solid #E5E7EB;">
    Powered by <b style="color:#059669;">Greenlight</b> · AI QA Platform
  </td></tr>
</table>
</body></html>"""


def render_project_digest_text(d: Dict[str, Any]) -> str:
    period_label = "Daily" if d.get("period") == "daily" else "Weekly"
    lines = [
        f"Greenlight — {period_label} digest",
        f"Project: {d.get('project_name','')}",
        f"Window: last {d.get('window_days')}d · {d.get('executions_count',0)} runs · {d.get('case_runs_count',0)} cases",
        "",
        f"Pass rate: {d.get('pass_rate',0)}%",
        f"Auto-recovered: {d.get('auto_recovered',0)}",
        f"Manual hours saved: {(d.get('manual_minutes_saved',0)/60):.1f}h",
        f"Recovery rate: {d.get('recovery_rate',0)}%",
        "",
        "Product health — failure breakdown:",
    ]
    vb = d.get("verdict_breakdown") or []
    if vb:
        lines.append(
            "  " + " · ".join(f"{v['verdict']}: {v['count']}" for v in vb)
        )
    else:
        lines.append("  No failures in this window.")
    lines.append("")
    lines.append("Top stuck modules:")
    for r in d.get("top_stuck_modules") or []:
        lines.append(f"  - {r['module_name']}: {r['stuck']}")
    lines.append("")
    lines.append("Top stuck cases:")
    for r in d.get("top_stuck_cases") or []:
        lines.append(f"  - {r['case_name']} ({r.get('module_name','')}) ×{r['count']}")
    lines.append("")
    lines.append("Slowest cases:")
    for r in d.get("slowest_cases") or []:
        lines.append(f"  - {r['case_name']}: {r['avg_seconds']:.1f}s avg ({r['samples']} runs)")
    lines.append("")
    lines.append("Regressions:")
    for r in d.get("regressions") or []:
        lines.append(f"  - {r['case_name']} ({r.get('module_name','')})")
    if not (d.get("regressions") or []):
        lines.append("  (none)")
    return "\n".join(lines)


# ---------- Send via Resend ----------
async def send_digest_email(
    db,
    to_addrs: List[str],
    subject: str,
    html: str,
    text: str,
    from_email: Optional[str] = None,
) -> Tuple[bool, Optional[str]]:
    """Send via Resend. Returns (ok, message). Does NOT raise."""
    if not to_addrs:
        return False, "No recipients"
    cfg = await get_email_settings(db)
    api_key = cfg["resend_api_key"]
    if not api_key:
        return False, "Email provider is not configured for this deployment"

    try:
        import resend  # type: ignore
        resend.api_key = api_key
        params = {
            "from": (from_email or cfg["digest_from_email"] or DEFAULT_FROM).strip(),
            "to": to_addrs,
            "subject": subject,
            "html": html,
            "text": text,
        }
        result = await asyncio.to_thread(resend.Emails.send, params)
        msg_id = (result or {}).get("id") if isinstance(result, dict) else None
        logger.info("Resend send ok: %s recipients=%s", msg_id, to_addrs)
        return True, msg_id
    except Exception as e:
        logger.warning("Resend send failed: %s", e)
        return False, str(e)[:300]


def _open_url_for_project(project_id: str) -> Optional[str]:
    import os
    base = os.environ.get("FRONTEND_PUBLIC_URL", "").rstrip("/")
    if not base or not project_id:
        return None
    return f"{base}/projects/{project_id}"


async def send_project_digest_now(db, project: Dict[str, Any], period: str) -> Dict[str, Any]:
    """Compute + render + send a digest for one project. Returns status dict."""
    recipients = parse_recipients(project.get("digest_recipients") or "")
    if not recipients:
        return {"ok": False, "reason": "No recipients configured for this project"}
    data = await compute_project_digest(db, project, period)
    period_label = "Daily" if period == "daily" else "Weekly"
    subject = f"[Greenlight] {period_label} digest — {data['project_name']} · {data['pass_rate']}% pass"
    html = render_project_digest_html(data, _open_url_for_project(project["id"]))
    text = render_project_digest_text(data)
    ok, message = await send_digest_email(db, recipients, subject, html, text)
    if ok:
        await db.projects.update_one(
            {"id": project["id"]},
            {"$set": {"last_digest_sent_at": _now().isoformat(), "last_digest_message_id": message}},
        )
    return {"ok": ok, "recipients": recipients, "subject": subject, "message": message}


async def send_global_digest_now(db, period: str) -> Dict[str, Any]:
    """Aggregate stats across all projects and send a single rollup."""
    cfg = await get_email_settings(db)
    recipients = parse_recipients(cfg["digest_global_recipients"])
    if not recipients:
        return {"ok": False, "reason": "No global recipients configured"}
    projects = await db.projects.find({}, {"_id": 0}).to_list(1000)
    rollup_projects = []
    for p in projects:
        d = await compute_project_digest(db, p, period)
        rollup_projects.append(d)
    rollup_projects.sort(key=lambda x: x["pass_rate"])  # worst first
    period_label = "Daily" if period == "daily" else "Weekly"
    overall_runs = sum(p["case_runs_count"] for p in rollup_projects)
    overall_passed = sum(p["passed"] for p in rollup_projects)
    overall_pass_rate = round(100 * overall_passed / overall_runs) if overall_runs else 0
    subject = f"[Greenlight] {period_label} rollup — {len(rollup_projects)} projects · {overall_pass_rate}% pass"
    html = _render_global_html(rollup_projects, period, overall_pass_rate)
    text = _render_global_text(rollup_projects, period, overall_pass_rate)
    ok, message = await send_digest_email(db, recipients, subject, html, text)
    if ok:
        await db.settings.update_one(
            {"id": "global"},
            {"$set": {"last_global_digest_at": _now().isoformat()}},
            upsert=True,
        )
    return {"ok": ok, "recipients": recipients, "subject": subject, "message": message,
            "projects_count": len(rollup_projects)}


def _render_global_html(projects: List[Dict[str, Any]], period: str, overall_pass: int) -> str:
    period_label = "Daily" if period == "daily" else "Weekly"
    rows = "".join(
        f'<tr>'
        f'<td style="{_TD_STYLE}">{escape(p["project_name"])}</td>'
        f'<td style="{_TD_STYLE};text-align:right;font-family:monospace;">{p["executions_count"]}</td>'
        f'<td style="{_TD_STYLE};text-align:right;font-weight:700;color:'
        f'{"#10B981" if p["pass_rate"]>=80 else ("#F59E0B" if p["pass_rate"]>=50 else "#EF4444")};">'
        f'{p["pass_rate"]}%</td>'
        f'<td style="{_TD_STYLE};text-align:right;font-family:monospace;color:#EF4444;">{p["failed"]}</td>'
        f'<td style="{_TD_STYLE};text-align:right;font-family:monospace;color:#10B981;">{p["auto_recovered"]}</td>'
        f"</tr>"
        for p in projects
    ) or f'<tr><td colspan="5" style="{_TD_STYLE};color:#9CA3AF;">No projects</td></tr>'
    return f"""<!DOCTYPE html>
<html><body style="{_BASE_STYLE}margin:0;padding:0;">
<table align="center" width="720" cellpadding="0" cellspacing="0" style="margin:24px auto;border:1px solid #E5E7EB;">
  <tr><td style="padding:24px;border-bottom:1px solid #E5E7EB;">
    <div style="font-size:10px;letter-spacing:0.25em;text-transform:uppercase;color:#6B7280;">Greenlight · {period_label} rollup</div>
    <h1 style="font-size:26px;font-weight:900;letter-spacing:-0.02em;margin:6px 0 0 0;">All projects</h1>
    <div style="font-family:monospace;font-size:12px;color:#6B7280;margin-top:4px;">{len(projects)} projects · overall pass rate {overall_pass}%</div>
  </td></tr>
  <tr><td style="padding:16px 24px;">
    <table style="{_TABLE_STYLE}">
      <tr>
        <th style="{_TH_STYLE}">Project</th>
        <th style="{_TH_STYLE};text-align:right;">Runs</th>
        <th style="{_TH_STYLE};text-align:right;">Pass</th>
        <th style="{_TH_STYLE};text-align:right;">Failed</th>
        <th style="{_TH_STYLE};text-align:right;">Healed</th>
      </tr>
      {rows}
    </table>
  </td></tr>
  <tr><td style="padding:14px 24px;background:#F9FAFB;color:#9CA3AF;font-size:11px;font-family:monospace;">
    Update global recipients in Settings.
  </td></tr>
  <tr><td style="padding:10px 24px 14px;background:#F9FAFB;color:#9CA3AF;font-size:11px;font-family:sans-serif;text-align:center;border-top:1px solid #E5E7EB;">
    Powered by <b style="color:#059669;">Greenlight</b> · AI QA Platform
  </td></tr>
</table></body></html>"""


def _render_global_text(projects: List[Dict[str, Any]], period: str, overall_pass: int) -> str:
    period_label = "Daily" if period == "daily" else "Weekly"
    lines = [
        f"Greenlight {period_label} rollup",
        f"{len(projects)} projects · overall pass rate {overall_pass}%",
        "",
    ]
    for p in projects:
        lines.append(
            f"- {p['project_name']}: {p['pass_rate']}% pass · "
            f"{p['executions_count']} runs · {p['failed']} failed · "
            f"{p['auto_recovered']} healed"
        )
    return "\n".join(lines)


# ---------- Frequency due check ----------
def is_due(period: str, last_sent_iso: Optional[str], now: Optional[datetime] = None) -> bool:
    """Daily: send if 24h since last_sent; Weekly: 7d since last_sent.
    First-ever send always due if last_sent_iso is empty.
    """
    if period not in ("daily", "weekly"):
        return False
    n = now or _now()
    last = _iso_to_dt(last_sent_iso)
    if last is None:
        return True
    delta = n - last
    return delta >= (timedelta(days=1) if period == "daily" else timedelta(days=7))


async def digest_scheduler_loop(db):
    """Background task: every 5 minutes, send any due digests (per-project + global)."""
    await asyncio.sleep(15)
    while True:
        try:
            now = _now()
            # Per-project
            cursor = db.projects.find(
                {"digest_frequency": {"$in": ["daily", "weekly"]}},
                {"_id": 0},
            )
            projects = await cursor.to_list(1000)
            for p in projects:
                period = p.get("digest_frequency")
                if period not in ("daily", "weekly"):
                    continue
                if not parse_recipients(p.get("digest_recipients") or ""):
                    continue
                if not is_due(period, p.get("last_digest_sent_at"), now=now):
                    continue
                try:
                    res = await send_project_digest_now(db, p, period)
                    logger.info("Digest project %s ok=%s", p.get("id"), res.get("ok"))
                except Exception as e:
                    logger.exception("Digest project failure: %s", e)
            # Global rollup
            cfg = await get_email_settings(db)
            if cfg["digest_global_enabled"] and cfg["digest_global_frequency"] in ("daily", "weekly"):
                s = await db.settings.find_one({"id": "global"}, {"_id": 0}) or {}
                if is_due(cfg["digest_global_frequency"], s.get("last_global_digest_at"), now=now):
                    try:
                        res = await send_global_digest_now(db, cfg["digest_global_frequency"])
                        logger.info("Global digest ok=%s", res.get("ok"))
                    except Exception as e:
                        logger.exception("Global digest failure: %s", e)
        except Exception as e:
            logger.exception("digest_scheduler_loop tick error: %s", e)
        await asyncio.sleep(300)