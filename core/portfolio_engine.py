"""
core/portfolio_engine.py — Multi-Asset Portfolio Analytics, CAPM & Risk Engine

Adapted and repaired from:
  - Project-2/modules/portfolio.py (Project-2@6d7c9310583eb61aaf7316fe0a2738f6eee4d890)
  - IREN-research/Lab-15/portfolio.py (IREN-research@069b01b2928e42bc93559b0da941c2802032ddcc)

Key Repairs & Extensions:
  1. Supports arbitrary user-defined portfolios across CASH + all 12 validated securities
     using actual unadjusted closing prices for valuation/weights and dividend/split-
     adjusted returns for historical performance & covariance.
  2. Strict methodological separation between:
       - Historical trailing return & max drawdown (constant-weight monthly rebalancing
         simulation on adjusted prices; NOT realized user returns).
       - Modeled 1-year CAPM/yield expected return (R_f = PIT DGS10 5.08%, ERP = 4.50%,
         60-month beta vs. benchmark; NOT guaranteed returns & NEVER DCF upside).
       - Parametric 1-year 95% VaR (normal quantile, NOT max loss or scenario loss).
  3. Consistent CASH handling (0% volatility, 0 covariance with risky assets; avoids
     0/0 undefined correlations).
  4. Repaired optimizer supports net-return hurdle filtering and metadata-based equity caps.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Generator, List, Optional, Tuple

import numpy as np

from core.market_data import (
    get_actual_unadjusted_prices,
    has_local_price_cache,
    load_aligned_adjusted_prices,
    load_common_window_monthly_stats,
    load_pit_macro_value,
)
from core.models import Holding, MandateConstraints, Portfolio
from core.universe import ALL_MARKET_TICKERS, COMMON_AS_OF_DATE, UNIVERSE


DEFAULT_CAPM_ERP = 0.045  # 4.50% forward equity risk premium over 10-Yr Treasury
DEFAULT_IG_CREDIT_SPREAD = 0.0065  # 65 bps IG spread over DGS10 for LQD modeled gross yield


# ==============================================================================
# MATRIX & COVARIANCE VALIDATORS (REUSED & EXTENDED FROM PROJECT 2)
# ==============================================================================

def validate_correlation_matrix(matrix: List[List[float]], n_assets: int) -> bool:
    """Validate square symmetry, unit diagonal, [-1, 1] bounds, and PSD eigenvalues."""
    if len(matrix) != n_assets:
        raise ValueError(f"Correlation matrix dimension error: expected {n_assets} rows, got {len(matrix)}.")
    for i in range(n_assets):
        if len(matrix[i]) != n_assets:
            raise ValueError(f"Correlation row {i} length error: expected {n_assets}, got {len(matrix[i])}.")
        if abs(matrix[i][i] - 1.0) > 1e-7:
            raise ValueError(f"Correlation diagonal ({i},{i}) must be 1.0, got {matrix[i][i]}.")
        for j in range(n_assets):
            val = matrix[i][j]
            if val < -1.0 or val > 1.0:
                raise ValueError(f"Correlation ({i},{j})={val:.4f} violates [-1.0, 1.0].")
            if abs(val - matrix[j][i]) > 1e-7:
                raise ValueError(f"Asymmetric correlation ({i},{j})={val:.4f} != ({j},{i})={matrix[j][i]:.4f}.")

    eigvals = np.linalg.eigvalsh(np.array(matrix, dtype=float))
    min_eig = float(np.min(eigvals))
    if min_eig < -1e-6:
        raise ValueError(f"Non-PSD correlation matrix: min eigenvalue {min_eig:.6f} < 0.")
    return True


def calculate_covariance_matrix(corr_matrix: List[List[float]], volatilities: List[float]) -> List[List[float]]:
    """Build covariance matrix Cov[i][j] = corr[i][j] * vol[i] * vol[j]."""
    n = len(volatilities)
    validate_correlation_matrix(corr_matrix, n)
    return [[corr_matrix[i][j] * volatilities[i] * volatilities[j] for j in range(n)] for i in range(n)]


def calculate_portfolio_volatility(weights: List[float], cov_matrix: List[List[float]]) -> float:
    """Calculate sigma_p = sqrt(w^T * Cov * w)."""
    w = np.array(weights, dtype=float)
    cov = np.array(cov_matrix, dtype=float)
    var = float(w.T @ cov @ w)
    if var < 0.0:
        if abs(var) < 1e-12:
            var = 0.0
        else:
            raise ValueError(f"Negative portfolio variance encountered: {var}")
    return math.sqrt(var)


def calculate_downside_risk_metrics(net_return: float, volatility: float, threshold: float = -0.10) -> Dict[str, float]:
    """Parametric 1-year normal 95% VaR, 5th percentile return, and P(return < threshold)."""
    z_conf = 1.6448536269514722
    fifth_pct = net_return - z_conf * volatility
    var_95 = -fifth_pct
    if volatility > 0:
        z_thresh = (threshold - net_return) / volatility
        prob_loss = 0.5 * (1.0 + math.erf(z_thresh / math.sqrt(2.0)))
    else:
        prob_loss = 1.0 if net_return < threshold else 0.0
    return {
        "fifth_percentile_net_return_pct": round(fifth_pct * 100.0, 2),
        "one_year_95_var_pct": round(var_95 * 100.0, 2),
        "prob_loss_exceeding_threshold_pct": round(prob_loss * 100.0, 2),
    }


# ==============================================================================
# PORTFOLIO CONSTRUCTION HELPERS
# ==============================================================================

def build_portfolio_from_quantities(
    portfolio_id: str,
    name: str,
    cash_balance: float,
    quantities: Dict[str, float],
    constraints: Optional[MandateConstraints] = None,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Portfolio:
    """Construct a Portfolio using actual unadjusted market closing prices."""
    prices = get_actual_unadjusted_prices(as_of_date)
    holdings: List[Holding] = []
    for raw_t, qty in quantities.items():
        tk = raw_t.strip().upper()
        if tk == "CASH":
            continue
        if tk not in UNIVERSE:
            raise ValueError(f"Unsupported ticker '{tk}'.")
        if qty < 0:
            raise ValueError(f"Negative share quantity not permitted for {tk}: {qty}.")
        if qty == 0:
            continue
        meta = UNIVERSE[tk]
        holdings.append(Holding(
            ticker=tk,
            quantity=float(qty),
            market_price=float(prices[tk]),
            asset_class=meta.asset_class,
            sector=meta.sector,
            issuer=meta.issuer,
            exempt_from_issuer_limit=meta.exempt_from_issuer_limit,
            reserve_eligible=meta.reserve_eligible,
            redemption_days=meta.redemption_days,
            expense_ratio=meta.expense_ratio,
            price_as_of=as_of_date,
        ))
    return Portfolio(
        portfolio_id=portfolio_id,
        name=name,
        as_of_date=as_of_date,
        cash_balance=float(cash_balance),
        holdings=holdings,
        constraints=constraints or MandateConstraints(),
    )


def build_portfolio_from_target_weights(
    portfolio_id: str,
    name: str,
    total_capital_usd: float,
    target_weights: Dict[str, float],
    constraints: Optional[MandateConstraints] = None,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Portfolio:
    """Allocate total_capital_usd across target weights (fractional shares allowed for modeling)."""
    if total_capital_usd <= 0:
        raise ValueError("total_capital_usd must be positive.")
    w_sum = sum(target_weights.values())
    if abs(w_sum - 1.0) > 1e-4:
        raise ValueError(f"Target weights must sum to 1.0, got {w_sum:.6f}.")
    if min(target_weights.values()) < -1e-9:
        raise ValueError("Negative weights are not permitted in long-only builder.")

    prices = get_actual_unadjusted_prices(as_of_date)
    cash_balance = float(target_weights.get("CASH", 0.0)) * total_capital_usd
    quantities: Dict[str, float] = {}
    for raw_t, w in target_weights.items():
        tk = raw_t.strip().upper()
        if tk == "CASH" or w <= 0:
            continue
        if tk not in prices:
            raise ValueError(f"Unsupported ticker '{tk}'.")
        quantities[tk] = (w * total_capital_usd) / prices[tk]

    return build_portfolio_from_quantities(
        portfolio_id=portfolio_id,
        name=name,
        cash_balance=cash_balance,
        quantities=quantities,
        constraints=constraints,
        as_of_date=as_of_date,
    )


# ==============================================================================
# CAPM & BOND EXPECTED RETURN ENGINE (SEPARATE FROM HISTORICAL & DCF UPSIDE)
# ==============================================================================

def compute_capm_expected_returns(
    benchmark_ticker: str = "SPY",
    erp: float = DEFAULT_CAPM_ERP,
    as_of_date: str = COMMON_AS_OF_DATE,
) -> Dict[str, Any]:
    """
    Estimate 1-year modeled gross expected annual returns using transparent conventions:
      - Risk-free anchor: PIT DGS10 (5.08% as of 2026-12-04) and PIT FEDFUNDS (3.88%).
      - Equities & Equity ETFs: CAPM E(R_i) = DGS10 + beta_i * ERP (60-month beta vs benchmark).
      - Cash & T-Bill ETF (BIL): PIT FEDFUNDS (3.88%).
      - Sovereign 7-10Y Bond ETF (IEF): PIT DGS10 (5.08%) prospective yield proxy.
      - IG Corporate Bond ETF (LQD): DGS10 + 65 bps IG spread (5.73%) prospective yield proxy.
    NOT guaranteed returns; NEVER derived from DCF price upside.
    """
    bm = benchmark_ticker.strip().upper()
    if bm not in ALL_MARKET_TICKERS:
        raise ValueError(f"Benchmark '{bm}' not in market universe.")

    stats = load_common_window_monthly_stats()
    tickers = stats["tickers"]
    vols = [stats["ann_vols"][t] for t in tickers]
    corr = stats["correlation_matrix"]
    cov = calculate_covariance_matrix(corr, vols)
    idx_map = {t: i for i, t in enumerate(tickers)}
    bm_idx = idx_map[bm]
    bm_var = cov[bm_idx][bm_idx]
    if bm_var <= 0:
        raise ValueError("Benchmark variance must be strictly positive.")

    dgs10 = load_pit_macro_value("DGS10", as_of_date)["value"] / 100.0
    fedfunds = load_pit_macro_value("FEDFUNDS", as_of_date)["value"] / 100.0

    betas: Dict[str, float] = {"CASH": 0.0}
    expected_gross: Dict[str, float] = {"CASH": fedfunds}

    for tk in tickers:
        i = idx_map[tk]
        beta = cov[i][bm_idx] / bm_var
        betas[tk] = beta
        ac = UNIVERSE[tk].asset_class
        if ac in ("cash", "sovereign_short"):
            expected_gross[tk] = fedfunds
        elif ac == "sovereign_bond":
            expected_gross[tk] = dgs10
        elif ac == "ig_credit":
            expected_gross[tk] = dgs10 + DEFAULT_IG_CREDIT_SPREAD
        else:
            expected_gross[tk] = dgs10 + beta * erp

    return {
        "as_of_date": as_of_date,
        "risk_free_dgs10": dgs10,
        "cash_rate_fedfunds": fedfunds,
        "erp": erp,
        "benchmark": bm,
        "beta_window": f"{stats['window_start']} to {stats['window_end']} ({stats['return_months']} monthly returns)",
        "betas": betas,
        "expected_gross_returns": expected_gross,
        "methodology_note": (
            "Forward modeled CAPM/yield estimates (NOT guaranteed returns; distinct from "
            "trailing historical returns and DCF intrinsic value gaps)."
        ),
    }


# ==============================================================================
# FULL PORTFOLIO ANALYTICS
# ==============================================================================

def analyze_portfolio(portfolio: Portfolio) -> Dict[str, Any]:
    """
    Compute complete valuation, allocations, historical performance (separate from forward),
    covariance risk, beta, Sharpe, and downside metrics for any Portfolio.
    """
    total_val = portfolio.total_value
    if total_val <= 0:
        raise ValueError("Portfolio total value must be positive.")

    weights = portfolio.weights_by_ticker()
    stats = load_common_window_monthly_stats()
    market_tickers = stats["tickers"]
    idx_map = {t: i for i, t in enumerate(market_tickers)}
    vols = [stats["ann_vols"][t] for t in market_tickers]
    cov_market = calculate_covariance_matrix(stats["correlation_matrix"], vols)

    # Vector aligned to market_tickers (CASH excluded from covariance because cash_vol == 0)
    w_market = [weights.get(t, 0.0) for t in market_tickers]
    port_vol = calculate_portfolio_volatility(w_market, cov_market)

    # Allocations by asset class, sector, and direct issuer
    asset_class_alloc: Dict[str, float] = {}
    sector_alloc: Dict[str, float] = {}
    direct_issuer_alloc: Dict[str, float] = {}
    has_pooled_funds = False

    if portfolio.cash_balance > 0:
        cw = portfolio.cash_balance / total_val
        asset_class_alloc["cash"] = cw
        sector_alloc["Cash & Equivalents"] = cw

    positions_detail: List[Dict[str, Any]] = []
    sleeve_expense_drag = 0.0
    reserve_weight = weights.get("CASH", 0.0)
    liquid_weight = weights.get("CASH", 0.0)
    liq_window = portfolio.constraints.liquidity_window_days

    for h in portfolio.holdings:
        w = h.market_value / total_val
        asset_class_alloc[h.asset_class] = asset_class_alloc.get(h.asset_class, 0.0) + w
        sector_alloc[h.sector] = sector_alloc.get(h.sector, 0.0) + w
        if not h.exempt_from_issuer_limit:
            direct_issuer_alloc[h.issuer] = direct_issuer_alloc.get(h.issuer, 0.0) + w
        elif UNIVERSE[h.ticker].issuer == "Diversified Fund":
            has_pooled_funds = True

        if h.reserve_eligible:
            reserve_weight += w
        if h.redemption_days <= liq_window:
            liquid_weight += w
        sleeve_expense_drag += w * h.expense_ratio

        positions_detail.append({
            "ticker": h.ticker,
            "quantity": round(h.quantity, 4),
            "unadj_price": round(h.market_price, 4),
            "market_value": round(h.market_value, 2),
            "weight_pct": round(w * 100.0, 2),
            "asset_class": h.asset_class,
            "sector": h.sector,
            "issuer": h.issuer,
            "exempt_from_issuer_limit": h.exempt_from_issuer_limit,
        })

    # Forward CAPM / Yield Expected Return
    capm = compute_capm_expected_returns(
        benchmark_ticker=portfolio.constraints.benchmark_ticker,
        as_of_date=portfolio.as_of_date,
    )
    rf_cash = capm["cash_rate_fedfunds"]
    exp_gross = sum(w * capm["expected_gross_returns"][t] for t, w in weights.items())
    advisory_drag = portfolio.constraints.advisory_fee_bps / 10000.0
    total_fee_drag = sleeve_expense_drag + advisory_drag
    exp_net = exp_gross - total_fee_drag
    exp_dollar_gain = total_val * exp_net
    forward_sharpe = (exp_net - rf_cash) / port_vol if port_vol > 0 else None

    # Portfolio Beta vs Benchmark
    bm = portfolio.constraints.benchmark_ticker.upper()
    bm_idx = idx_map[bm]
    bm_var = cov_market[bm_idx][bm_idx]
    bm_vol = math.sqrt(bm_var)
    cov_with_bm = sum(w_market[i] * cov_market[i][bm_idx] for i in range(len(market_tickers)))
    port_beta = cov_with_bm / bm_var if bm_var > 0 else 0.0

    # Historical Trailing Performance (constant-weight monthly rebalanced simulation; CASH earns rf_cash)
    hist_arith_ret = weights.get("CASH", 0.0) * rf_cash + sum(
        weights.get(t, 0.0) * stats["ann_arith_returns"][t] for t in market_tickers
    )
    hist_sharpe = (hist_arith_ret - rf_cash) / port_vol if port_vol > 0 else None
    bm_hist_arith = stats["ann_arith_returns"][bm]
    bm_hist_cagr = stats["cagrs"][bm]

    # Exact portfolio-level monthly CAGR and Max Drawdown when local price cache exists
    hist_cagr: Optional[float] = None
    hist_max_drawdown: Optional[float] = None
    if has_local_price_cache() and stats["monthly_returns_df"] is not None:
        m_rets = stats["monthly_returns_df"]
        w_vec = np.array([weights.get(t, 0.0) for t in market_tickers], dtype=float)
        port_m_rets = m_rets[market_tickers].values @ w_vec + weights.get("CASH", 0.0) * (rf_cash / 12.0)
        wealth = np.cumprod(1.0 + port_m_rets)
        n_yrs = len(port_m_rets) / 12.0
        hist_cagr = float((wealth[-1] ** (1.0 / n_yrs)) - 1.0) if n_yrs > 0 else 0.0
        peaks = np.maximum.accumulate(np.insert(wealth, 0, 1.0))[1:]
        drawdowns = (wealth / peaks) - 1.0
        hist_max_drawdown = float(np.min(drawdowns))

    # Parametric 1-year downside risk (under normal assumption on net modeled expected return)
    downside = calculate_downside_risk_metrics(
        exp_net,
        port_vol,
        threshold=-(portfolio.constraints.downside_alert_pct / 100.0),
    )
    downside["one_year_95_var_usd"] = round(total_val * (downside["one_year_95_var_pct"] / 100.0), 2)

    max_direct_issuer_pct = max((v * 100.0 for v in direct_issuer_alloc.values()), default=0.0)
    max_sector_pct = max((v * 100.0 for v in sector_alloc.values()), default=0.0)

    # Risk contributions and held-asset covariance / correlation matrices from engine
    held_market_tickers = [h.ticker for h in portfolio.holdings if h.ticker in idx_map]
    held_corr_matrix = {
        t1: {t2: round(float(stats["correlation_matrix"][idx_map[t1]][idx_map[t2]]), 4) for t2 in held_market_tickers}
        for t1 in held_market_tickers
    }
    held_cov_matrix = {
        t1: {t2: round(float(cov_market[idx_map[t1]][idx_map[t2]]), 6) for t2 in held_market_tickers}
        for t1 in held_market_tickers
    }
    risk_contributions_pct: Dict[str, float] = {}
    if port_vol > 0:
        for t in held_market_tickers:
            i = idx_map[t]
            mrc_i = sum(cov_market[i][j] * w_market[j] for j in range(len(market_tickers))) / port_vol
            rc_i = w_market[i] * mrc_i
            risk_contributions_pct[t] = round((rc_i / port_vol) * 100.0, 2)

    return {
        "portfolio_id": portfolio.portfolio_id,
        "name": portfolio.name,
        "as_of_date": portfolio.as_of_date,
        "total_value": round(total_val, 2),
        "cash_balance": round(portfolio.cash_balance, 2),
        "cash_weight_pct": round(weights.get("CASH", 0.0) * 100.0, 2),
        "invested_value": round(portfolio.invested_value, 2),
        "positions": positions_detail,
        "weights": weights,
        "asset_class_allocation_pct": {k: round(v * 100.0, 2) for k, v in asset_class_alloc.items()},
        "sector_allocation_pct": {k: round(v * 100.0, 2) for k, v in sector_alloc.items()},
        "direct_issuer_exposure_pct": {k: round(v * 100.0, 2) for k, v in direct_issuer_alloc.items()},
        "max_direct_issuer_pct": round(max_direct_issuer_pct, 2),
        "max_sector_pct": round(max_sector_pct, 2),
        "pooled_fund_lookthrough_available": not has_pooled_funds,
        "reserve_eligible_pct": round(reserve_weight * 100.0, 2),
        "liquid_within_window_pct": round(liquid_weight * 100.0, 2),
        "equity_weight_pct": round(asset_class_alloc.get("equity", 0.0) * 100.0, 2),
        "held_market_tickers": held_market_tickers,
        "held_correlation_matrix": held_corr_matrix,
        "held_covariance_matrix": held_cov_matrix,
        "risk_contributions_pct": risk_contributions_pct,
        "asset_expected_gross_returns_pct": {
            t: round(capm["expected_gross_returns"][t] * 100.0, 2) for t in weights if t in capm["expected_gross_returns"]
        },
        "asset_betas": {
            t: round(capm["betas"][t], 4) for t in weights if t in capm["betas"]
        },
        "modeled_forward": {
            "gross_expected_return_pct": round(exp_gross * 100.0, 2),
            "sleeve_expense_bps": round(sleeve_expense_drag * 10000.0, 2),
            "advisory_fee_bps": round(advisory_drag * 10000.0, 2),
            "total_fee_drag_bps": round(total_fee_drag * 10000.0, 2),
            "net_expected_return_pct": round(exp_net * 100.0, 2),
            "expected_annual_dollar_gain": round(exp_dollar_gain, 2),
            "annualized_volatility_pct": round(port_vol * 100.0, 2),
            "forward_sharpe_ratio": round(forward_sharpe, 3) if forward_sharpe is not None else None,
            "capm_params": {
                "risk_free_dgs10_pct": round(capm["risk_free_dgs10"] * 100.0, 2),
                "cash_rate_fedfunds_pct": round(rf_cash * 100.0, 2),
                "erp_pct": round(capm["erp"] * 100.0, 2),
                "beta_window": capm["beta_window"],
            },
            "disclosure": "Modeled CAPM/yield estimates assuming static holdings; NOT guaranteed returns.",
        },
        "historical_trailing": {
            "source_mode": stats["source_mode"],
            "window": f"{stats['window_start']} to {stats['window_end']} ({stats['return_months']} monthly returns)",
            "rebalancing_assumption": "Constant-weight monthly rebalanced simulation on dividend/split-adjusted prices; NOT realized user returns.",
            "historical_ann_arith_return_pct": round(hist_arith_ret * 100.0, 2),
            "historical_cagr_pct": round(hist_cagr * 100.0, 2) if hist_cagr is not None else None,
            "historical_ann_volatility_pct": round(port_vol * 100.0, 2),
            "historical_sharpe_ratio": round(hist_sharpe, 3) if hist_sharpe is not None else None,
            "historical_max_drawdown_pct": round(hist_max_drawdown * 100.0, 2) if hist_max_drawdown is not None else None,
            "historical_path_note": (
                "Computed from gitignored local 60-month return series."
                if hist_cagr is not None
                else "Unavailable on clean checkout because Yahoo price CSVs are gitignored per redistribution rules; run `python scripts/fetch_all_data.py` to restore."
            ),
            "benchmark_ticker": bm,
            "portfolio_beta_vs_benchmark": round(port_beta, 3),
            "benchmark_ann_arith_return_pct": round(bm_hist_arith * 100.0, 2),
            "benchmark_cagr_pct": round(bm_hist_cagr * 100.0, 2),
            "benchmark_ann_volatility_pct": round(bm_vol * 100.0, 2),
        },
        "parametric_downside_risk": downside,
    }


# ==============================================================================
# REPAIRED GRID SEARCH OPTIMIZER (SUPPORTS NET HURDLE & METADATA CAPS)
# ==============================================================================

def generate_long_only_allocations(n_assets: int, step_pct: int = 5) -> Generator[Tuple[float, ...], None, None]:
    if step_pct <= 0 or 100 % step_pct != 0:
        raise ValueError(f"step_pct must evenly divide 100, got {step_pct}")
    total_units = 100 // step_pct

    def _recurse(rem: int, count: int) -> Generator[Tuple[float, ...], None, None]:
        if count == 1:
            yield (round(rem * step_pct / 100.0, 4),)
            return
        for u in range(rem + 1):
            w = round(u * step_pct / 100.0, 4)
            for tail in _recurse(rem - u, count - 1):
                yield (w,) + tail

    return _recurse(total_units, n_assets)


def optimize_sleeves(
    sleeves: List[Dict[str, Any]],
    corr_matrix: List[List[float]],
    objective_rate: float = 0.065,
    min_reserve: float = 0.03,
    step_pct: int = 5,
    advisory_fee_drag: float = 0.0010,
    max_equity: float = 1.0,
    net_hurdle: bool = True,
) -> Dict[str, Any]:
    """
    Repaired grid-search optimizer:
      - Filters on net expected return when net_hurdle=True (repairing Project 2 gross/net gap).
      - Uses asset_class metadata for max_equity (repairing hardcoded index [3]).
      - Propagates active covariance matrix cleanly.
    """
    n = len(sleeves)
    if n > 6 and step_pct == 5:
        raise ValueError("5% discrete grid search is restricted to <= 6 sleeves to avoid combinatorial explosion.")
    vols = [float(s["volatility"]) for s in sleeves]
    cov = calculate_covariance_matrix(corr_matrix, vols)
    returns = [float(s["expected_return"]) for s in sleeves]
    exp_ratios = [float(s.get("expense_ratio", 0.0)) for s in sleeves]
    res_flags = [bool(s.get("reserve_eligible", False)) for s in sleeves]
    eq_flags = [s.get("asset_class", "equity" if "equity" in s.get("name", "").lower() else "other") == "equity" for s in sleeves]

    best_vol = float("inf")
    best_w: Optional[Tuple[float, ...]] = None
    best_gross = 0.0
    best_net = 0.0
    best_res = 0.0
    qualifying = 0
    total_eval = 0
    tol = 1e-7

    for alloc in generate_long_only_allocations(n, step_pct=step_pct):
        total_eval += 1
        eq_w = sum(w for w, is_eq in zip(alloc, eq_flags) if is_eq)
        if eq_w > max_equity + tol:
            continue
        gross_ret = sum(w * r for w, r in zip(alloc, returns))
        drag = sum(w * e for w, e in zip(alloc, exp_ratios)) + advisory_fee_drag
        net_ret = gross_ret - drag
        res_w = sum(w for w, rf in zip(alloc, res_flags) if rf)
        hurdle_metric = net_ret if net_hurdle else gross_ret

        if hurdle_metric >= objective_rate - tol and res_w >= min_reserve - tol:
            qualifying += 1
            vol = calculate_portfolio_volatility(list(alloc), cov)
            if vol < best_vol:
                best_vol = vol
                best_w = alloc
                best_gross = gross_ret
                best_net = net_ret
                best_res = res_w

    if best_w is None:
        return {
            "feasible": False,
            "total_evaluated": total_eval,
            "qualifying_count": 0,
            "message": f"STOP: No feasible long-only portfolio meets {'net' if net_hurdle else 'gross'} hurdle >= {objective_rate*100:.2f}% and reserve >= {min_reserve*100:.2f}%.",
        }

    return {
        "feasible": True,
        "weights": list(best_w),
        "weights_pct": [round(w * 100.0, 2) for w in best_w],
        "gross_expected_return_pct": round(best_gross * 100.0, 2),
        "net_expected_return_pct": round(best_net * 100.0, 2),
        "volatility_pct": round(best_vol * 100.0, 2),
        "reserve_weight_pct": round(best_res * 100.0, 2),
        "qualifying_count": qualifying,
        "total_evaluated": total_eval,
    }


def compute_portfolio_historical_series(portfolio: Portfolio) -> Dict[str, Any]:
    """
    Compute 60-month constant-weight monthly rebalanced cumulative wealth ($100 indexed)
    and monthly drawdown (%) curves when local price cache exists; otherwise return available=False.
    """
    stats = load_common_window_monthly_stats()
    m_rets = stats.get("monthly_returns_df")
    if not has_local_price_cache() or m_rets is None:
        return {
            "available": False,
            "note": (
                "Monthly historical wealth series unavailable on clean checkout because "
                "data/cache/prices/aligned_monthly_adj_close.csv is gitignored; run `python scripts/fetch_all_data.py` to restore."
            ),
            "dates": [],
            "portfolio_wealth": [],
            "benchmark_wealth": [],
            "portfolio_drawdown_pct": [],
            "benchmark_drawdown_pct": [],
        }

    capm = compute_capm_expected_returns(
        benchmark_ticker=portfolio.constraints.benchmark_ticker,
        as_of_date=portfolio.as_of_date,
    )
    rf_cash = capm["cash_rate_fedfunds"]
    bm = portfolio.constraints.benchmark_ticker.upper()
    weights = portfolio.weights_by_ticker()
    market_tickers = stats["tickers"]

    w_vec = np.array([weights.get(t, 0.0) for t in market_tickers], dtype=float)
    port_m = m_rets[market_tickers].values @ w_vec + weights.get("CASH", 0.0) * (rf_cash / 12.0)
    bm_m = m_rets[bm].values

    port_wealth = 100.0 * np.cumprod(1.0 + port_m)
    bm_wealth = 100.0 * np.cumprod(1.0 + bm_m)

    port_peaks = np.maximum.accumulate(np.insert(port_wealth, 0, 100.0))[1:]
    bm_peaks = np.maximum.accumulate(np.insert(bm_wealth, 0, 100.0))[1:]
    port_dd = ((port_wealth / port_peaks) - 1.0) * 100.0
    bm_dd = ((bm_wealth / bm_peaks) - 1.0) * 100.0

    dates = [str(d)[:10] for d in m_rets.index]
    return {
        "available": True,
        "window": f"{stats['window_start']} to {stats['window_end']}",
        "benchmark_ticker": bm,
        "note": "Constant-weight monthly rebalanced back-test on dividend/split-adjusted prices; NOT realized user returns.",
        "dates": dates,
        "portfolio_wealth": [round(float(x), 2) for x in port_wealth],
        "benchmark_wealth": [round(float(x), 2) for x in bm_wealth],
        "portfolio_drawdown_pct": [round(float(x), 2) for x in port_dd],
        "benchmark_drawdown_pct": [round(float(x), 2) for x in bm_dd],
    }
