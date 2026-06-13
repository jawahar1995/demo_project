"""CSV + XLSX exports for test plans and execution reports."""
from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side


_HEADER_FONT = Font(name="Inter", size=11, bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
_THIN = Side(style="thin", color="E5E7EB")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _safe_filename(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in (s or "export"))[:80]


def _truncate(text: Any, n: int = 32000) -> str:
    s = "" if text is None else str(text)
    return s if len(s) <= n else s[: n - 3] + "..."


def _format_steps(steps: List[Dict[str, Any]]) -> str:
    """Compact human-readable rendering of steps for a single cell."""
    if not steps:
        return ""
    lines = []
    for i, s in enumerate(steps, 1):
        action = s.get("action", "")
        bits = [f"{i}. {action}"]
        for k in ("url", "selector", "text", "value", "key"):
            if s.get(k):
                bits.append(f"{k}={s[k]}")
        lines.append(" ".join(bits))
    return "\n".join(lines)


# ============ Test plan exports ============
def _plan_rows(plan: Dict[str, Any], project: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten a plan into a list of rows — one row per case."""
    rows: List[Dict[str, Any]] = []
    for module in plan.get("modules", []) or []:
        for group in module.get("groups", []) or []:
            for case in group.get("cases", []) or []:
                rows.append({
                    "module_id": module.get("id"),
                    "module": module.get("name", ""),
                    "group_id": group.get("id"),
                    "group": group.get("name", ""),
                    "case_id": case.get("id"),
                    "case": case.get("name", ""),
                    "description": case.get("description", ""),
                    "priority": case.get("priority", ""),
                    "type": case.get("type", ""),
                    "tags": ", ".join(case.get("tags") or []),
                    "step_count": len(case.get("steps") or []),
                    "steps": _format_steps(case.get("steps") or []),
                    "discovered_via": module.get("discovered_via", ""),
                })
    return rows


PLAN_COLUMNS = [
    ("Module", "module"),
    ("Group", "group"),
    ("Case", "case"),
    ("Description", "description"),
    ("Priority", "priority"),
    ("Type", "type"),
    ("Tags", "tags"),
    ("Steps", "step_count"),
    ("Steps (detail)", "steps"),
    ("Module ID", "module_id"),
    ("Group ID", "group_id"),
    ("Case ID", "case_id"),
    ("Discovered via", "discovered_via"),
]


def plan_to_csv(plan: Dict[str, Any], project: Dict[str, Any]) -> bytes:
    rows = _plan_rows(plan, project)
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    w.writerow([h for h, _ in PLAN_COLUMNS])
    for r in rows:
        w.writerow([_truncate(r.get(k, "")) for _, k in PLAN_COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def plan_to_xlsx(plan: Dict[str, Any], project: Dict[str, Any]) -> bytes:
    rows = _plan_rows(plan, project)
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    # Summary header rows
    ws.append([f"Project: {project.get('name','')}"])
    ws.append([f"Plan: {plan.get('name','')} — {plan.get('description','')}"])
    ws.append([f"Modules: {len(plan.get('modules') or [])}  Cases: {len(rows)}"])
    ws.append([])
    header_row = ws.max_row + 1
    headers = [h for h, _ in PLAN_COLUMNS]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="left", vertical="center")
    for r in rows:
        ws.append([_truncate(r.get(k, "")) for _, k in PLAN_COLUMNS])
    # Column widths
    widths = [22, 22, 36, 40, 10, 12, 18, 8, 60, 16, 16, 16, 16]
    for i, w_ in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w_
    # Row heights for steps column
    for row_idx in range(header_row + 1, ws.max_row + 1):
        ws.cell(row=row_idx, column=9).alignment = Alignment(wrap_text=True, vertical="top")

    # Per-module sheets
    for module in plan.get("modules", []) or []:
        title = _safe_filename(module.get("name", "Module"))[:31] or "Module"
        # avoid duplicate sheet titles
        base = title
        n = 1
        while title in wb.sheetnames:
            n += 1
            title = (base + f"_{n}")[:31]
        sub = wb.create_sheet(title=title)
        sub.append(["Group", "Case", "Description", "Priority", "Type", "Tags", "Steps"])
        for col_idx in range(1, 8):
            c = sub.cell(row=1, column=col_idx)
            c.font = _HEADER_FONT
            c.fill = _HEADER_FILL
        for group in module.get("groups", []) or []:
            for case in group.get("cases", []) or []:
                sub.append([
                    group.get("name", ""),
                    case.get("name", ""),
                    _truncate(case.get("description", "")),
                    case.get("priority", ""),
                    case.get("type", ""),
                    ", ".join(case.get("tags") or []),
                    _format_steps(case.get("steps") or []),
                ])
        for i, w_ in enumerate([22, 36, 40, 10, 12, 18, 80], 1):
            sub.column_dimensions[sub.cell(row=1, column=i).column_letter].width = w_
        for row_idx in range(2, sub.max_row + 1):
            sub.cell(row=row_idx, column=7).alignment = Alignment(wrap_text=True, vertical="top")

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ============ Manual test-script exports (Markdown / JSON) ============

def _describe_one_step(step: Dict[str, Any]) -> str:
    """Human-readable description of a single test step."""
    a = step.get("action", "")
    if a == "navigate":
        return f"Navigate to `{step.get('url', '')}`"
    if a == "click":
        sel = step.get("selector") or step.get("text") or "element"
        return f"Click **{sel}**"
    if a == "fill":
        sel = step.get("selector") or "input"
        val = step.get("value") or step.get("text") or ""
        return f"Fill `{sel}` with **{val}**"
    if a == "assert_text":
        return f"Verify **{step.get('text', '')}** is visible on the page"
    if a == "assert_url":
        return f"Verify URL contains `{step.get('contains', '')}`"
    if a == "wait":
        return f"Wait {step.get('ms', 1000)}ms"
    if a == "press":
        return f"Press key **{step.get('key', '')}**"
    if a == "semantic_action":
        op = step.get("op") or "click"
        if isinstance(op, dict):
            op = op.get("verb") or op.get("action") or "click"
        target = step.get("target") or step.get("semantic_target") or {}
        label = target.get("name") or target.get("text") or target.get("intent") or "element"
        return f"**{str(op).title()}** {label}"
    if a == "semantic_assert":
        raw = step.get("expect") or "visible"
        if isinstance(raw, dict):
            expect = raw.get("condition") or raw.get("state") or "visible"
        else:
            expect = str(raw)
        target = step.get("target") or step.get("semantic_target") or {}
        label = target.get("name") or target.get("text") or target.get("intent") or "element"
        return f"Verify **{label}** is **{expect.lower()}**"
    if a == "capture":
        return (
            f"Capture _{step.get('source', 'page')}_ "
            f"\u2192 `{{{{shared.{step.get('name', 'var')}}}}}`"
        )
    if a == "api_call":
        return f"API `{step.get('method', 'GET')} {step.get('url', '')[:60]}`"
    desc = step.get("description") or ""
    if desc:
        return desc
    return f"Execute `{a}`"


def plan_to_markdown(plan: Dict[str, Any], project: Dict[str, Any]) -> bytes:
    """Human-readable manual test script with checkboxes.

    Output is a self-contained Markdown document suitable for viewing
    in any editor, printing, or tracking in a test-management tool.
    """
    project_name = project.get("name", "Unnamed Project")
    plan_name = plan.get("name", "Test Plan")
    plan_desc = plan.get("description", "")
    modules = plan.get("modules", []) or []

    lines: List[str] = []
    lines.append(f"# {plan_name}")
    if plan_desc:
        lines.append("")
        lines.append(plan_desc)
    lines.append("")
    lines.append(f"**Project:** {project_name}")
    lines.append(
        f"**Generated:** {plan.get('updated_at', '')[:19].replace('T', ' ')}"
    )
    total_cases = sum(
        len(g.get("cases", []))
        for m in modules
        for g in (m.get("groups", []) or [])
    )
    lines.append(f"**Total test cases:** {total_cases}")
    lines.append("")
    lines.append("---")

    case_num = 0
    for mod in modules:
        mod_name = mod.get("name", "Module")
        lines.append("")
        lines.append(f"## {mod_name}")
        if mod.get("description"):
            lines.append("")
            lines.append(mod.get("description"))

        for group in (mod.get("groups", []) or []):
            grp_name = group.get("name", "Group")
            lines.append("")
            lines.append(f"### {grp_name}")

            for case in (group.get("cases", []) or []):
                case_num += 1
                case_name = case.get("name", f"Case {case_num}")
                case_desc = case.get("description", "")
                priority = case.get("priority", "medium")
                case_type = case.get("type", "e2e")
                tags = case.get("tags", [])
                steps = case.get("steps", []) or []

                lines.append("")
                lines.append(f"#### TC{case_num:03d}: {case_name}")
                meta_parts = [f"Priority: **{priority}**", f"Type: **{case_type}**"]
                if tags:
                    meta_parts.append(f"Tags: {', '.join(tags)}")
                # NB: Python 3.11 doesn't allow `\u00b7` inside an f-string
                # expression part. Pre-join to a plain string first.
                _meta_inline = " \u00b7 ".join(meta_parts)
                lines.append(f"_{_meta_inline}_")
                if case_desc:
                    lines.append("")
                    lines.append(case_desc)

                lines.append("")
                lines.append("| \u2713 | Step | Details |")
                lines.append("|---|------|---------|")
                for si, step in enumerate(steps, 1):
                    desc = _describe_one_step(step)
                    lines.append(f"| \u2610 | {si} | {desc} |")

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(
        f"*Generated by Greenlight \u00b7 {total_cases} test cases across "
        f"{len(modules)} module{'s' if len(modules) != 1 else ''}*"
    )

    return ("\n".join(lines) + "\n").encode("utf-8")


def plan_to_json_script(plan: Dict[str, Any], project: Dict[str, Any]) -> bytes:
    """Structured JSON test-script format — importable into test-management
    tools or custom runners.

    Structure per case:
      {
        "id", "name", "description", "priority", "type", "tags",
        "module": {...}, "group": {...},
        "steps": [{ "order": N, "action": "...", "description": "..." }],
        "depends_on": [...], "produces": [...], "consumes": [...]
      }
    """
    modules_out = []
    total_cases = 0
    project_name = project.get("name", "")

    for mod in (plan.get("modules", []) or []):
        groups_out = []
        for grp in (mod.get("groups", []) or []):
            cases_out = []
            for case in (grp.get("cases", []) or []):
                total_cases += 1
                steps_out = []
                for si, step in enumerate((case.get("steps") or []), 1):
                    steps_out.append({
                        "order": si,
                        "action": step.get("action", ""),
                        "description": _describe_one_step(step),
                        "url": step.get("url"),
                        "selector": step.get("selector"),
                        "value": step.get("value"),
                        "text": step.get("text"),
                        "key": step.get("key"),
                        "expect": step.get("expect"),
                        "target": step.get("target"),
                        "op": step.get("op"),
                        "source": step.get("source"),
                        "name": step.get("name"),
                    })
                cases_out.append({
                    "id": case.get("id"),
                    "name": case.get("name", ""),
                    "description": case.get("description", ""),
                    "priority": case.get("priority", "medium"),
                    "type": case.get("type", "e2e"),
                    "tags": case.get("tags", []),
                    "steps": steps_out,
                    "depends_on": case.get("depends_on", []),
                    "produces": case.get("produces", []),
                    "consumes": case.get("consumes", []),
                    "semantic_role": case.get("semantic_role"),
                    "datasets": case.get("datasets", []),
                })
            groups_out.append({
                "id": grp.get("id"),
                "name": grp.get("name", ""),
                "cases": cases_out,
            })
        modules_out.append({
            "id": mod.get("id"),
            "name": mod.get("name", ""),
            "description": mod.get("description", ""),
            "groups": groups_out,
        })

    out = {
        "plan_id": plan.get("id"),
        "plan_name": plan.get("name", "Test Plan"),
        "plan_description": plan.get("description", ""),
        "project_id": plan.get("project_id"),
        "project_name": project_name,
        "total_cases": total_cases,
        "generated_at": plan.get("updated_at", ""),
        "modules": modules_out,
    }
    return json.dumps(out, indent=2, ensure_ascii=False).encode("utf-8")


# ============ Execution report exports ============
def _report_rows(execution: Dict[str, Any], runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in runs:
        steps = r.get("step_results") or []
        failed = next((s for s in steps if s.get("status") == "failed"), None)
        out.append({
            "case_id": r.get("case_id"),
            "case_name": r.get("case_name", ""),
            "module": r.get("module_name", ""),
            "group": r.get("group_name", ""),
            "status": r.get("status"),
            "started_at": r.get("started_at"),
            "finished_at": r.get("finished_at"),
            "duration_s": _duration_seconds(r),
            "steps_total": len(steps),
            "steps_failed": sum(1 for s in steps if s.get("status") == "failed"),
            "self_healed": "yes" if r.get("self_healed") is True else (
                "no" if r.get("self_healed") is False else ""
            ),
            "auto_fix_attempts": r.get("auto_fix_attempts", 0),
            "first_failed_step": (failed or {}).get("description", ""),
            "first_failure_error": _truncate((failed or {}).get("error", ""), 600),
        })
    return out


def _duration_seconds(r: Dict[str, Any]) -> str:
    from datetime import datetime
    s = r.get("started_at")
    f = r.get("finished_at")
    if not s or not f:
        return ""
    try:
        sd = datetime.fromisoformat(s.replace("Z", "+00:00"))
        fd = datetime.fromisoformat(f.replace("Z", "+00:00"))
        return f"{(fd - sd).total_seconds():.1f}"
    except Exception:
        return ""


REPORT_COLUMNS = [
    ("Case", "case_name"),
    ("Module", "module"),
    ("Group", "group"),
    ("Status", "status"),
    ("Started", "started_at"),
    ("Finished", "finished_at"),
    ("Duration (s)", "duration_s"),
    ("Steps", "steps_total"),
    ("Failed steps", "steps_failed"),
    ("Self-healed", "self_healed"),
    ("Auto-fix attempts", "auto_fix_attempts"),
    ("First failed step", "first_failed_step"),
    ("First failure error", "first_failure_error"),
    ("Case ID", "case_id"),
]


def report_to_csv(execution: Dict[str, Any], runs: List[Dict[str, Any]]) -> bytes:
    rows = _report_rows(execution, runs)
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL)
    # Header summary block
    w.writerow([f"# Execution: {execution.get('id')}"])
    w.writerow([f"# Project: {execution.get('project_name','')}"])
    w.writerow([f"# Plan: {execution.get('plan_name','')}"])
    w.writerow([f"# Status: {execution.get('status','')}"])
    w.writerow([
        f"# Passed: {execution.get('passed',0)}",
        f"Failed: {execution.get('failed',0)}",
        f"Total: {execution.get('total_cases',0)}",
    ])
    w.writerow([])
    w.writerow([h for h, _ in REPORT_COLUMNS])
    for r in rows:
        w.writerow([_truncate(r.get(k, "")) for _, k in REPORT_COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def _classify_failure(pattern: str, action: str = "") -> Dict[str, str]:
    """Mirror of FailureClusters.jsx classifier so XLSX reports surface the
    same business-language verdict (Product issue / Test bug / Flaky / etc)."""
    p = (pattern or "").lower()
    # HTTP 4xx/5xx — use regex to avoid accidentally matching digits inside
    # words like "Timeout 15000ms" (which contains the substring "500").
    import re as _re
    if _re.search(r"\bhttp\s*[45]\d{2}\b", p) or _re.search(r"\b[45]\d{2}\b", pattern) and (
        "status" in p or "http" in p or "response" in p
    ) or any(
        k in p for k in ("net::err", "econnrefused", "socket hang up",
                         "failed to fetch", "connection refused",
                         "connection reset")
    ):
        return {"verdict": "Product issue", "label": "Backend / network error"}
    if action in ("assert_text", "assert_url") or any(
        k in p for k in ("not found on page", "does not contain")
    ):
        return {"verdict": "Product issue", "label": "Expected outcome missing"}
    if any(k in p for k in ("unexpected token", "invalid selector",
                            "unknown engine", "css.escape")):
        return {"verdict": "Test bug", "label": "Invalid selector syntax"}
    if any(k in p for k in ("waiting for", "timeout", "locator.click",
                            "element is not attached", "not visible")):
        return {"verdict": "Likely flaky", "label": "Timing / element not ready"}
    if any(k in p for k in ("authentication failed", "login")):
        return {"verdict": "Config issue", "label": "Authentication failure"}
    return {"verdict": "Unknown", "label": "Uncategorised"}


def report_to_xlsx(execution: Dict[str, Any], runs: List[Dict[str, Any]]) -> bytes:
    """Build an XLSX mirroring the Test Plan layout so QA teams can read both
    side by side:

      Summary        — exec metadata + per-module rollup
      All cases      — flat table for filtering / pivoting
      <Module name>  — one sheet per MODULE (like plan_to_xlsx), grouped by
                       group_name with columns: Group · Case · Status ·
                       Duration · Steps · Failed · Self-healed · Verdict ·
                       Remark · First failure error. Failed cases get a
                       step-detail sub-block inside the same sheet so
                       reviewers don't jump between tabs.
    """
    rows = _report_rows(execution, runs)
    wb = Workbook()

    # ---------- Summary ----------
    ws = wb.active
    ws.title = "Summary"
    ws.append([f"Project: {execution.get('project_name','')}"])
    ws.append([f"Plan: {execution.get('plan_name','')}"])
    ws.append([f"Env: {execution.get('env_name') or 'Default'}"])
    ws.append([f"Status: {execution.get('status','')}"])
    ws.append([f"Started: {execution.get('started_at','')}"])
    ws.append([f"Finished: {execution.get('finished_at','')}"])
    ws.append([
        f"Totals: {execution.get('passed', 0)} passed · "
        f"{execution.get('failed', 0)} failed · "
        f"{execution.get('total_cases', 0)} total"
    ])
    for row_idx in range(1, ws.max_row + 1):
        ws.cell(row=row_idx, column=1).font = Font(bold=True)
    ws.column_dimensions["A"].width = 80

    # Module breakdown rollup
    module_totals: Dict[str, Dict[str, int]] = {}
    for r in rows:
        m = r.get("module") or "(no module)"
        bucket = module_totals.setdefault(m, {"passed": 0, "failed": 0, "total": 0})
        bucket["total"] += 1
        if r.get("status") == "passed":
            bucket["passed"] += 1
        elif r.get("status") == "failed":
            bucket["failed"] += 1
    if module_totals:
        ws.append([])
        hdr_row = ws.max_row + 1
        ws.append(["Module", "Passed", "Failed", "Total", "Pass rate"])
        for col_idx in range(1, 6):
            c = ws.cell(row=hdr_row, column=col_idx)
            c.font = _HEADER_FONT
            c.fill = _HEADER_FILL
        for mod, t in module_totals.items():
            rate = f"{(100 * t['passed'] / t['total']):.0f}%" if t["total"] else "—"
            ws.append([mod, t["passed"], t["failed"], t["total"], rate])

    # ---------- All cases (flat) ----------
    cases_ws = wb.create_sheet("All cases")
    headers = [h for h, _ in REPORT_COLUMNS]
    cases_ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        c = cases_ws.cell(row=1, column=col_idx)
        c.font = _HEADER_FONT
        c.fill = _HEADER_FILL
    for r in rows:
        cases_ws.append([_truncate(r.get(k, "")) for _, k in REPORT_COLUMNS])
    widths = [36, 22, 22, 10, 22, 22, 12, 8, 12, 12, 14, 36, 60, 16]
    for i, w_ in enumerate(widths, 1):
        cases_ws.column_dimensions[cases_ws.cell(row=1, column=i).column_letter].width = w_

    # ---------- One sheet per MODULE (mirroring plan_to_xlsx) ----------
    modules: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    for r in runs:
        mod = r.get("module_name") or "Module"
        if mod not in modules:
            modules[mod] = []
            order.append(mod)
        modules[mod].append(r)

    used = set(wb.sheetnames)
    for mod_name in order:
        mod_runs = modules[mod_name]
        base_title = _safe_filename(mod_name)[:31] or "Module"
        title = base_title
        n = 1
        while title in used:
            n += 1
            title = (base_title + f"_{n}")[:31]
        used.add(title)
        sh = wb.create_sheet(title=title)

        # Module header + totals
        p = sum(1 for r in mod_runs if r.get("status") == "passed")
        f = sum(1 for r in mod_runs if r.get("status") == "failed")
        sh.append([f"Module: {mod_name}"])
        sh.append([
            f"Cases: {len(mod_runs)}   Passed: {p}   Failed: {f}   "
            f"Pass rate: {(100 * p / len(mod_runs)):.0f}%" if mod_runs else
            f"Cases: {len(mod_runs)}"
        ])
        for row_idx in range(1, 3):
            sh.cell(row=row_idx, column=1).font = Font(bold=True, size=12)
        sh.append([])

        hdr = [
            "Group", "Case", "Status", "Duration (s)", "Steps", "Failed steps",
            "Self-healed", "Verdict", "Remark", "First failure error", "Case ID",
        ]
        sh.append(hdr)
        header_row = sh.max_row
        for col_idx in range(1, len(hdr) + 1):
            c = sh.cell(row=header_row, column=col_idx)
            c.font = _HEADER_FONT
            c.fill = _HEADER_FILL

        failed_runs_for_detail = []
        for r in mod_runs:
            steps = r.get("step_results") or []
            failed = next((s for s in steps if s.get("status") == "failed"), None)
            if failed:
                verdict = _classify_failure(failed.get("error", ""), failed.get("action", ""))
                remark = verdict["label"]
                vlabel = verdict["verdict"]
                failed_runs_for_detail.append(r)
            else:
                vlabel = "—"
                remark = (
                    "Self-healed on a prior run"
                    if r.get("self_healed") is True else ""
                )
            sh.append([
                r.get("group_name", ""),
                r.get("case_name") or r.get("case_id") or "",
                r.get("status") or "",
                _duration_seconds(r),
                len(steps),
                sum(1 for s in steps if s.get("status") == "failed"),
                "yes" if r.get("self_healed") is True else (
                    "no" if r.get("self_healed") is False else ""
                ),
                vlabel,
                remark,
                _truncate((failed or {}).get("error", ""), 600),
                r.get("case_id") or "",
            ])
        for i, w_ in enumerate([22, 36, 10, 12, 8, 12, 12, 14, 28, 60, 16], 1):
            sh.column_dimensions[sh.cell(row=1, column=i).column_letter].width = w_
        for row_idx in range(header_row + 1, sh.max_row + 1):
            sh.cell(row=row_idx, column=9).alignment = Alignment(wrap_text=True, vertical="top")

        # Step detail blocks for failed cases
        if failed_runs_for_detail:
            sh.append([])
            sh.append(["Step detail for failed cases"])
            sh.cell(row=sh.max_row, column=1).font = Font(bold=True, size=12)
            for r in failed_runs_for_detail[:25]:
                sh.append([])
                sh.append([
                    f"▸ {r.get('group_name','')} · "
                    f"{r.get('case_name') or r.get('case_id')}"
                ])
                sh.cell(row=sh.max_row, column=1).font = Font(bold=True)
                step_hdr = ["#", "Action", "Status", "Description", "Selector", "Error"]
                sh.append(step_hdr)
                hr = sh.max_row
                for col_idx in range(1, 7):
                    c = sh.cell(row=hr, column=col_idx)
                    c.font = _HEADER_FONT
                    c.fill = _HEADER_FILL
                for i, st in enumerate(r.get("step_results") or [], 1):
                    sh.append([
                        i,
                        st.get("action", ""),
                        st.get("status", ""),
                        _truncate(st.get("description", "")),
                        _truncate(st.get("selector", "")),
                        _truncate(st.get("error", ""), 4000),
                    ])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
