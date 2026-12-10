"""
ui/charts.py — Institutional Plotly Financial Visualizations

All charts use the Midnight Navy / Graphite / Electric Blue palette, crisp typography,
clean hover labels, and explicit guardrails for missing or all-cash edge cases.
"""

from __future__ import annotations

from typing import Any, Dict, List

import plotly.graph_objects as go

from ui.theme import COLORS

SERIES_PALETTE = [
    "#3B82F6",  # Electric Blue
    "#22C55E",  # Positive Green
    "#F59E0B",  # Amber
    "#38BDF8",  # Sky
    "#A855F7",  # Violet
    "#EC4899",  # Pink
    "#14B8A6",  # Teal
    "#94A3B8",  # Slate
]


def _apply_layout(fig: go.Figure, title: str = "", height: int = 340) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color=COLORS["text_primary"]), x=0.0, xanchor="left") if title else None,
        height=height,
        margin=dict(l=16, r=16, t=42 if title else 16, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(17, 24, 39, 0.45)",
        font=dict(family="Inter, Segoe UI, sans-serif", color=COLORS["text_secondary"], size=12),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=COLORS["text_secondary"], size=11),
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
        ),
        hoverlabel=dict(bgcolor=COLORS["bg_elevated"], bordercolor=COLORS["accent"], font=dict(color=COLORS["text_primary"])),
    )
    fig.update_xaxes(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.2)")
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.12)", zerolinecolor="rgba(148,163,184,0.2)")
    return fig


def chart_portfolio_allocation(analytics: Dict[str, Any]) -> go.Figure:
    """Donut chart of holdings and cash weights with portfolio summary in center."""
    weights = analytics.get("weights", {})
    items = [(k, v * 100.0) for k, v in weights.items() if v > 1e-6]
    items.sort(key=lambda x: x[1], reverse=True)
    if not items:
        items = [("CASH", 100.0)]
    labels = [x[0] for x in items]
    values = [round(x[1], 2) for x in items]
    total_val = float(analytics.get("total_value") or 0.0)
    if total_val >= 1_000_000:
        center_val = f"${total_val / 1_000_000:.2f}M".replace(".00M", "M")
    elif total_val >= 1_000:
        center_val = f"${total_val / 1_000:,.0f}K"
    else:
        center_val = f"${total_val:,.0f}"
    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.62,
                marker=dict(colors=SERIES_PALETTE[: len(labels)], line=dict(color=COLORS["bg_canvas"], width=2)),
                textinfo="label+percent",
                textfont=dict(color=COLORS["text_primary"], size=11),
                hovertemplate="<b>%{label}</b><br>Weight: %{value:.2f}%<extra></extra>",
            )
        ]
    )
    fig.add_annotation(
        text=f"<b>{center_val}</b><br><span style='font-size:11px;color:#94A3B8'>{len(items)} positions</span>",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=16, color=COLORS["text_primary"]),
    )
    return _apply_layout(fig, "Portfolio Allocation by Position", height=320)


def chart_asset_class_allocation(analytics: Dict[str, Any]) -> go.Figure:
    """Horizontal bar breakdown of asset classes (cash, bonds, credit, equity)."""
    raw = analytics.get("asset_class_allocation_pct", {})
    labels_map = {
        "cash": "Cash & Equivalents",
        "sovereign_short": "Short Treasury (SHV)",
        "sovereign_bond": "Treasury Bonds (IEF)",
        "ig_credit": "IG Corporate Bonds (LQD)",
        "equity": "Equities & Equity ETFs",
    }
    items = [(labels_map.get(k, k), float(v)) for k, v in raw.items() if float(v) > 1e-4]
    items.sort(key=lambda x: x[1])
    if not items:
        items = [("Cash & Equivalents", 100.0)]
    fig = go.Figure(
        data=[
            go.Bar(
                x=[x[1] for x in items],
                y=[x[0] for x in items],
                orientation="h",
                marker_color=COLORS["accent"],
                text=[f"{x[1]:.1f}%" for x in items],
                textposition="outside",
                textfont=dict(color=COLORS["text_primary"]),
                hovertemplate="%{y}: %{x:.2f}%<extra></extra>",
            )
        ]
    )
    fig.update_xaxes(title="Weight (%)", range=[0, max([x[1] for x in items] + [20]) * 1.18])
    return _apply_layout(fig, "Asset Class Exposure", height=320)


