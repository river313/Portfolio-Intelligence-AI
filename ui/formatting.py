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


def _sanitize_pdf_text(text: Any) -> str:
    """Normalize WinAnsi-unsupported Unicode (em-dashes, arrows, curly quotes, math symbols) cleanly."""
    if text is None:
        return ""
    s = str(text)
    repls = {
        "\u2014": " -- ",
        "\u2013": "-",
        "\u2011": "-",
        "\u2212": "-",
        "\u2192": "->",
        "\u2190": "<-",
        "\u201c": '"',
        "\u201d": '"',
        "\u2018": "'",
        "\u2019": "'",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u00b1": "+/-",
        "\u00d7": "x",
        "\u2248": "~",
        "\u2022": "*",
        "\u2026": "...",
        "\u00a0": " ",
    }
    for k, v in repls.items():
        s = s.replace(k, v)
    # Replace internal developer rule codes with clear plain-English names in PDF output
    rule_clean = {
        "M1_FULL_INVESTMENT": "Full Investment Allocation",
        "M2_LONG_ONLY": "No Short / Leverage Constraint",
        "M3_MIN_CASH": "Minimum Cash Floor",
        "M4_RESERVE_FLOOR": "Reserve Sleeve Floor",
        "M5_LIQUIDITY": "5-Day Liquidity Floor",
        "M6_DIRECT_ISSUER_CAP": "Direct Single-Issuer Limit",
        "M7_LOOKTHROUGH_ISSUER": "ETF Look-Through Audit",
        "M8_EQUITY_CAP": "Maximum Equity Exposure",
        "M9_SECTOR_CAP": "Maximum Sector Cap",
        "O1_MAX_VOL": "Volatility Target Ceiling",
        "O2_RETURN_HURDLE": "Target Net Return Objective",
        "O3_SCENARIO_LOSS": "Downside Scenario Loss Alert",
        "O4_TURNOVER_CAP": "Portfolio Turnover Guideline",
        "`trade_impact` is null": "No trade simulation has been run",
        "trade_impact is null": "No trade simulation has been run",
        "`trade_impact`": "trade simulation",
        "trade_impact": "trade simulation",
        "`stress_result` is null": "No stress test has been run",
        "stress_result is null": "No stress test has been run",
        "`stress_result`": "stress test",
        "stress_result": "stress test",
        "`corporate_research`": "corporate research",
        "corporate_research": "corporate research",
        "(M7)": "(ETF Look-Through)",
        "(O3)": "(Scenario Loss Limit)",
    }
    for code, label in rule_clean.items():
        s = s.replace(code, label)
    s = s.replace("`", "")
    return s.encode("latin-1", errors="replace").decode("latin-1")


def _md_inline_to_rl(text: str) -> str:
    """Escape HTML and convert **bold** safely for ReportLab Paragraphs."""
    escaped = html.escape(_sanitize_pdf_text(text))
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)


