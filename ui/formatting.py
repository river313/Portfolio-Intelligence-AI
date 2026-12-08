"""
ui/formatting.py — Consistent Financial Formatting & Optional Report PDF Builder
"""

from __future__ import annotations

import html
import io
import re
from typing import Any, Dict, List, Optional, Tuple


def normalize_report_headings_md(text: Optional[str]) -> str:
    """Scale oversized Markdown headings (# / ##) down cleanly for cohesive document hierarchy."""
    if not text:
        return ""
    lines = []
    for raw in str(text).splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)$", raw)
        if m:
            level = len(m.group(1))
            hashes = "#" * min(6, level + 3)  # #->####, ##->#####, ###->######
            lines.append(f"{hashes} {m.group(2)}")
        else:
            lines.append(raw)
    return "\n".join(lines)


def build_full_markdown_export(
    title: str,
    subtitle: str,
    meta_lines: List[str],
    beginner_summary: str,
    markdown_body: str,
    action_assessment: str,
    readiness_assessment: str,
    readiness_rationale: str,
    summary_metrics: Optional[List[Tuple[str, str]]] = None,
) -> str:
    """Assemble consistent Markdown report matching on-screen & PDF contents."""
    parts = [f"# {title}", f"*{subtitle}*", ""]
    for m in meta_lines:
        parts.append(f"- {m}")
    parts.append("")
    if summary_metrics:
        parts.extend(["## Key Deterministic Portfolio Metrics", "", "| Metric | Value |", "|---|---|"])
        for k, v in summary_metrics:
            parts.append(f"| {k} | {v} |")
        parts.append("")
    parts.extend(
        [
            "## Plain-Language Executive Overview",
            beginner_summary,
            "",
            markdown_body,
            "",
            "## AI-Assisted Decision Considerations (Subject to Human Committee Review)",
            f"- **Conditional Investment Action Consideration:** {action_assessment}",
            f"- **System Readiness Consideration:** **{readiness_assessment}** — {readiness_rationale}",
            "",
            "*Educational FIN 439 decision-support briefing only. Does not replace final human committee review.*",
        ]
    )
    return "\n".join(parts)


def escape_markdown_dollars(text: Optional[str]) -> str:
    """
    Escape unescaped literal '$' currency characters for Streamlit Markdown rendering so
    pairs like '$1,000,000 ... $85,019' never trigger KaTeX math mode, while preserving
    inline code spans (`$...`) and original validated data objects untouched.
    """
    if not text:
        return ""
    s = str(text)
    parts = re.split(r"(```[\s\S]*?```|`[^`]*`)", s)
    out = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            out.append(part)
        else:
            out.append(re.sub(r"(?<!\\)\$", r"\\$", part))
    return "".join(out)


def fmt_currency(val: Optional[float], decimals: int = 2, signed: bool = False) -> str:
    if val is None:
        return "Unavailable"
    sign = "+" if (signed and val > 0) else ("-" if val < 0 else "")
    return f"{sign}${abs(val):,.{decimals}f}"


def fmt_millions(val_m: Optional[float], decimals: int = 2) -> str:
    if val_m is None:
        return "Unavailable"
    if abs(val_m) >= 1000.0:
        sign = "-" if val_m < 0 else ""
        return f"{sign}${abs(val_m) / 1000.0:,.{decimals}f}B"
    sign = "-" if val_m < 0 else ""
    return f"{sign}${abs(val_m):,.{decimals}f}M"


def fmt_pct(val: Optional[float], decimals: int = 2, signed: bool = False, already_pct: bool = True) -> str:
    if val is None:
        return "Unavailable"
    num = val if already_pct else (val * 100.0)
    sign = "+" if (signed and num > 0) else ""
    return f"{sign}{num:.{decimals}f}%"


def fmt_pp(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return "Unavailable"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.{decimals}f} pp"


def fmt_bps(val: Optional[float], decimals: int = 1) -> str:
    if val is None:
        return "Unavailable"
    return f"{val:,.{decimals}f} bps"


def fmt_ratio(val: Optional[float], decimals: int = 3) -> str:
    if val is None:
        return "Unavailable"
    return f"{val:.{decimals}f}"


def fmt_shares(val: Optional[float], decimals: int = 4) -> str:
    if val is None:
        return "Unavailable"
    return f"{val:,.{decimals}f}"


def _md_inline_to_rl(text: str) -> str:
    """Escape HTML and convert **bold** safely for ReportLab Paragraphs."""
    escaped = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)