def chart_weight_vs_risk_contribution(analytics: Dict[str, Any]) -> go.Figure:
    """Grouped horizontal bar comparing Capital Weight (%) vs Risk Contribution (%) for risky holdings."""
    weights = analytics.get("weights", {})
    rc = analytics.get("risk_contributions_pct", {})
    tickers = [t for t in rc.keys() if weights.get(t, 0.0) > 1e-6 or abs(rc.get(t, 0.0)) > 1e-4]
    if not tickers:
        fig = go.Figure()
        fig.add_annotation(text="No risky market holdings — 100% Cash carries 0% modeled price volatility.", showarrow=False, font=dict(color=COLORS["text_secondary"]))
        return _apply_layout(fig, "Weight vs. Risk Contribution", height=320)

    tickers.sort(key=lambda t: float(rc.get(t, 0.0)))
    w_vals = [round(weights.get(t, 0.0) * 100.0, 2) for t in tickers]
    r_vals = [round(rc.get(t, 0.0), 2) for t in tickers]
    fig = go.Figure(
        data=[
            go.Bar(name="Capital Weight (%)", y=tickers, x=w_vals, orientation="h", marker_color=COLORS["accent"], hovertemplate="%{y} Weight: %{x:.2f}%<extra></extra>"),
            go.Bar(name="Risk Contribution (%)", y=tickers, x=r_vals, orientation="h", marker_color=COLORS["warning"], hovertemplate="%{y} Risk Share: %{x:.2f}%<extra></extra>"),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_xaxes(title="Share (%)", range=[0, max(w_vals + r_vals + [10.0]) * 1.18])
    return _apply_layout(fig, "Capital Weight vs. Modeled Variance Contribution", height=max(290, 68 * len(tickers) + 100))


def chart_historical_performance(series: Dict[str, Any]) -> go.Figure:
    """Cumulative Base-100 wealth index curve (Portfolio vs Benchmark) when cache exists."""
    fig = go.Figure()
    if not series.get("available"):
        fig.add_annotation(
            text=series.get("note", "Historical monthly wealth series unavailable."),
            showarrow=False,
            font=dict(color=COLORS["text_secondary"], size=12),
        )
        return _apply_layout(fig, "60-Month Constant-Weight Cumulative Wealth (Base 100)", height=330)

    dates = series["dates"]
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=series["portfolio_wealth"],
            mode="lines",
            name="Active Portfolio Mix",
            line=dict(color=COLORS["accent"], width=2.4),
            hovertemplate="%{x}<br>Portfolio Index: %{y:.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=series["benchmark_wealth"],
            mode="lines",
            name=f"Benchmark ({series.get('benchmark_ticker', 'SPY')})",
            line=dict(color=COLORS["text_secondary"], width=1.8, dash="dot"),
            hovertemplate="%{x}<br>Benchmark Index: %{y:.2f}<extra></extra>",
        )
    )
    fig.update_yaxes(title="Growth of $100")
    return _apply_layout(fig, f"60-Month Constant-Weight Wealth Index ({series.get('window', '')})", height=340)


def chart_correlation_heatmap(analytics: Dict[str, Any]) -> go.Figure:
    """Pairwise correlation heatmap among held risky securities."""
    tickers = analytics.get("held_market_tickers", [])
    corr = analytics.get("held_correlation_matrix", {})
    if len(tickers) < 2:
        fig = go.Figure()
        fig.add_annotation(
            text="Hold at least two non-cash market positions to view pairwise return correlations.",
            showarrow=False,
            font=dict(color=COLORS["text_secondary"]),
        )
        return _apply_layout(fig, "60-Month Return Correlation Matrix", height=320)

    z = [[round(float(corr.get(r, {}).get(c, 1.0 if r == c else 0.0)), 2) for c in tickers] for r in tickers]
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=tickers,
            y=tickers,
            zmin=-1.0,
            zmax=1.0,
            colorscale=[[0.0, "#EF4444"], [0.5, "#1E293B"], [1.0, "#3B82F6"]],
            text=z,
            texttemplate="%{text:.2f}",
            hovertemplate="%{y} vs %{x}: %{z:.2f}<extra></extra>",
        )
    )
    return _apply_layout(fig, "Held Asset Return Correlation (60M Common Window)", height=340)