def _build_pdf_portfolio_charts(holdings_rows: List[Dict[str, Any]], total_width: float) -> Optional[Any]:
    """Build native ReportLab vector donut + weight-vs-risk bar charts cleanly without external tools."""
    try:
        from reportlab.graphics.charts.barcharts import VerticalBarChart
        from reportlab.graphics.charts.legends import Legend
        from reportlab.graphics.charts.piecharts import Pie
        from reportlab.graphics.shapes import Circle, Drawing, String
        from reportlab.lib import colors
        from reportlab.platypus import Table, TableStyle
    except Exception:
        return None

    active_rows = [r for r in holdings_rows if str(r.get("Ticker", "")).upper() != "TOTAL"]
    if not active_rows:
        return None

    palette = [
        colors.HexColor("#3B82F6"),
        colors.HexColor("#14B8A6"),
        colors.HexColor("#64748B"),
        colors.HexColor("#F59E0B"),
        colors.HexColor("#475569"),
        colors.HexColor("#8B5CF6"),
    ]

    # Left: Allocation Donut Drawing
    half_w = (total_width - 10) / 2.0
    d1 = Drawing(half_w, 158)
    d1.add(String(0, 145, "Portfolio Allocation by Position (%)", fontName="Helvetica-Bold", fontSize=8.5, fillColor=colors.HexColor("#0F172A")))
    pie = Pie()
    pie.x = 10
    pie.y = 22
    pie.width = 96
    pie.height = 96
    pie.data = [max(0.01, float(r.get("weight_num", 0.0))) for r in active_rows]
    pie.labels = None
    pie.slices.strokeColor = colors.white
    pie.slices.strokeWidth = 1.2
    for idx in range(len(active_rows)):
        pie.slices[idx].fillColor = palette[idx % len(palette)]
    d1.add(pie)
    d1.add(Circle(pie.x + pie.width / 2.0, pie.y + pie.height / 2.0, 25, fillColor=colors.white, strokeColor=colors.white))

    leg = Legend()
    leg.x = 122
    leg.y = 112
    leg.fontName = "Helvetica"
    leg.fontSize = 7.4
    leg.dx = 7
    leg.dy = 7
    leg.yGap = 3.5
    leg.columnMaximum = 8
    leg.alignment = "right"
    leg.colorNamePairs = [
        (palette[idx % len(palette)], f"{r['Ticker']} ({float(r.get('weight_num', 0.0)):.1f}%)")
        for idx, r in enumerate(active_rows)
    ]
    d1.add(leg)

    # Right: Capital Weight vs Risk Contribution Grouped Bar Chart
    risk_rows = [r for r in active_rows if str(r.get("Ticker", "")).upper() != "CASH"]
    d2 = Drawing(half_w, 158)
    d2.add(String(0, 145, "Capital Weight vs. Risk Share (%)", fontName="Helvetica-Bold", fontSize=8.5, fillColor=colors.HexColor("#0F172A")))
    if risk_rows:
        bc = VerticalBarChart()
        bc.x = 26
        bc.y = 26
        bc.width = half_w - 36
        bc.height = 100
        bc.data = [
            [float(r.get("weight_num", 0.0)) for r in risk_rows],
            [float(r.get("risk_num", 0.0)) for r in risk_rows],
        ]
        bc.categoryAxis.categoryNames = [str(r["Ticker"]) for r in risk_rows]
        bc.categoryAxis.labels.fontSize = 7.5
        bc.valueAxis.valueMin = 0
        max_y = max(max(bc.data[0]), max(bc.data[1]), 10.0)
        bc.valueAxis.valueMax = round(max_y * 1.18, 0)
        bc.valueAxis.labels.fontSize = 7
        bc.bars[0].fillColor = colors.HexColor("#3B82F6")
        bc.bars[1].fillColor = colors.HexColor("#F59E0B")
        bc.groupSpacing = 8
        bc.barSpacing = 2
        d2.add(bc)
        d2.add(String(half_w - 110, 132, "Blue: Weight  |  Amber: Risk Share", fontName="Helvetica", fontSize=6.8, fillColor=colors.HexColor("#475569")))

    chart_tbl = Table([[d1, d2]], colWidths=[half_w + 4, half_w + 4])
    chart_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return chart_tbl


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
    holdings_rows: Optional[List[Dict[str, Any]]] = None,
) -> Optional[bytes]:
    """
    Generate a clean paginated institutional committee PDF using pure ReportLab
    (WinAnsi-safe typography, 100%-reconciled holdings including Cash, embedded charts,
    separated portfolio vs. system readiness assessments, and educational disclaimer).
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None

    buf = io.BytesIO()
    margin = 44
    printable_w = letter[0] - (2 * margin)

    def _draw_footer(canvas_obj, doc_obj):
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 7.8)
        canvas_obj.setFillColor(colors.HexColor("#64748B"))
        canvas_obj.drawString(
            margin,
            26,
            "Dumont AI Advisor | Portfolio Intelligence AI (FIN 43900 Capstone) | Educational Decision Support Only",
        )
        canvas_obj.drawRightString(letter[0] - margin, 26, f"Page {doc_obj.page}")
        canvas_obj.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=44,
        bottomMargin=44,
        title=_sanitize_pdf_text(title),
    )
    styles = getSampleStyleSheet()
    eyebrow_style = ParagraphStyle("PIEyebrow", parent=styles["Normal"], fontSize=8, leading=10, textColor=colors.HexColor("#3B82F6"), spaceAfter=2)
    h1 = ParagraphStyle("PIH1", parent=styles["Heading1"], fontSize=14.5, leading=18, spaceAfter=3, textColor=colors.HexColor("#0B1220"), keepWithNext=True)
    h2 = ParagraphStyle("PIH2", parent=styles["Heading2"], fontSize=11, leading=14, spaceBefore=8, spaceAfter=3, textColor=colors.HexColor("#1E3A8A"), keepWithNext=True)
    h3 = ParagraphStyle("PIH3", parent=styles["Heading3"], fontSize=9.6, leading=12.5, spaceBefore=5, spaceAfter=2, textColor=colors.HexColor("#1E293B"), keepWithNext=True)
    meta_style = ParagraphStyle("PIMeta", parent=styles["Normal"], fontSize=8.2, leading=11, textColor=colors.HexColor("#475569"), spaceAfter=1.5)
    body_style = ParagraphStyle("PIBody", parent=styles["Normal"], fontSize=9.1, leading=12.8, spaceAfter=3.5, textColor=colors.HexColor("#0F172A"))
    bullet_style = ParagraphStyle("PIBullet", parent=body_style, leftIndent=12, firstLineIndent=-7, spaceAfter=2.5)
    cell_hdr = ParagraphStyle("PICellH", parent=styles["Normal"], fontSize=7.9, leading=10, textColor=colors.white)
    cell_body = ParagraphStyle("PICellB", parent=styles["Normal"], fontSize=7.9, leading=10, textColor=colors.HexColor("#0F172A"))

    def _auto_col_widths(rows_raw: List[List[str]]) -> List[float]:
        ncols = max((len(r) for r in rows_raw), default=1)
        scores = [8.0] * ncols
        for r in rows_raw[:15]:
            for idx in range(min(ncols, len(r))):
                scores[idx] = max(scores[idx], min(44.0, len(str(r[idx])) + 2.0))
        tot_s = sum(scores) or float(ncols)
        raw_w = [max(printable_w * 0.11, min(printable_w * 0.48, printable_w * (sc / tot_s))) for sc in scores]
        scale = printable_w / sum(raw_w)
        return [w * scale for w in raw_w]

    def _make_table(rows_raw: List[List[str]], col_widths: Optional[List[float]] = None) -> Table:
        ncols = max((len(r) for r in rows_raw), default=1)
        widths = col_widths or _auto_col_widths(rows_raw)
        data_cells = []
        for r_i, row in enumerate(rows_raw):
            st_use = cell_hdr if r_i == 0 else cell_body
            padded = row + [""] * (ncols - len(row))
            data_cells.append([Paragraph(_md_inline_to_rl(str(c)), st_use) for c in padded[:ncols]])
        tbl = Table(data_cells, colWidths=widths, repeatRows=1, splitByRow=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#FFFFFF"), colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ]
            )
        )
        return tbl

    story: List[Any] = [
        Paragraph("DUMONT AI ADVISOR  |  PORTFOLIO INTELLIGENCE AI (FIN 43900 CAPSTONE)", eyebrow_style),
        Paragraph(html.escape(_sanitize_pdf_text(title)), h1),
        Paragraph(html.escape(_sanitize_pdf_text(subtitle)), meta_style),
    ]
    for m in meta_lines:
        clean_m = _sanitize_pdf_text(m)
        if clean_m.strip():
            story.append(Paragraph(html.escape(clean_m), meta_style))
    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=0.8, color=colors.HexColor("#3B82F6")))
    story.append(Spacer(1, 6))

    if summary_metrics:
        story.append(Paragraph("Key Verified Portfolio Metrics", h2))
        met_rows = [["Metric", "Verified Engine Value"]] + [[str(k), str(v)] for k, v in summary_metrics]
        story.append(_make_table(met_rows, col_widths=[printable_w * 0.52, printable_w * 0.48]))
        story.append(Spacer(1, 6))

    if holdings_rows:
        story.append(Paragraph("Portfolio Holdings & Cash Reconciliation (100.00% Total)", h2))
        h_tbl = [["Ticker", "Security / Sleeve", "Asset Class", "Shares", "Price", "Market Value", "Weight", "Risk Share"]]
        for hr in holdings_rows:
            h_tbl.append(
                [
                    str(hr.get("Ticker", "")),
                    str(hr.get("Name", "")),
                    str(hr.get("Asset Class", "")),
                    str(hr.get("Shares", "")),
                    str(hr.get("Price", "")),
                    str(hr.get("Market Value", "")),
                    str(hr.get("Weight", "")),
                    str(hr.get("Risk Share", "")),
                ]
            )
        story.append(
            _make_table(
                h_tbl,
                col_widths=[
                    printable_w * 0.09,
                    printable_w * 0.25,
                    printable_w * 0.12,
                    printable_w * 0.10,
                    printable_w * 0.10,
                    printable_w * 0.14,
                    printable_w * 0.10,
                    printable_w * 0.10,
                ],
            )
        )
        story.append(Spacer(1, 6))
        charts_tbl = _build_pdf_portfolio_charts(holdings_rows, printable_w)
        if charts_tbl is not None:
            story.append(charts_tbl)
            story.append(Spacer(1, 6))

    story.append(Paragraph("Plain-Language Executive Overview", h2))
    story.append(Paragraph(_md_inline_to_rl(beginner_summary), body_style))

    if mandate_rows:
        story.append(Paragraph("Active Policy & Investment Restrictions", h2))
        m_tbl = [["Restriction", "Category", "Actual", "Threshold", "Status"]]
        cat_clean = {"MANDATORY": "Mandatory", "OBJECTIVE_PREFERENCE": "Objective", "LOOKTHROUGH_AUDIT": "Look-Through"}
        for mr in mandate_rows:
            raw_cat = str(mr.get("Category") or mr.get("category") or "")
            m_tbl.append(
                [
                    str(mr.get("Restriction") or mr.get("name") or ""),
                    cat_clean.get(raw_cat, raw_cat),
                    str(mr.get("Actual Value") if mr.get("Actual Value") is not None else (mr.get("actual") or "Unavailable")),
                    str(mr.get("Required Threshold") if mr.get("Required Threshold") is not None else (mr.get("limit") or "N/A")),
                    str(mr.get("Status") or mr.get("status") or ""),
                ]
            )
        story.append(
            _make_table(
                m_tbl,
                col_widths=[printable_w * 0.31, printable_w * 0.16, printable_w * 0.17, printable_w * 0.20, printable_w * 0.16],
            )
        )
        story.append(Spacer(1, 6))

    # Parse Markdown body cleanly without inserting consecutive blank spacers
    md_lines = _sanitize_pdf_text(markdown_body).splitlines()
    i = 0
    last_was_spacer = False
    while i < len(md_lines):
        line = md_lines[i].strip()
        if not line:
            if not last_was_spacer:
                story.append(Spacer(1, 2.5))
                last_was_spacer = True
            i += 1
            continue
        last_was_spacer = False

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
                story.append(Spacer(1, 4))
                last_was_spacer = True
            continue

        if line.startswith("###"):
            story.append(Paragraph(_md_inline_to_rl(line.lstrip("#").strip()), h3))
        elif line.startswith("#"):
            story.append(Paragraph(_md_inline_to_rl(line.lstrip("#").strip()), h2))
        elif line.startswith(("- ", "* ")):
            story.append(Paragraph(f"* {_md_inline_to_rl(line[2:].strip())}", bullet_style))
        else:
            story.append(Paragraph(_md_inline_to_rl(line), body_style))
        i += 1

    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#CBD5E1")))
    story.append(Paragraph("Separated Governance Assessments (Subject to Elliot's Explicit Judgment)", h2))
    story.append(Paragraph(f"<b>1. Portfolio Investment Readiness &amp; Compliance:</b> {_md_inline_to_rl(action_assessment)}", body_style))
    story.append(Paragraph(f"<b>2. Analytical System Readiness:</b> <b>{html.escape(_sanitize_pdf_text(readiness_assessment))}</b> -- {_md_inline_to_rl(readiness_rationale)}", body_style))
    story.append(
        Paragraph(
            "Academic &amp; Educational Disclaimer: Prepared by Elliot Rivera for FIN 43900 at Purdue University. "
            "Dumont AI Advisor is not a licensed investment adviser, does not execute real securities transactions, "
            "and requires explicit human committee review and fee-adjusted trade simulation prior to any portfolio action.",
            meta_style,
        )
    )

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    return buf.getvalue()


def build_report_holdings_rows(analytics: Dict[str, Any], universe: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build 100%-reconciled holdings + Cash + Total rows for Reports & PDF charts/tables."""
    rows: List[Dict[str, Any]] = []
    risk_c = analytics.get("risk_contributions_pct", {})
    for pos in analytics.get("positions", []):
        tk = pos["ticker"]
        meta = universe.get(tk)
        name = meta.name if meta else tk
        rows.append(
            {
                "Ticker": tk,
                "Name": name,
                "Asset Class": str(pos["asset_class"]).replace("_", " ").title(),
                "Shares": fmt_shares(pos["quantity"], 2),
                "Price": fmt_currency(pos["unadj_price"], 2),
                "Market Value": fmt_currency(pos["market_value"], 2),
                "Weight": fmt_pct(pos["weight_pct"]),
                "Risk Share": fmt_pct(risk_c.get(tk, 0.0)),
                "weight_num": float(pos["weight_pct"]),
                "risk_num": float(risk_c.get(tk, 0.0)),
            }
        )
    rows.append(
        {
            "Ticker": "CASH",
            "Name": "Cash & Equivalents",
            "Asset Class": "Cash",
            "Shares": "--",
            "Price": "$1.00",
            "Market Value": fmt_currency(analytics["cash_balance"], 2),
            "Weight": fmt_pct(analytics["cash_weight_pct"]),
            "Risk Share": "0.00%",
            "weight_num": float(analytics["cash_weight_pct"]),
            "risk_num": 0.0,
        }
    )
    rows.append(
        {
            "Ticker": "TOTAL",
            "Name": "Total Portfolio (Reconciled)",
            "Asset Class": "--",
            "Shares": "--",
            "Price": "--",
            "Market Value": fmt_currency(analytics["total_value"], 2),
            "Weight": "100.00%",
            "Risk Share": "100.00%",
            "weight_num": 100.0,
            "risk_num": 100.0,
        }
    )
    return rows
