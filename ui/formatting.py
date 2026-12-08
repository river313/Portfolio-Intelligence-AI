"""
ui/formatting.py — Consistent Financial Formatting & Optional Report PDF Builder
"""

from __future__ import annotations

import html
import io
import re
from typing import Optional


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


def build_executive_report_pdf(
    title: str,
    subtitle: str,
    meta_lines: list[str],
    beginner_summary: str,
    markdown_body: str,
    action_assessment: str,
    readiness_assessment: str,
    readiness_rationale: str,
) -> Optional[bytes]:
    """
    Generate a clean institutional PDF from the validated Executive Portfolio Summary
    using ReportLab when available. Returns None safely if ReportLab is not installed.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return None

    import html

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
        title=title,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("PIH1", parent=styles["Heading1"], fontSize=16, spaceAfter=6, textColor=colors.HexColor("#0B1220"))
    h2 = ParagraphStyle("PIH2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1E293B"))
    meta_style = ParagraphStyle("PIMeta", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=4)
    body_style = ParagraphStyle("PIBody", parent=styles["Normal"], fontSize=10, leading=14, spaceAfter=5, textColor=colors.HexColor("#0F172A"))

    story = [
        Paragraph(html.escape(title), h1),
        Paragraph(html.escape(subtitle), meta_style),
    ]
    for m in meta_lines:
        story.append(Paragraph(html.escape(m), meta_style))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Plain-Language Executive Overview", h2))
    story.append(Paragraph(html.escape(beginner_summary), body_style))
    story.append(Spacer(1, 6))

    for raw_line in markdown_body.splitlines():
        line = raw_line.strip()
        if not line:
            story.append(Spacer(1, 4))
            continue
        if line.startswith("#"):
            clean_h = line.lstrip("#").strip()
            story.append(Paragraph(html.escape(clean_h), h2))
        elif line.startswith("|") and set(line.replace("|", "").strip()) <= {"-", ":"}:
            continue
        else:
            clean_txt = line.replace("**", "")
            story.append(Paragraph(html.escape(clean_txt), body_style))

    story.append(Spacer(1, 10))
    story.append(Paragraph("AI-Assisted Decision Considerations (Subject to Human Judgment)", h2))
    story.append(Paragraph(f"<b>Investment Action Assessment:</b> {html.escape(action_assessment)}", body_style))
    story.append(Paragraph(f"<b>System Readiness Assessment:</b> {html.escape(readiness_assessment)} — {html.escape(readiness_rationale)}", body_style))
    story.append(Paragraph("Educational FIN 439 decision support only. Not automated investment advice.", meta_style))

    doc.build(story)
    return buf.getvalue()