def chart_valuation_comparison(ticker: str, market_price: float, dcf_data: Dict[str, Any]) -> go.Figure:
    """Bar chart comparing actual unadjusted price vs FCFF intrinsic value."""
    vps = float(dcf_data.get("value_per_share", 0.0))
    labels = ["Market Price (As-Of)", "Base FCFF Intrinsic Value"]
    vals = [market_price, vps]
    colors_bar = [COLORS["text_secondary"], COLORS["positive"] if vps >= market_price else COLORS["negative"]]
    fig = go.Figure(
        data=[
            go.Bar(
                x=labels,
                y=vals,
                marker_color=colors_bar,
                text=[f"${v:,.2f}" for v in vals],
                textposition="outside",
                textfont=dict(color=COLORS["text_primary"]),
                width=0.45,
            )
        ]
    )
    fig.update_yaxes(title="USD per Share", range=[0, max(vals + [1.0]) * 1.25])
    return _apply_layout(fig, f"{ticker} Market Price vs. FCFF Intrinsic Value", height=320)


def chart_projected_fcff(ticker: str, schedule: List[Dict[str, Any]]) -> go.Figure:
    """5-year explicit FCFF and discounted PV bars."""
    years = [f"Year {row['year']}" for row in schedule]
    fcff = [round(float(row["fcff"]), 2) for row in schedule]
    pv = [round(float(row["pv"]), 2) for row in schedule]
    fig = go.Figure(
        data=[
            go.Bar(name="Projected FCFF ($M)", x=years, y=fcff, marker_color=COLORS["accent"]),
            go.Bar(name="Present Value ($M)", x=years, y=pv, marker_color="#38BDF8"),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title="USD Millions")
    return _apply_layout(fig, f"{ticker} Explicit 5-Year FCFF & Present Value", height=320)


def chart_sensitivity_tornado(sens: Dict[str, Any]) -> go.Figure:
    """Tornado range bar chart around base DCF value per share."""
    base = float(sens.get("base_vps", 0.0))
    drivers = sens.get("drivers", {})
    labels_map = {
        "gross_margin": "Gross Margin (+/- 2pp)",
        "revenue_growth_shift": "Revenue Growth (+/- 2pp)",
        "capex_multiplier_0.8_1.2": "CapEx Intensity (0.8x to 1.2x)",
        "wacc_pm_100bps": "WACC (+/- 100 bps)",
        "wacc_pm_200bps": "WACC (+/- 200 bps)",
    }
    rows = []
    for k, vals in drivers.items():
        if vals.get("low") is None or vals.get("high") is None:
            continue
        rows.append((labels_map.get(k, k), float(vals["low"]), float(vals["high"]), float(vals.get("span", 0.0))))
    rows.sort(key=lambda r: r[3])

    fig = go.Figure()
    for name, low, high, _ in rows:
        fig.add_trace(
            go.Bar(
                y=[name],
                x=[high - low],
                base=[low],
                orientation="h",
                marker_color=COLORS["accent"],
                showlegend=False,
                hovertemplate=f"<b>{name}</b><br>Low: ${low:,.2f}<br>High: ${high:,.2f}<extra></extra>",
            )
        )
    fig.add_vline(x=base, line_dash="dash", line_color=COLORS["warning"], annotation_text=f"Base ${base:,.2f}")
    fig.update_xaxes(title="Intrinsic Value per Share ($)")
    return _apply_layout(fig, f"{sens.get('ticker', '')} One-Factor Valuation Sensitivity", height=330)


def chart_before_after_weights(
    pre_analytics: Dict[str, Any],
    post_analytics: Dict[str, Any],
    title: str = "Portfolio Weights: Before vs. After Trade",
) -> go.Figure:
    """Grouped bar chart comparing Pre vs Post portfolio weights (%)."""
    pre_w = pre_analytics.get("weights", {})
    post_w = post_analytics.get("weights", {})
    tickers = sorted(set(pre_w.keys()) | set(post_w.keys()), key=lambda t: post_w.get(t, 0.0), reverse=True)
    tickers = [t for t in tickers if pre_w.get(t, 0.0) > 1e-6 or post_w.get(t, 0.0) > 1e-6]

    pre_lbl = "Before (%)" if "Trade" not in title else "Pre-Trade (%)"
    post_lbl = "After (%)" if "Trade" not in title else "Post-Trade (%)"
    fig = go.Figure(
        data=[
            go.Bar(name=pre_lbl, x=tickers, y=[round(pre_w.get(t, 0.0) * 100.0, 2) for t in tickers], marker_color=COLORS["text_secondary"]),
            go.Bar(name=post_lbl, x=tickers, y=[round(post_w.get(t, 0.0) * 100.0, 2) for t in tickers], marker_color=COLORS["accent"]),
        ]
    )
    fig.update_layout(barmode="group")
    fig.update_yaxes(title="Portfolio Weight (%)")
    return _apply_layout(fig, title, height=330)


def chart_stress_impacts(stress_result: Dict[str, Any]) -> go.Figure:
    """Dollar valuation impact by position from corporate-to-portfolio stress."""
    impacts = stress_result.get("position_impacts", [])
    if not impacts:
        fig = go.Figure()
        fig.add_annotation(text="No position-level stress impacts to display.", showarrow=False, font=dict(color=COLORS["text_secondary"]))
        return _apply_layout(fig, "Position Stress Impact ($)", height=300)

    tickers = [row["ticker"] for row in impacts]
    dollars = [round(float(row["dollar_impact"]), 2) for row in impacts]
    bar_colors = [COLORS["positive"] if d >= 0 else COLORS["negative"] for d in dollars]
    fig = go.Figure(
        data=[
            go.Bar(
                x=tickers,
                y=dollars,
                marker_color=bar_colors,
                text=[f"${d:+,.0f}" for d in dollars],
                textposition="outside",
                textfont=dict(color=COLORS["text_primary"]),
                hovertemplate="%{x}: %{y:$,.2f}<extra></extra>",
            )
        ]
    )
    fig.update_yaxes(title="Dollar Impact ($)")
    return _apply_layout(fig, "Scenario Impact by Portfolio Position", height=320)


def chart_withdrawal_sensitivity(sens_rows: List[Dict[str, Any]]) -> go.Figure:
    """Plot withdrawal amount against post-withdrawal expected dollar gain and annualized volatility."""
    valid_rows = [r for r in sens_rows if r.get("status") == "OK"]
    if not valid_rows:
        fig = go.Figure()
        fig.add_annotation(text="No valid withdrawal sensitivity points available.", showarrow=False, font=dict(color=COLORS["text_secondary"]))
        return _apply_layout(fig, "Withdrawal Sensitivity Analysis", height=300)

    labels = [f"${r['withdrawal_usd']:,.0f}" for r in valid_rows]
    gains = [float(r["expected_dollar_gain_usd"]) for r in valid_rows]
    vols = [float(r["annual_volatility_pct"]) for r in valid_rows]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name="Expected Annual Gain ($)",
            x=labels,
            y=gains,
            marker_color=COLORS["accent"],
            text=[f"${g:,.0f}" for g in gains],
            textposition="outside",
            textfont=dict(color=COLORS["text_primary"]),
            hovertemplate="Withdrawal %{x}<br>Expected Gain: $%{y:,.0f}/yr<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="Annual Volatility (%)",
            x=labels,
            y=vols,
            yaxis="y2",
            mode="lines+markers",
            line=dict(color=COLORS["warning"], width=2.5),
            marker=dict(size=8),
            hovertemplate="Withdrawal %{x}<br>Volatility: %{y:.2f}%<extra></extra>",
        )
    )
    _apply_layout(fig, "Withdrawal Sensitivity: Expected Annual Gain vs. Volatility", height=320)
    fig.update_layout(
        yaxis=dict(title="Expected Annual Gain ($)", gridcolor="rgba(148,163,184,0.12)"),
        yaxis2=dict(
            title="Annual Volatility (%)",
            overlaying="y",
            side="right",
            showgrid=False,
            rangemode="tozero",
            tickfont=dict(color=COLORS["warning"]),
            title_font=dict(color=COLORS["warning"]),
        ),
    )
    return fig
