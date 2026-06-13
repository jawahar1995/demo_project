"""Build a PDF report for an execution."""
import io
from pathlib import Path
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    PageBreak,
)


def _status_color(status: str):
    return {
        "passed": colors.HexColor("#065F46"),
        "failed": colors.HexColor("#991B1B"),
        "running": colors.HexColor("#1E40AF"),
        "skipped": colors.HexColor("#92400E"),
    }.get(status, colors.HexColor("#374151"))


def build_execution_pdf(execution: dict, project: dict, screenshots_dir: Path) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"Greenlight Report {execution.get('id')}",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=colors.HexColor("#111827"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=colors.HexColor("#111827"))
    body = styles["BodyText"]
    mono = ParagraphStyle("mono", parent=body, fontName="Courier", fontSize=8, leading=10)

    elements = []
    elements.append(Paragraph("Greenlight · Execution Report", h1))
    elements.append(Spacer(1, 6))
    elements.append(Paragraph(f"<b>Project:</b> {project.get('name', '')}", body))
    elements.append(Paragraph(f"<b>URL:</b> {project.get('url', '')}", body))
    elements.append(Paragraph(f"<b>Execution:</b> {execution.get('id', '')}", body))
    elements.append(Paragraph(f"<b>Started:</b> {execution.get('started_at', '')}", body))
    elements.append(Paragraph(f"<b>Finished:</b> {execution.get('finished_at', '')}", body))
    status = execution.get("status", "")
    elements.append(
        Paragraph(
            f"<b>Status:</b> <font color='{_status_color(status).hexval()}'>{status.upper()}</font>",
            body,
        )
    )
    elements.append(Spacer(1, 12))

    # Summary table
    summary_data = [
        ["Total cases", "Passed", "Failed"],
        [
            str(execution.get("total_cases", 0)),
            str(execution.get("passed", 0)),
            str(execution.get("failed", 0)),
        ],
    ]
    t = Table(summary_data, colWidths=[1.6 * inch] * 3)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(t)
    elements.append(Spacer(1, 14))

    # Cases table
    elements.append(Paragraph("Test cases", h2))
    case_rows = [["Case", "Module → Group", "Steps", "Status"]]
    runs = execution.get("case_runs", [])
    for r in runs:
        case_rows.append(
            [
                Paragraph(r.get("case_name", "")[:80], body),
                Paragraph(f"{r.get('module_name', '')} → {r.get('group_name', '')}", body),
                str(len(r.get("step_results", []))),
                r.get("status", ""),
            ]
        )
    ct = Table(case_rows, colWidths=[2.6 * inch, 2.4 * inch, 0.6 * inch, 0.8 * inch], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E5E7EB")),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E5E7EB")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i, r in enumerate(runs, start=1):
        col = _status_color(r.get("status"))
        style.append(("TEXTCOLOR", (3, i), (3, i), col))
        style.append(("FONTNAME", (3, i), (3, i), "Helvetica-Bold"))
    ct.setStyle(TableStyle(style))
    elements.append(ct)

    # Failed cases with first failed-step screenshot
    failed_runs = [r for r in runs if r.get("status") == "failed"]
    if failed_runs:
        elements.append(PageBreak())
        elements.append(Paragraph("Failure details", h2))
        for r in failed_runs:
            elements.append(Spacer(1, 8))
            elements.append(Paragraph(f"<b>{r.get('case_name')}</b>", body))
            elements.append(
                Paragraph(
                    f"{r.get('module_name', '')} → {r.get('group_name', '')}",
                    ParagraphStyle("muted", parent=body, textColor=colors.HexColor("#6B7280"), fontSize=8),
                )
            )
            failed_step = next(
                (s for s in r.get("step_results", []) if s.get("status") == "failed"), None
            )
            if failed_step:
                elements.append(
                    Paragraph(
                        f"Step {failed_step.get('index', 0) + 1} · {failed_step.get('action')}: {failed_step.get('description', '')[:200]}",
                        body,
                    )
                )
                if failed_step.get("error"):
                    elements.append(Paragraph(f"<i>Error:</i>", body))
                    elements.append(Paragraph(str(failed_step.get("error"))[:600], mono))
                shot = failed_step.get("screenshot")
                if shot:
                    img_path = screenshots_dir / execution["id"] / r["case_id"] / shot
                    if img_path.exists():
                        try:
                            elements.append(Spacer(1, 6))
                            elements.append(Image(str(img_path), width=6.8 * inch, height=3.6 * inch))
                        except Exception:
                            pass
            elements.append(Spacer(1, 10))

    # Brand footer — "Powered by Greenlight" appears on every page via a
    # small on-page handler passed to doc.build(). Acts as a tiny viral
    # loop: every exported PDF a customer hands to their CTO carries the
    # Greenlight mark.
    def _on_page(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#9CA3AF"))
        canvas.drawCentredString(
            LETTER[0] / 2,
            0.35 * inch,
            "Powered by Greenlight · AI QA Platform",
        )
        canvas.restoreState()

    doc.build(elements, onFirstPage=_on_page, onLaterPages=_on_page)
    buf.seek(0)
    return buf.read()
