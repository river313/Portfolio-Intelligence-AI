"""
core/trade_simulator.py — Primary Trade Simulator & Before/After Impact Engine

Supports simulating (never executing):
  - Buying a new security (from CASH, SELL_HOLDING, or NEW_CONTRIBUTION)
  - Increasing an existing position
  - Reducing an existing position (proceeds to CASH)
  - Selling an entire holding (proceeds to CASH)
  - Selling one holding to purchase another
  - Reallocating / rebalancing capital across target weights

Supports transaction sizing in dollars, shares, or target weights using
actual unadjusted market closing prices. Enforces strict validation against
overselling, insufficient cash, negative holdings, invalid prices, and
unsupported tickers, and reconciles cash + quantities + total value after
every simulated trade.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional

from core.mandate_engine import evaluate_mandate
from core.market_data import get_actual_unadjusted_prices
from core.models import Holding, Portfolio
from core.portfolio_engine import analyze_portfolio
from core.universe import UNIVERSE


SimAction = Literal["BUY", "INCREASE", "REDUCE", "SELL", "REBALANCE"]
SimFunding = Literal["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"]
AmountMode = Literal["dollars", "shares", "target_weight"]


@dataclass
class TradeImpact:
    """Structured before-and-after portfolio impact object for UI & AI interpretation."""
    simulated_only: bool
    action: str
    ticker: str
    funding_source: str
    funding_ticker: Optional[str]
    amount_mode: str
    executed_dollars: float
    executed_shares: float
    execution_unadjusted_price: float
    transaction_cost_usd: float
    new_capital_contribution_usd: float
    turnover_pct: float
    pre_portfolio: Portfolio
    post_portfolio: Portfolio
    pre_analytics: Dict[str, Any]
    post_analytics: Dict[str, Any]
    pre_mandate: Dict[str, Any]
    post_mandate: Dict[str, Any]
    deltas: Dict[str, Any]
    reconciliation_ok: bool
    reconciliation_error_usd: float
    disclosure: str = (
        "Simulated transaction only using actual unadjusted market closing prices. "
        "No real brokerage order was executed; new capital contributions are separated "
        "from modeled expected investment returns."
    )


def _clone_portfolio(portfolio: Portfolio, suffix: str = "_post") -> Portfolio:
    return Portfolio(
        portfolio_id=f"{portfolio.portfolio_id}{suffix}",
        name=portfolio.name,
        as_of_date=portfolio.as_of_date,
        cash_balance=float(portfolio.cash_balance),
        holdings=[deepcopy(h) for h in portfolio.holdings],
        constraints=deepcopy(portfolio.constraints),
    )


def _find_holding(portfolio: Portfolio, ticker: str) -> Optional[Holding]:
    t_up = ticker.upper()
    for h in portfolio.holdings:
        if h.ticker.upper() == t_up:
            return h
    return None


def _get_or_create_holding(portfolio: Portfolio, ticker: str, price: float) -> Holding:
    h = _find_holding(portfolio, ticker)
    if h is not None:
        return h
    meta = UNIVERSE[ticker]
    h = Holding(
        ticker=ticker,
        quantity=0.0,
        market_price=price,
        asset_class=meta.asset_class,
        sector=meta.sector,
        issuer=meta.issuer,
        exempt_from_issuer_limit=meta.exempt_from_issuer_limit,
        reserve_eligible=meta.reserve_eligible,
        redemption_days=meta.redemption_days,
        expense_ratio=meta.expense_ratio,
        price_as_of=portfolio.as_of_date,
    )
    portfolio.holdings.append(h)
    return h


def _cleanup_zero_holdings(portfolio: Portfolio) -> None:
    portfolio.holdings = [h for h in portfolio.holdings if h.quantity > 1e-9]


def simulate_trade(
    portfolio: Portfolio,
    action: SimAction,
    ticker: str,
    amount: float = 0.0,
    amount_mode: AmountMode = "dollars",
    funding_source: SimFunding = "CASH",
    funding_ticker: Optional[str] = None,
    target_weights: Optional[Dict[str, float]] = None,
    pre_scenario_loss_pct: Optional[float] = None,
    post_scenario_loss_pct: Optional[float] = None,
) -> TradeImpact:
    """
    Validate and simulate a portfolio transaction, returning full before/after analytics.
    """
    t_up = ticker.strip().upper()
    if action != "REBALANCE":
        if t_up not in UNIVERSE or t_up == "CASH":
            raise ValueError(f"Unsupported trade ticker '{t_up}'.")

    prices = get_actual_unadjusted_prices(portfolio.as_of_date)
    if action != "REBALANCE":
        px = prices.get(t_up)
        if px is None or px <= 0:
            raise ValueError(f"Invalid or unavailable actual price for '{t_up}'.")
    else:
        px = 1.0

    pre_total = portfolio.total_value
    if pre_total <= 0:
        raise ValueError("Starting portfolio value must be strictly positive.")

    tx_rate = portfolio.constraints.transaction_cost_bps / 10000.0
    post_port = _clone_portfolio(portfolio)
    new_contrib = 0.0
    tx_cost = 0.0
    exec_dollars = 0.0
    exec_shares = 0.0
    fund_tk = funding_ticker.strip().upper() if funding_ticker else None

    if action in ("BUY", "INCREASE"):
        existing = _find_holding(post_port, t_up)
        if action == "INCREASE" and existing is None:
            raise ValueError(f"Cannot INCREASE '{t_up}': position not currently held (use BUY).")

        # Determine requested gross purchase dollars
        if amount_mode == "dollars":
            if amount <= 0:
                raise ValueError("Purchase dollar amount must be strictly positive.")
            exec_dollars = float(amount)
            exec_shares = exec_dollars / px
        elif amount_mode == "shares":
            if amount <= 0:
                raise ValueError("Purchase share quantity must be strictly positive.")
            exec_shares = float(amount)
            exec_dollars = exec_shares * px
        elif amount_mode == "target_weight":
            if amount <= 0 or amount > 1.0:
                raise ValueError("target_weight must be in (0.0, 1.0].")
            if funding_source == "NEW_CONTRIBUTION":
                # Solving (current_val + x) / (pre_total + x) = target_w
                cur_val = existing.market_value if existing else 0.0
                if amount >= 1.0:
                    raise ValueError("Cannot reach 100% weight via finite contribution if other assets exist.")
                exec_dollars = (amount * pre_total - cur_val) / (1.0 - amount)
                if exec_dollars <= 0:
                    raise ValueError(f"{t_up} already meets or exceeds target weight {amount*100:.2f}%.")
            else:
                cur_val = existing.market_value if existing else 0.0
                exec_dollars = (amount * pre_total) - cur_val
                if exec_dollars <= 0:
                    raise ValueError(f"{t_up} already meets or exceeds target weight {amount*100:.2f}% (use REDUCE).")
            exec_shares = exec_dollars / px
        else:
            raise ValueError(f"Unsupported amount_mode '{amount_mode}'.")

        buy_cost = exec_dollars * tx_rate

        if funding_source == "CASH":
            needed = exec_dollars + buy_cost
            if needed > post_port.cash_balance + 1e-6:
                raise ValueError(
                    f"Insufficient cash: need ${needed:,.2f} (incl. ${buy_cost:,.2f} tx cost), "
                    f"available cash is ${post_port.cash_balance:,.2f}."
                )
            post_port.cash_balance -= needed
            tx_cost = buy_cost
        elif funding_source == "NEW_CONTRIBUTION":
            new_contrib = exec_dollars + buy_cost
            # Cash contributed and spent on purchase + tx fee -> net cash balance unchanged
            tx_cost = buy_cost
        elif funding_source == "SELL_HOLDING":
            if not fund_tk or fund_tk == t_up or fund_tk == "CASH":
                raise ValueError("SELL_HOLDING requires a distinct held funding_ticker.")
            src_h = _find_holding(post_port, fund_tk)
            if src_h is None:
                raise ValueError(f"Funding holding '{fund_tk}' is not in portfolio.")
            src_px = prices[fund_tk]
            # Sell enough gross dollars S so net proceeds S*(1 - tx_rate) cover exec_dollars + buy_cost
            sell_gross = (exec_dollars + buy_cost) / (1.0 - tx_rate) if tx_rate < 1.0 else exec_dollars
            if sell_gross > src_h.market_value + 1e-4:
                raise ValueError(
                    f"Insufficient '{fund_tk}' value (${src_h.market_value:,.2f}) to fund "
                    f"${exec_dollars:,.2f} purchase of {t_up} (requires ${sell_gross:,.2f} gross sale)."
                )
            sell_shares = sell_gross / src_px
            src_h.quantity = max(0.0, src_h.quantity - sell_shares)
            tx_cost = buy_cost + (sell_gross * tx_rate)
        else:
            raise ValueError(f"Unsupported funding_source '{funding_source}'.")

        tgt_h = _get_or_create_holding(post_port, t_up, px)
        tgt_h.quantity += exec_shares

    elif action in ("REDUCE", "SELL"):
        existing = _find_holding(post_port, t_up)
        if existing is None or existing.quantity <= 0:
            raise ValueError(f"Cannot {action} '{t_up}': position not held in portfolio.")

        if action == "SELL" and amount == 0.0:
            exec_shares = existing.quantity
            exec_dollars = exec_shares * px
        elif amount_mode == "dollars":
            if amount <= 0:
                raise ValueError("Sale dollar amount must be positive.")
            exec_dollars = float(amount)
            exec_shares = exec_dollars / px
        elif amount_mode == "shares":
            if amount <= 0:
                raise ValueError("Sale share quantity must be positive.")
            exec_shares = float(amount)
            exec_dollars = exec_shares * px
        elif amount_mode == "target_weight":
            if amount < 0 or amount >= 1.0:
                raise ValueError("target_weight for REDUCE must be in [0.0, 1.0).")
            target_val = amount * pre_total
            exec_dollars = existing.market_value - target_val
            if exec_dollars <= 0:
                raise ValueError(f"{t_up} current weight is already <= target weight {amount*100:.2f}%.")
            exec_shares = exec_dollars / px
        else:
            raise ValueError(f"Unsupported amount_mode '{amount_mode}'.")

        if exec_shares > existing.quantity + 1e-6:
            raise ValueError(
                f"Overselling prevented: requested sale of {exec_shares:,.4f} shares of {t_up} "
                f"exceeds held quantity {existing.quantity:,.4f}."
            )
        exec_shares = min(exec_shares, existing.quantity)
        exec_dollars = exec_shares * px
        sale_cost = exec_dollars * tx_rate
        existing.quantity = max(0.0, existing.quantity - exec_shares)
        post_port.cash_balance += (exec_dollars - sale_cost)
        tx_cost = sale_cost

    elif action == "REBALANCE":
        if not target_weights:
            raise ValueError("REBALANCE requires target_weights dictionary.")
        w_sum = sum(target_weights.values())
        if abs(w_sum - 1.0) > 1e-4:
            raise ValueError(f"REBALANCE target_weights must sum to 1.0, got {w_sum:.6f}.")
        if min(target_weights.values()) < -1e-9:
            raise ValueError("Negative target weights prohibited in long-only rebalance.")

        # Estimate one-way traded dollars across risky securities to account for tx cost
        pre_w = portfolio.weights_by_ticker()
        traded_gross = 0.0
        for tk in set(pre_w.keys()) | {k.upper() for k in target_weights.keys()}:
            if tk == "CASH":
                continue
            if tk not in prices:
                raise ValueError(f"Unsupported ticker '{tk}' in REBALANCE target_weights.")
            dw = abs(target_weights.get(tk, 0.0) - pre_w.get(tk, 0.0))
            traded_gross += dw * pre_total
        tx_cost = traded_gross * tx_rate
        post_total_after_cost = pre_total - tx_cost
        if post_total_after_cost <= 0:
            raise ValueError("Transaction costs exceed portfolio value.")

        post_port.holdings = []
        post_port.cash_balance = float(target_weights.get("CASH", 0.0)) * post_total_after_cost
        for raw_tk, tw in target_weights.items():
            tk = raw_tk.strip().upper()
            if tk == "CASH" or tw <= 0:
                continue
            h = _get_or_create_holding(post_port, tk, prices[tk])
            h.quantity = (tw * post_total_after_cost) / prices[tk]
        exec_dollars = traded_gross
        exec_shares = 0.0
    else:
        raise ValueError(f"Unsupported action '{action}'.")

    _cleanup_zero_holdings(post_port)

    # Reconciliation check: post_total == pre_total + new_contrib - tx_cost
    expected_post_total = pre_total + new_contrib - tx_cost
    recon_err = abs(post_port.total_value - expected_post_total)
    recon_ok = recon_err < 1e-2

    pre_an = analyze_portfolio(portfolio)
    post_an = analyze_portfolio(post_port)

    # One-way turnover (%) relative to pre_total
    all_tks = set(pre_an["weights"].keys()) | set(post_an["weights"].keys())
    turnover_pct = 0.5 * sum(abs(post_an["weights"].get(k, 0.0) - pre_an["weights"].get(k, 0.0)) for k in all_tks) * 100.0

    pre_mandate = evaluate_mandate(portfolio, pre_an, scenario_loss_pct=pre_scenario_loss_pct, turnover_pct=0.0)
    post_mandate = evaluate_mandate(post_port, post_an, scenario_loss_pct=post_scenario_loss_pct, turnover_pct=turnover_pct)

    pre_sharpe = pre_an["modeled_forward"]["forward_sharpe_ratio"] or 0.0
    post_sharpe = post_an["modeled_forward"]["forward_sharpe_ratio"] or 0.0

    deltas = {
        "total_value_usd": round(post_an["total_value"] - pre_an["total_value"], 2),
        "investment_value_ex_contrib_usd": round((post_an["total_value"] - new_contrib) - pre_an["total_value"], 2),
        "cash_balance_usd": round(post_an["cash_balance"] - pre_an["cash_balance"], 2),
        "net_expected_return_pp": round(
            post_an["modeled_forward"]["net_expected_return_pct"] - pre_an["modeled_forward"]["net_expected_return_pct"], 2
        ),
        "expected_annual_dollar_gain_usd": round(
            post_an["modeled_forward"]["expected_annual_dollar_gain"] - pre_an["modeled_forward"]["expected_annual_dollar_gain"], 2
        ),
        "volatility_pp": round(
            post_an["modeled_forward"]["annualized_volatility_pct"] - pre_an["modeled_forward"]["annualized_volatility_pct"], 2
        ),
        "forward_sharpe_delta": round(post_sharpe - pre_sharpe, 3),
        "max_direct_issuer_pp": round(post_an["max_direct_issuer_pct"] - pre_an["max_direct_issuer_pct"], 2),
        "max_sector_pp": round(post_an["max_sector_pct"] - pre_an["max_sector_pct"], 2),
        "var_95_pp": round(
            post_an["parametric_downside_risk"]["one_year_95_var_pct"]
            - pre_an["parametric_downside_risk"]["one_year_95_var_pct"],
            2,
        ),
        "turnover_pct": round(turnover_pct, 2),
    }

    return TradeImpact(
        simulated_only=True,
        action=action,
        ticker=t_up,
        funding_source=funding_source if action in ("BUY", "INCREASE") else ("PROCEEDS_TO_CASH" if action in ("REDUCE", "SELL") else "REBALANCE"),
        funding_ticker=fund_tk,
        amount_mode=amount_mode,
        executed_dollars=round(exec_dollars, 2),
        executed_shares=round(exec_shares, 4),
        execution_unadjusted_price=round(px, 4),
        transaction_cost_usd=round(tx_cost, 2),
        new_capital_contribution_usd=round(new_contrib, 2),
        turnover_pct=round(turnover_pct, 2),
        pre_portfolio=portfolio,
        post_portfolio=post_port,
        pre_analytics=pre_an,
        post_analytics=post_an,
        pre_mandate=pre_mandate,
        post_mandate=post_mandate,
        deltas=deltas,
        reconciliation_ok=recon_ok,
        reconciliation_error_usd=round(recon_err, 6),
    )


@dataclass
class CashFlowImpact:
    simulated_only: bool
    flow_type: str
    funding_method: str
    requested_amount_usd: float
    net_external_cash_flow_usd: float
    cash_change_usd: float
    gross_securities_traded_usd: float
    transaction_cost_usd: float
    turnover_pct: float
    per_ticker_actions: List[Dict[str, Any]]
    pre_portfolio: Portfolio
    post_portfolio: Portfolio
    pre_analytics: Dict[str, Any]
    post_analytics: Dict[str, Any]
    pre_mandate: Dict[str, Any]
    post_mandate: Dict[str, Any]
    deltas: Dict[str, Any]
    reconciliation_ok: bool
    reconciliation_error_usd: float
    weights_invariant: bool


def simulate_cash_flow(
    portfolio: Portfolio,
    flow_type: str,
    amount: float,
    funding_method: str,
    selected_amounts: Optional[Dict[str, float]] = None,
) -> CashFlowImpact:
    """
    Deterministically simulate an external WITHDRAWAL or CONTRIBUTION while strictly
    distinguishing external cash flows from investment gains/losses and checking exact
    post-transaction reconciliation:
      post_total == pre_total + net_external_cash_flow - tx_cost
    """
    flow_u = str(flow_type or "").strip().upper()
    method_u = str(funding_method or "").strip().upper()
    if flow_u not in ("WITHDRAWAL", "CONTRIBUTION"):
        raise ValueError(f"Unsupported cash flow type '{flow_type}'. Use WITHDRAWAL or CONTRIBUTION.")
    if amount is None or float(amount) <= 0.0:
        raise ValueError("Cash flow amount must be positive ($ > 0).")

    amt = float(amount)
    pre_an = analyze_portfolio(portfolio)
    pre_mandate = evaluate_mandate(portfolio, pre_an)
    prices = get_actual_unadjusted_prices(portfolio.as_of_date)

    post_port = _clone_portfolio(portfolio)
    tau = float(post_port.constraints.transaction_cost_bps) / 10000.0
    if tau >= 1.0:
        raise ValueError("Invalid transaction_cost_bps >= 10000.")

    pre_total = float(pre_an["total_value"])
    pre_cash = float(pre_an["cash_balance"])
    pre_risky_map: Dict[str, float] = {
        str(p["ticker"]).upper(): float(p["market_value"])
        for p in pre_an.get("positions", [])
        if str(p.get("ticker", "")).upper() != "CASH"
    }
    pre_risky_total = sum(pre_risky_map.values())

    gross_traded = 0.0
    tx_cost = 0.0
    per_ticker_actions: List[Dict[str, Any]] = []

    if flow_u == "WITHDRAWAL":
        if method_u not in ("PROPORTIONAL", "CASH_FIRST", "SELECTED"):
            raise ValueError(
                f"Unsupported withdrawal funding method '{funding_method}'. "
                "Use PROPORTIONAL, CASH_FIRST, or SELECTED."
            )
        max_withdrawable = pre_cash + pre_risky_total * (1.0 - tau)
        if amt > max_withdrawable + 1e-6:
            raise ValueError(
                f"Requested withdrawal (${amt:,.2f}) exceeds maximum liquidatable value after transaction costs (${max_withdrawable:,.2f})."
            )

        if method_u == "PROPORTIONAL":
            denom = pre_cash + pre_risky_total * (1.0 - tau)
            scale = min(1.0, amt / denom) if denom > 0 else 0.0
            cash_removed = scale * pre_cash
            post_port.cash_balance = max(0.0, pre_cash - cash_removed)
            if cash_removed > 1e-6:
                per_ticker_actions.append(
                    {
                        "ticker": "CASH",
                        "direction": "WITHDRAW",
                        "gross_dollars": round(cash_removed, 2),
                        "net_cash_effect": round(cash_removed, 2),
                        "tx_cost_usd": 0.0,
                        "shares_delta": 0.0,
                    }
                )
            for h in post_port.holdings:
                tk = str(h.ticker).upper()
                mv_before = pre_risky_map.get(tk, 0.0)
                if mv_before <= 0 or h.quantity <= 0:
                    continue
                gross_i = scale * mv_before
                shares_sold = scale * float(h.quantity)
                cost_i = gross_i * tau
                h.quantity = max(0.0, float(h.quantity) - shares_sold)
                gross_traded += gross_i
                tx_cost += cost_i
                per_ticker_actions.append(
                    {
                        "ticker": tk,
                        "direction": "SELL",
                        "gross_dollars": round(gross_i, 2),
                        "net_cash_effect": round(gross_i - cost_i, 2),
                        "tx_cost_usd": round(cost_i, 2),
                        "shares_delta": round(-shares_sold, 4),
                    }
                )

        elif method_u == "CASH_FIRST":
            if amt <= pre_cash + 1e-6:
                cash_used = min(amt, pre_cash)
                post_port.cash_balance = max(0.0, pre_cash - cash_used)
                per_ticker_actions.append(
                    {
                        "ticker": "CASH",
                        "direction": "WITHDRAW",
                        "gross_dollars": round(cash_used, 2),
                        "net_cash_effect": round(cash_used, 2),
                        "tx_cost_usd": 0.0,
                        "shares_delta": 0.0,
                    }
                )
            else:
                cash_used = pre_cash
                post_port.cash_balance = 0.0
                if cash_used > 1e-6:
                    per_ticker_actions.append(
                        {
                            "ticker": "CASH",
                            "direction": "WITHDRAW",
                            "gross_dollars": round(cash_used, 2),
                            "net_cash_effect": round(cash_used, 2),
                            "tx_cost_usd": 0.0,
                            "shares_delta": 0.0,
                        }
                    )
                shortfall_net = amt - cash_used
                needed_gross = shortfall_net / (1.0 - tau)
                r_sell = min(1.0, needed_gross / pre_risky_total) if pre_risky_total > 0 else 0.0
                for h in post_port.holdings:
                    tk = str(h.ticker).upper()
                    mv_before = pre_risky_map.get(tk, 0.0)
                    if mv_before <= 0 or h.quantity <= 0:
                        continue
                    gross_i = r_sell * mv_before
                    shares_sold = r_sell * float(h.quantity)
                    cost_i = gross_i * tau
                    h.quantity = max(0.0, float(h.quantity) - shares_sold)
                    gross_traded += gross_i
                    tx_cost += cost_i
                    per_ticker_actions.append(
                        {
                            "ticker": tk,
                            "direction": "SELL",
                            "gross_dollars": round(gross_i, 2),
                            "net_cash_effect": round(gross_i - cost_i, 2),
                            "tx_cost_usd": round(cost_i, 2),
                            "shares_delta": round(-shares_sold, 4),
                        }
                    )

        else:  # SELECTED
            sel = {str(k).upper(): float(v) for k, v in (selected_amounts or {}).items() if float(v) != 0.0}
            if not sel:
                raise ValueError("SELECTED withdrawal requires per-holding net withdrawal amounts summing to the withdrawal amount.")
            for k, v in sel.items():
                if v < 0:
                    raise ValueError(f"Selected withdrawal amount for {k} cannot be negative.")
            sel_sum = sum(sel.values())
            if abs(sel_sum - amt) > 0.05:
                raise ValueError(
                    f"Selected withdrawal breakdown sums to ${sel_sum:,.2f}, which does not match requested withdrawal (${amt:,.2f})."
                )
            for tk, net_req in sel.items():
                if tk == "CASH":
                    if net_req > pre_cash + 1e-4:
                        raise ValueError(f"Insufficient CASH (${pre_cash:,.2f}) for selected withdrawal (${net_req:,.2f}).")
                    post_port.cash_balance = max(0.0, float(post_port.cash_balance) - net_req)
                    per_ticker_actions.append(
                        {
                            "ticker": "CASH",
                            "direction": "WITHDRAW",
                            "gross_dollars": round(net_req, 2),
                            "net_cash_effect": round(net_req, 2),
                            "tx_cost_usd": 0.0,
                            "shares_delta": 0.0,
                        }
                    )
                else:
                    if tk not in prices:
                        raise ValueError(f"Unsupported ticker '{tk}' in selected withdrawal.")
                    h = _find_holding(post_port, tk)
                    mv_before = pre_risky_map.get(tk, 0.0)
                    if h is None or mv_before <= 0:
                        raise ValueError(f"Cannot withdraw from {tk}: not held in active portfolio.")
                    gross_i = net_req / (1.0 - tau)
                    max_net_i = mv_before * (1.0 - tau)
                    if net_req > max_net_i + 1e-4:
                        raise ValueError(
                            f"Requested net withdrawal from {tk} (${net_req:,.2f}) exceeds its net liquidatable value after fees (${max_net_i:,.2f})."
                        )
                    px = float(prices[tk])
                    shares_sold = min(float(h.quantity), gross_i / px)
                    actual_gross = shares_sold * px
                    cost_i = actual_gross * tau
                    h.quantity = max(0.0, float(h.quantity) - shares_sold)
                    gross_traded += actual_gross
                    tx_cost += cost_i
                    per_ticker_actions.append(
                        {
                            "ticker": tk,
                            "direction": "SELL",
                            "gross_dollars": round(actual_gross, 2),
                            "net_cash_effect": round(actual_gross - cost_i, 2),
                            "tx_cost_usd": round(cost_i, 2),
                            "shares_delta": round(-shares_sold, 4),
                        }
                    )

        net_external = -amt

    else:  # CONTRIBUTION
        if method_u not in ("CASH", "PROPORTIONAL", "SELECTED"):
            raise ValueError(
                f"Unsupported contribution allocation method '{funding_method}'. "
                "Use CASH, PROPORTIONAL, or SELECTED."
            )

        if method_u == "CASH":
            post_port.cash_balance = float(post_port.cash_balance) + amt
            per_ticker_actions.append(
                {
                    "ticker": "CASH",
                    "direction": "DEPOSIT",
                    "gross_dollars": round(amt, 2),
                    "net_cash_effect": round(amt, 2),
                    "tx_cost_usd": 0.0,
                    "shares_delta": 0.0,
                }
            )
        elif method_u == "PROPORTIONAL":
            denom = pre_cash + pre_risky_total * (1.0 + tau)
            scale = amt / denom if denom > 0 else 0.0
            cash_added = scale * pre_cash
            post_port.cash_balance = float(post_port.cash_balance) + cash_added
            if cash_added > 1e-6:
                per_ticker_actions.append(
                    {
                        "ticker": "CASH",
                        "direction": "DEPOSIT",
                        "gross_dollars": round(cash_added, 2),
                        "net_cash_effect": round(cash_added, 2),
                        "tx_cost_usd": 0.0,
                        "shares_delta": 0.0,
                    }
                )
            for h in post_port.holdings:
                tk = str(h.ticker).upper()
                mv_before = pre_risky_map.get(tk, 0.0)
                if mv_before <= 0:
                    continue
                px = float(prices[tk])
                net_buy = scale * mv_before
                shares_added = net_buy / px
                cost_i = net_buy * tau
                h.quantity = float(h.quantity) + shares_added
                gross_traded += net_buy
                tx_cost += cost_i
                per_ticker_actions.append(
                    {
                        "ticker": tk,
                        "direction": "BUY",
                        "gross_dollars": round(net_buy, 2),
                        "net_cash_effect": round(-(net_buy + cost_i), 2),
                        "tx_cost_usd": round(cost_i, 2),
                        "shares_delta": round(shares_added, 4),
                    }
                )
        else:  # SELECTED
            sel = {str(k).upper(): float(v) for k, v in (selected_amounts or {}).items() if float(v) != 0.0}
            if not sel:
                raise ValueError("SELECTED contribution requires target allocation dollars summing to the contribution amount.")
            for k, v in sel.items():
                if v < 0:
                    raise ValueError(f"Selected contribution allocation for {k} cannot be negative.")
            sel_sum = sum(sel.values())
            if abs(sel_sum - amt) > 0.05:
                raise ValueError(
                    f"Selected contribution breakdown sums to ${sel_sum:,.2f}, which does not match requested contribution (${amt:,.2f})."
                )
            for tk, budget in sel.items():
                if tk == "CASH":
                    post_port.cash_balance = float(post_port.cash_balance) + budget
                    per_ticker_actions.append(
                        {
                            "ticker": "CASH",
                            "direction": "DEPOSIT",
                            "gross_dollars": round(budget, 2),
                            "net_cash_effect": round(budget, 2),
                            "tx_cost_usd": 0.0,
                            "shares_delta": 0.0,
                        }
                    )
                else:
                    if tk not in prices:
                        raise ValueError(f"Unsupported ticker '{tk}' in selected contribution.")
                    px = float(prices[tk])
                    net_buy = budget / (1.0 + tau)
                    cost_i = budget - net_buy
                    shares_added = net_buy / px
                    h = _get_or_create_holding(post_port, tk, px)
                    h.quantity = float(h.quantity) + shares_added
                    gross_traded += net_buy
                    tx_cost += cost_i
                    per_ticker_actions.append(
                        {
                            "ticker": tk,
                            "direction": "BUY",
                            "gross_dollars": round(net_buy, 2),
                            "net_cash_effect": round(-budget, 2),
                            "tx_cost_usd": round(cost_i, 2),
                            "shares_delta": round(shares_added, 4),
                        }
                    )

        net_external = amt

    _cleanup_zero_holdings(post_port)
    post_port.cash_balance = round(float(post_port.cash_balance), 6)

    # Guard against draining 100% of the portfolio to $0 where weights are undefined
    approx_post_value = float(post_port.cash_balance) + sum(
        float(h.quantity) * float(prices.get(str(h.ticker).upper(), 0.0)) for h in post_port.holdings
    )
    if approx_post_value < 1.0:
        raise ValueError("Withdrawal leaves less than $1.00 in the portfolio; retain at least $1.00 in holdings or cash.")

    post_an = analyze_portfolio(post_port)
    turnover_pct = (gross_traded / pre_total * 100.0) if pre_total > 0 else 0.0
    post_mandate = evaluate_mandate(post_port, post_an, turnover_pct=turnover_pct)

    expected_post_total = pre_total + net_external - tx_cost
    recon_err = abs(float(post_an["total_value"]) - expected_post_total)
    recon_ok = recon_err < 0.05

    pre_var_usd = float(pre_an["parametric_downside_risk"].get("one_year_95_var_usd") or 0.0)
    post_var_usd = float(post_an["parametric_downside_risk"].get("one_year_95_var_usd") or 0.0)

    # Check whether portfolio weights remained mathematically invariant (within 0.01%)
    all_keys = set(pre_an.get("weights", {}).keys()) | set(post_an.get("weights", {}).keys())
    max_w_diff = max(
        abs(float(post_an["weights"].get(k, 0.0)) - float(pre_an["weights"].get(k, 0.0)))
        for k in all_keys
    ) if all_keys else 0.0

    deltas = {
        "total_value_usd": round(float(post_an["total_value"]) - pre_total, 2),
        "cash_balance_usd": round(float(post_an["cash_balance"]) - pre_cash, 2),
        "expected_return_pp": round(
            float(post_an["modeled_forward"]["net_expected_return_pct"])
            - float(pre_an["modeled_forward"]["net_expected_return_pct"]),
            4,
        ),
        "expected_dollar_gain_usd": round(
            float(post_an["modeled_forward"]["expected_annual_dollar_gain"])
            - float(pre_an["modeled_forward"]["expected_annual_dollar_gain"]),
            2,
        ),
        "volatility_pp": round(
            float(post_an["modeled_forward"]["annualized_volatility_pct"])
            - float(pre_an["modeled_forward"]["annualized_volatility_pct"]),
            4,
        ),
        "sharpe_ratio_delta": round(
            float(post_an["modeled_forward"]["forward_sharpe_ratio"])
            - float(pre_an["modeled_forward"]["forward_sharpe_ratio"]),
            4,
        ),
        "var_95_pp": round(
            float(post_an["parametric_downside_risk"]["one_year_95_var_pct"])
            - float(pre_an["parametric_downside_risk"]["one_year_95_var_pct"]),
            2,
        ),
        "var_95_usd_delta": round(post_var_usd - pre_var_usd, 2),
        "turnover_pct": round(turnover_pct, 2),
    }

    return CashFlowImpact(
        simulated_only=True,
        flow_type=flow_u,
        funding_method=method_u,
        requested_amount_usd=round(amt, 2),
        net_external_cash_flow_usd=round(net_external, 2),
        cash_change_usd=round(float(post_an["cash_balance"]) - pre_cash, 2),
        gross_securities_traded_usd=round(gross_traded, 2),
        transaction_cost_usd=round(tx_cost, 2),
        turnover_pct=round(turnover_pct, 2),
        per_ticker_actions=per_ticker_actions,
        pre_portfolio=portfolio,
        post_portfolio=post_port,
        pre_analytics=pre_an,
        post_analytics=post_an,
        pre_mandate=pre_mandate,
        post_mandate=post_mandate,
        deltas=deltas,
        reconciliation_ok=recon_ok,
        reconciliation_error_usd=round(recon_err, 6),
        weights_invariant=(max_w_diff < 1e-4),
    )


def run_withdrawal_sensitivity_table(
    portfolio: Portfolio,
    amounts: tuple[float, ...] = (50_000.0, 100_000.0, 250_000.0, 500_000.0),
    funding_method: str = "PROPORTIONAL",
) -> List[Dict[str, Any]]:
    """Compare withdrawal amounts deterministically under the chosen liquidation method."""
    rows: List[Dict[str, Any]] = []
    for amt in amounts:
        try:
            imp = simulate_cash_flow(
                portfolio=portfolio,
                flow_type="WITHDRAWAL",
                amount=float(amt),
                funding_method=funding_method,
            )
            post_fwd = imp.post_analytics["modeled_forward"]
            post_var = imp.post_analytics["parametric_downside_risk"]
            rows.append(
                {
                    "status": "OK",
                    "withdrawal_usd": round(float(amt), 2),
                    "funding_method": imp.funding_method,
                    "post_total_value_usd": float(imp.post_analytics["total_value"]),
                    "post_cash_usd": float(imp.post_analytics["cash_balance"]),
                    "tx_cost_usd": imp.transaction_cost_usd,
                    "expected_net_return_pct": float(post_fwd["net_expected_return_pct"]),
                    "expected_dollar_gain_usd": float(post_fwd["expected_annual_dollar_gain"]),
                    "annual_volatility_pct": float(post_fwd["annualized_volatility_pct"]),
                    "forward_sharpe_ratio": float(post_fwd["forward_sharpe_ratio"]),
                    "var_95_pct": float(post_var["one_year_95_var_pct"]),
                    "var_95_usd": float(post_var.get("one_year_95_var_usd") or 0.0),
                    "mandate_status": imp.post_mandate.get("overall_verdict", "UNKNOWN"),
                    "error": None,
                }
            )
        except ValueError as exc:
            rows.append(
                {
                    "status": "UNAVAILABLE",
                    "withdrawal_usd": round(float(amt), 2),
                    "funding_method": str(funding_method).upper(),
                    "post_total_value_usd": None,
                    "post_cash_usd": None,
                    "tx_cost_usd": None,
                    "expected_net_return_pct": None,
                    "expected_dollar_gain_usd": None,
                    "annual_volatility_pct": None,
                    "forward_sharpe_ratio": None,
                    "var_95_pct": None,
                    "var_95_usd": None,
                    "mandate_status": "UNAVAILABLE",
                    "error": str(exc),
                }
            )
    return rows