def build_executive_report_pdf(
    title: str,
    subtitle: str,
    meta_lines: list[str],
    beginner_summary: str,
    markdown_body: str,
    action_assessment: str,
    readiness_assessment: str,
    readiness_rationale: str,
    summary_metrics: Optional[List[Tuple[str, str]]] = None,
    mandate_rows: Optional[List[Dict[str, Any]]] = None,
) -> Optional[bytes]:
    """
    Generate a paginated institutional committee PDF from verified deterministic metrics and
    validated Executive Portfolio Report Markdown using ReportLab when installed.
    Returns None safely if ReportLab is not installed.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None

    buf = io.BytesIO()
    margin = 48
    printable_w = letter[0] - (2 * margin)  # 612 - 96 = 516pt

    def _draw_footer(canvas_obj, doc_obj):
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#64748B"))
        canvas_obj.drawString(margin, 28, "Portfolio Intelligence AI  |  FIN 439 Decision-Support Briefing")
        canvas_obj.drawRightString(letter[0] - margin, 28, f"Page {doc_obj.page}")
        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=50,
        bottomMargin=48,
        title=title,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("PIH1", parent=styles["Heading1"], fontSize=15, leading=19, spaceAfter=4, textColor=colors.HexColor("#0B1220"), keepWithNext=True)
    h2 = ParagraphStyle("PIH2", parent=styles["Heading2"], fontSize=11.5, leading=15, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1E3A8A"), keepWithNext=True)
    h3 = ParagraphStyle("PIH3", parent=styles["Heading3"], fontSize=10, leading=13, spaceBefore=6, spaceAfter=2, textColor=colors.HexColor("#1E293B"), keepWithNext=True)
    meta_style = ParagraphStyle("PIMeta", parent=styles["Normal"], fontSize=8.5, leading=11.5, textColor=colors.HexColor("#475569"), spaceAfter=2)
    body_style = ParagraphStyle("PIBody", parent=styles["Normal"], fontSize=9.5, leading=13.5, spaceAfter=4.5, textColor=colors.HexColor("#0F172A"))
    bullet_style = ParagraphStyle("PIBullet", parent=body_style, leftIndent=14, firstLineIndent=-8, spaceAfter=3)
    cell_hdr = ParagraphStyle("PICellH", parent=styles["Normal"], fontSize=8.2, leading=10.5, textColor=colors.white)
    cell_body = ParagraphStyle("PICellB", parent=styles["Normal"], fontSize=8.2, leading=10.5, textColor=colors.HexColor("#0F172A"))

    def _make_table(rows_raw: List[List[str]], col_widths: Optional[List[float]] = None) -> Table:
        ncols = max((len(r) for r in rows_raw), default=1)
        widths = col_widths or [printable_w / ncols] * ncols
        data_cells = []
        for r_i, row in enumerate(rows_raw):
            st_use = cell_hdr if r_i == 0 else cell_body
            padded = row + [""] * (ncols - len(row))
            data_cells.append([Paragraph(_md_inline_to_rl(str(c)), st_use) for c in padded[:ncols]])
        tbl = Table(data_cells, colWidths=widths, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return tbl

    story: List[Any] = [
        Paragraph(html.escape(title), h1),
        Paragraph(html.escape(subtitle), meta_style),
    ]
    for m in meta_lines:
        story.append(Paragraph(html.escape(m), meta_style))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#3B82F6")))
    story.append(Spacer(1, 8))

    if summary_metrics:
        story.append(Paragraph("Key Deterministic Portfolio Snapshot", h2))
        met_rows = [["Metric", "Verified Engine Value"]] + [[k, v] for k, v in summary_metrics]
        story.append(_make_table(met_rows, col_widths=[printable_w * 0.55, printable_w * 0.45]))
        story.append(Spacer(1, 8))

    story.append(Paragraph("Plain-Language Executive Overview", h2))
    story.append(Paragraph(_md_inline_to_rl(beginner_summary), body_style))
    story.append(Spacer(1, 4))

    if mandate_rows:
        story.append(Paragraph("Active Policy & Investment Restrictions", h2))
        m_tbl = [["Restriction", "Category", "Actual", "Threshold", "Status"]]
        for mr in mandate_rows:
            m_tbl.append([
                str(mr.get("Restriction", "")),
                str(mr.get("Category", "")),
                str(mr.get("Actual Value", "")),
                str(mr.get("Required Threshold", "")),
                str(mr.get("Status", "")),
            ])
        story.append(
            _make_table(
                m_tbl,
                col_widths=[printable_w * 0.30, printable_w * 0.19, printable_w * 0.16, printable_w * 0.18, printable_w * 0.17],
            )
        )
        story.append(Spacer(1, 8))

    # Parse Markdown body cleanly including |...| tables, headings, and bullets
    md_lines = markdown_body.splitlines()
    i = 0
    while i < len(md_lines):
        line = md_lines[i].strip()
        if not line:
            story.append(Spacer(1, 3))
            i += 1
            continue

        if line.startswith("|"):
            tbl_lines = []
            while i < len(md_lines) and md_lines[i].strip().startswith("|"):
                cur = md_lines[i].strip()
                cells = [c.strip() for c in cur.strip("|").split("|")]
                if not all(set(c) <= {"-", ":", " "} for c in cells):
                    tbl_lines.append(cells)
                i += 1
            if tbl_lines:
                story.append(_make_table(tbl_lines))
                story.append(Spacer(1, 5))
            continue

        if line.startswith("###"):
            story.append(Paragraph(_md_inline_to_rl(line.lstrip("#").strip()), h3))
        elif line.startswith("#"):
            story.append(Paragraph(_md_inline_to_rl(line.lstrip("#").strip()), h2))
        elif line.startswith(("- ", "* ")):
            story.append(Paragraph(f"&bull; {_md_inline_to_rl(line[2:].strip())}", bullet_style))
        else:
            story.append(Paragraph(_md_inline_to_rl(line), body_style))
        i += 1

    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CBD5E1")))
    story.append(Paragraph("AI-Assisted Decision Considerations (Subject to Human Committee Judgment)", h2))
    story.append(Paragraph(f"<b>Conditional Investment Action Consideration:</b> {_md_inline_to_rl(action_assessment)}", body_style))
    story.append(Paragraph(f"<b>System Readiness Consideration:</b> <b>{html.escape(readiness_assessment)}</b> — {_md_inline_to_rl(readiness_rationale)}", body_style))
    story.append(Paragraph("Educational FIN 439 decision-support briefing only. Does not constitute automated investment advice or human committee approval.", meta_style))

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buf.getvalue()
