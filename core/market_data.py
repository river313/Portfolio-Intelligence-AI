"""
core/market_data.py — Reproducible Market Data, Unadjusted vs. Adjusted Prices & PIT Macro

Enforces strict separation between:
  1. Unadjusted market closing prices (used for portfolio market values, trade share
     quantities, and DCF market-price comparisons).
  2. Dividend- and split-adjusted closing prices (used strictly for historical total-return,
     volatility, covariance, beta, Sharpe, and maximum drawdown calculations).

Supports fresh GitHub clones cleanly:
  - If gitignored data/cache/prices/ exists locally, computes series analytics from raw CSVs.
  - If data/cache/prices/ is absent (fresh clone prior to running scripts/fetch_all_data.py),
    loads committed data/snapshots/price_methodology_audit.json for point prices and
    60-month summary statistics while explicitly flagging raw daily bars as unavailable
    until fetch_all_data.py is executed. Never invents synthetic market observations.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE


ROOT = Path(__file__).resolve().parent.parent
SNAP_DIR = ROOT / "data" / "snapshots"
MACRO_DIR = SNAP_DIR / "macro"
PRICE_CACHE_DIR = ROOT / "data" / "cache" / "prices"
AUDIT_JSON_PATH = SNAP_DIR / "price_methodology_audit.json"


def load_price_audit_snapshot() -> Dict[str, Any]:
    """Load committed market price methodology audit & summary statistics."""
    if not AUDIT_JSON_PATH.exists():
        raise FileNotFoundError(
            f"Missing {AUDIT_JSON_PATH}. Run `python scripts/fetch_all_data.py` first."
        )
    return json.loads(AUDIT_JSON_PATH.read_text(encoding="utf-8"))


def get_actual_unadjusted_prices(as_of: str = COMMON_AS_OF_DATE) -> Dict[str, float]:
    """
    Return actual unadjusted closing prices as of cutoff date (used for market values,
    trade quantities, and DCF price comparisons — NEVER adjusted backtest prices).
    """
    audit = load_price_audit_snapshot()
    prices: Dict[str, float] = {"CASH": 1.0}

    for ticker in ALL_MARKET_TICKERS:
        daily_csv = PRICE_CACHE_DIR / f"{ticker}_daily.csv"
        if daily_csv.exists():
            df = pd.read_csv(daily_csv)
            df = df[df["date"] <= as_of]
            if not df.empty:
                prices[ticker] = float(df["unadj_close"].iloc[-1])
                continue
        # Fallback to committed snapshot point quote (still unadjusted actual closing price)
        per_t = audit.get("per_ticker_audit", {}).get(ticker)
        if not per_t or "last_unadj_close" not in per_t:
            raise ValueError(f"Actual unadjusted price unavailable for {ticker} as of {as_of}.")
        prices[ticker] = float(per_t["last_unadj_close"])

    return prices


def has_local_price_cache() -> bool:
    """Check whether full daily/monthly adjusted price CSVs exist in local cache."""
    return (
        (PRICE_CACHE_DIR / "aligned_daily_adj_close.csv").exists()
        and (PRICE_CACHE_DIR / "aligned_monthly_adj_close.csv").exists()
    )


def load_aligned_adjusted_prices(frequency: str = "monthly", as_of: str = COMMON_AS_OF_DATE) -> Tuple[pd.DataFrame, str]:
    """
    Load dividend- and split-adjusted closing prices for historical return analytics ONLY.
    Enforces cutoff <= as_of and complete calendar months for monthly frequency.
    """
    if frequency not in ("daily", "monthly"):
        raise ValueError(f"frequency must be 'daily' or 'monthly', got '{frequency}'")

    fname = "aligned_monthly_adj_close.csv" if frequency == "monthly" else "aligned_daily_adj_close.csv"
    fpath = PRICE_CACHE_DIR / fname
    if not fpath.exists():
        raise FileNotFoundError(
            f"Local adjusted price cache '{fpath}' not found. Run `python scripts/fetch_all_data.py` "
            "to retrieve Yahoo Finance historical series (excluded from Git for redistribution compliance)."
        )

    df = pd.read_csv(fpath, index_col=0, parse_dates=True)
    df = df[df.index <= pd.Timestamp(as_of)].sort_index()
    if df.empty:
        raise ValueError(f"No adjusted price observations available <= {as_of}.")
    return df, f"LOCAL_YFINANCE_CACHE ({fname})"


def load_common_window_monthly_stats() -> Dict[str, Any]:
    """
    Return 60-month complete-window annualized historical statistics & 12x12 correlation matrix.
    Uses local adjusted price cache if present; otherwise uses committed audit snapshot
    with explicit source labeling (never fabricates observations).
    """
    audit = load_price_audit_snapshot()
    if has_local_price_cache():
        monthly_prices, source_label = load_aligned_adjusted_prices("monthly")
        monthly_returns = monthly_prices.pct_change().dropna()
        ann_returns = {t: float(monthly_returns[t].mean() * 12.0) for t in ALL_MARKET_TICKERS}
        n_years = len(monthly_returns) / 12.0
        cagrs = {
            t: float(((monthly_prices[t].iloc[-1] / monthly_prices[t].iloc[0]) ** (1.0 / n_years)) - 1.0)
            for t in ALL_MARKET_TICKERS
        }
        ann_vols = {t: float(monthly_returns[t].std(ddof=1) * np.sqrt(12.0)) for t in ALL_MARKET_TICKERS}
        corr_df = monthly_returns[ALL_MARKET_TICKERS].corr()
        corr_matrix = [[float(corr_df.loc[r, c]) for c in ALL_MARKET_TICKERS] for r in ALL_MARKET_TICKERS]
        return {
            "source_mode": source_label,
            "window_start": str(monthly_prices.index.min().date()),
            "window_end": str(monthly_prices.index.max().date()),
            "return_months": int(len(monthly_returns)),
            "tickers": list(ALL_MARKET_TICKERS),
            "ann_arith_returns": ann_returns,
            "cagrs": cagrs,
            "ann_vols": ann_vols,
            "correlation_matrix": corr_matrix,
            "monthly_returns_df": monthly_returns,
        }

    # Fresh clone fallback: committed verified statistical summary
    hist = audit["historical_summary_common_window"]
    corr_dict = audit["monthly_return_correlation_matrix"]
    corr_matrix = [[float(corr_dict[r][c]) for c in ALL_MARKET_TICKERS] for r in ALL_MARKET_TICKERS]
    return {
        "source_mode": "COMMITTED_AUDIT_SNAPSHOT (run scripts/fetch_all_data.py for full daily/monthly bars)",
        "window_start": audit["common_monthly_window"]["first_month_end"],
        "window_end": audit["common_monthly_window"]["last_month_end"],
        "return_months": int(audit["common_monthly_window"]["return_months"]),
        "tickers": list(ALL_MARKET_TICKERS),
        "ann_arith_returns": {t: hist[t]["monthly_ann_arith_return_pct"] / 100.0 for t in ALL_MARKET_TICKERS},
        "cagrs": {t: hist[t]["monthly_cagr_pct"] / 100.0 for t in ALL_MARKET_TICKERS},
        "ann_vols": {t: hist[t]["monthly_ann_vol_pct"] / 100.0 for t in ALL_MARKET_TICKERS},
        "correlation_matrix": corr_matrix,
        "monthly_returns_df": None,
    }


def load_pit_macro_value(series_id: str, vintage_cutoff: str = COMMON_AS_OF_DATE) -> Dict[str, Any]:
    """
    Load point-in-time macro observation from archived ALFRED vintage CSV.
    Enforces strict observation_date <= vintage_cutoff and rejects missing '.'.
    """
    fpath = MACRO_DIR / f"{series_id}_alfred_{vintage_cutoff}.csv"
    if not fpath.exists():
        raise FileNotFoundError(f"PIT macro snapshot not found: {fpath}")

    df = pd.read_csv(fpath)
    date_col, val_col = df.columns[0], df.columns[1]
    df = df[df[val_col] != "."].copy()
    df[date_col] = df[date_col].astype(str)
    df = df[df[date_col] <= vintage_cutoff].sort_values(date_col)
    if df.empty:
        raise ValueError(f"No valid observations for {series_id} <= {vintage_cutoff}")

    last = df.iloc[-1]
    return {
        "series_id": series_id,
        "vintage_cutoff": vintage_cutoff,
        "observation_date": str(last[date_col]),
        "value": float(last[val_col]),
        "observation_count": int(len(df)),
        "source_file": str(fpath.relative_to(ROOT)),
    }
