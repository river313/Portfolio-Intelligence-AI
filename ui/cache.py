"""
ui/cache.py — Reproducible Point-in-Time & Portfolio Signature Caching

Caches deterministic analytics, valuations, and historical series keyed strictly on:
  - active portfolio SHA-256 signature (holdings, shares, prices, cash, constraints)
  - common PIT as_of_date
  - explicit scenario / ticker parameters

Never caches live external news feeds inside PIT model keys and automatically invalidates
whenever any portfolio input or constraint changes.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional

import streamlit as st

from ai.context_builder import compute_portfolio_signature
from core.corporate_dcf import value_company
from core.mandate_engine import evaluate_mandate
from core.models import Portfolio
from core.portfolio_engine import analyze_portfolio, compute_portfolio_historical_series


def portfolio_cache_key(portfolio: Portfolio) -> str:
    return f"{compute_portfolio_signature(portfolio)}:{portfolio.as_of_date}"


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_analyze_inner(cache_key: str, _portfolio: Portfolio) -> Dict[str, Any]:
    return analyze_portfolio(_portfolio)


def cached_analyze_portfolio(portfolio: Portfolio) -> Dict[str, Any]:
    return _cached_analyze_inner(portfolio_cache_key(portfolio), portfolio)


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_historical_inner(cache_key: str, _portfolio: Portfolio) -> Dict[str, Any]:
    return compute_portfolio_historical_series(_portfolio)


def cached_portfolio_historical_series(portfolio: Portfolio) -> Dict[str, Any]:
    return _cached_historical_inner(portfolio_cache_key(portfolio), portfolio)


@st.cache_data(show_spinner=False, max_entries=32)
def cached_value_company(ticker: str, as_of_date: str):
    return value_company(ticker, as_of_date=as_of_date)


@st.cache_data(show_spinner=False, max_entries=64)
def _cached_mandate_inner(
    cache_key: str,
    scenario_loss_pct: Optional[float],
    turnover_pct: Optional[float],
    _portfolio: Portfolio,
    _analytics: Dict[str, Any],
) -> Dict[str, Any]:
    return evaluate_mandate(_portfolio, _analytics, scenario_loss_pct=scenario_loss_pct, turnover_pct=turnover_pct)


def cached_evaluate_mandate(
    portfolio: Portfolio,
    analytics: Dict[str, Any],
    scenario_loss_pct: Optional[float] = None,
    turnover_pct: Optional[float] = None,
) -> Dict[str, Any]:
    return _cached_mandate_inner(
        portfolio_cache_key(portfolio),
        scenario_loss_pct,
        turnover_pct,
        portfolio,
        analytics,
    )


def make_ai_cache_key(task_type: str, portfolio: Portfolio, extra_params: Optional[Dict[str, Any]] = None) -> str:
    """Stable deduplication key for reusing validated AI responses within the active session."""
    raw = json.dumps(
        {
            "task_type": task_type,
            "portfolio_key": portfolio_cache_key(portfolio),
            "extra": extra_params or {},
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
