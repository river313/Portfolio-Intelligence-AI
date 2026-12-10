"""
ai/workflow_router.py — Bounded Natural-Language Financial Workflow Router

Parses bounded natural-language requests into verified workflow destinations:
  - COMPREHENSIVE_PORTFOLIO ("Analyze my portfolio...")
  - WITHDRAWAL_SIM ("What happens if I withdraw $250,000?")
  - CONTRIBUTION_SIM ("What if I add $100,000?")
  - TRADE_SIMULATION ("What happens if I buy $50,000 more of IREN?" / "sell $50,000 of Apple?")
  - STRESS_SIM ("What happens if interest rates increase by 100 basis points?")
  - CORPORATE_AND_PORTFOLIO ("Analyze IREN's valuation and its impact on my portfolio.")
  - CORPORATE_RESEARCH ("Research IREN valuation and 10-K risks")
  - RISK_ANALYSIS ("Understand my risk and stress test losses")
  - EXECUTIVE_REPORT ("Generate a complete executive portfolio report")
  - SIMPLE_QA (targeted metric/risk Q&A answered directly in conversation thread)

Never executes trades, withdrawals, or portfolio changes directly — only builds
structured proposals for human clarification, confirmation, and deterministic execution.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from ai.client import call_genai_chat, extract_json_payload, get_ai_config
from core.models import Portfolio
from core.universe import ALL_MARKET_TICKERS, UNIVERSE

DCF_ELIGIBLE_TICKERS = {t for t, m in UNIVERSE.items() if m.capabilities.dcf_valuation}

COMPANY_ALIASES: Dict[str, str] = {
    "APPLE": "AAPL",
    "IREN": "IREN",
    "IRIS ENERGY": "IREN",
    "MICROSOFT": "MSFT",
    "NVIDIA": "NVDA",
    "JPMORGAN": "JPM",
    "JP MORGAN": "JPM",
    "EXXON": "XOM",
    "EXXONMOBIL": "XOM",
    "TREASURY": "IEF",
    "BONDS": "IEF",
    "SP500": "SPY",
    "S&P 500": "SPY",
    "S&P": "SPY",
    "NASDAQ": "QQQ",
    "CASH": "CASH",
}


def _find_tickers(text_up: str) -> List[str]:
    hits: List[str] = []
    for t in ALL_MARKET_TICKERS:
        if re.search(rf"\b{re.escape(t)}\b", text_up):
            hits.append(t)
    for alias, t in COMPANY_ALIASES.items():
        if t == "CASH":
            continue
        if re.search(rf"\b{re.escape(alias)}\b", text_up) and t not in hits:
            hits.append(t)
    return hits


def _extract_dollar_or_share_amount(q: str) -> tuple[Optional[float], Optional[str]]:
    m_dollar = re.search(r"\$\s*([\d,]+(?:\.\d+)?)(?:\s*(?:([kKmMbB])\b|billion\b|million\b|thousand\b))?", q, re.IGNORECASE)
    if m_dollar:
        raw = float(m_dollar.group(1).replace(",", ""))
        suffix = m_dollar.group(0)[len(m_dollar.group(1)):].lower()
        mult = (m_dollar.group(2) or "").lower()
        if mult == "k" or "thousand" in suffix:
            raw *= 1_000.0
        elif mult == "m" or "million" in suffix:
            raw *= 1_000_000.0
        elif mult == "b" or "billion" in suffix:
            raw *= 1_000_000_000.0
        return round(raw, 2), "dollars"

    m_word_dollar = re.search(r"\b([\d,]+(?:\.\d+)?)\s*(?:dollars|usd)\b", q, re.IGNORECASE)
    if m_word_dollar:
        return round(float(m_word_dollar.group(1).replace(",", "")), 2), "dollars"

    m_shares = re.search(r"\b([\d,]+(?:\.\d+)?)\s*shares?\b", q, re.IGNORECASE)
    if m_shares:
        return round(float(m_shares.group(1).replace(",", "")), 4), "shares"

    return None, None


def _default_dcf_ticker(portfolio: Portfolio) -> str:
    held = [h.ticker.upper() for h in portfolio.holdings if h.ticker.upper() in DCF_ELIGIBLE_TICKERS]
    return held[0] if held else "IREN"


def parse_cash_flow_intent(
    query: str,
    portfolio: Portfolio,
    conversation_context: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Detect external portfolio cash flow queries (withdrawals / deposits), including
    contextual follow-ups like 'What if I withdraw only $100,000 instead?'.
    """
    q = (query or "").strip()
    if not q:
        return None
    q_up = q.upper()
    tickers = _find_tickers(q_up)

    has_withdraw = any(kw in q_up for kw in ("WITHDRAW", "WITHDRAWAL", "TAKE OUT", "PULL OUT", "CASH OUT", "REDEMPTION"))
    has_contrib = any(kw in q_up for kw in ("ADD ", "DEPOSIT", "CONTRIBUTE", "CONTRIBUTION", "PUT IN"))

    if has_contrib and not has_withdraw and tickers and any(prep in q_up for prep in (f" OF {tickers[0]}", f" TO {tickers[0]}", f" IN {tickers[0]}", f" {tickers[0]}")):
        if not any(w in q_up for w in ("CONTRIBUTION", "CONTRIBUTE", "DEPOSIT", "PORTFOLIO")):
            return None

    if not has_withdraw and not has_contrib:
        return None

    flow_type = "WITHDRAWAL" if has_withdraw else "CONTRIBUTION"
    amount, mode = _extract_dollar_or_share_amount(q)
    if mode != "dollars":
        amount = None

    funding_method: Optional[str] = None
    if flow_type == "WITHDRAWAL":
        if any(kw in q_up for kw in ("PROPORTIONAL", "PRO-RATA", "PRO RATA", "ACROSS ALL", "EQUALLY")):
            funding_method = "PROPORTIONAL"
        elif any(kw in q_up for kw in ("CASH FIRST", "CASH-FIRST", "AVAILABLE CASH FIRST", "CASH THEN")):
            funding_method = "CASH_FIRST"
        elif any(kw in q_up for kw in ("SELECT", "SPECIFIC HOLDING", "CHOOSE HOLDING")) or tickers:
            funding_method = "SELECTED"
        elif (
            conversation_context
            and conversation_context.get("last_flow_type") == "WITHDRAWAL"
            and conversation_context.get("last_funding_method") in ("PROPORTIONAL", "CASH_FIRST")
            and any(kw in q_up for kw in ("ONLY ", "INSTEAD", "WHAT IF I WITHDRAW", "CHANGE THAT TO", "MAKE IT"))
        ):
            funding_method = str(conversation_context["last_funding_method"])
    else:
        if any(kw in q_up for kw in ("HOLD AS CASH", "KEEP AS CASH", "IN CASH", "AS CASH", "CASH ONLY")):
            funding_method = "CASH"
        elif any(kw in q_up for kw in ("PROPORTIONAL", "PRO-RATA", "PRO RATA", "CURRENT WEIGHTS", "ACROSS ALL")):
            funding_method = "PROPORTIONAL"
        elif any(kw in q_up for kw in ("SELECT", "ALLOCATE TO", "SPLIT BETWEEN")):
            funding_method = "SELECTED"
        elif (
            conversation_context
            and conversation_context.get("last_flow_type") == "CONTRIBUTION"
            and conversation_context.get("last_funding_method") in ("CASH", "PROPORTIONAL")
            and any(kw in q_up for kw in ("ONLY ", "INSTEAD"))
        ):
            funding_method = str(conversation_context["last_funding_method"])

    missing_fields: List[str] = []
    if amount is None or amount <= 0:
        missing_fields.append("amount")
    if funding_method is None:
        missing_fields.append("funding_method")

    clarification_q = None
    if flow_type == "WITHDRAWAL" and "funding_method" in missing_fields:
        amt_label = f"${amount:,.0f}" if amount else "this withdrawal"
        clarification_q = (
            f"How should {amt_label} be funded? Because the liquidation method changes cash, tax/fee drag, and portfolio risk: "
            "Proportional across all holdings & cash, Cash-First, or Selected holdings."
        )
    elif flow_type == "CONTRIBUTION" and "funding_method" in missing_fields:
        amt_label = f"${amount:,.0f}" if amount else "this contribution"
        clarification_q = (
            f"How would you like to allocate {amt_label}: retain as cash, invest proportionally at current weights, "
            "or allocate across selected securities?"
        )

    return {
        "intent_type": "CASH_FLOW_SIM",
        "flow_type": flow_type,
        "amount": amount,
        "funding_method": funding_method,
        "reused_prior_method": funding_method is not None and not any(
            kw in q_up for kw in ("PROPORTIONAL", "PRO-RATA", "CASH FIRST", "CASH-FIRST", "SELECT", "IN CASH")
        ),
        "referenced_tickers": tickers,
        "missing_fields": missing_fields,
        "clarification_needed": len(missing_fields) > 0,
        "clarification_question": clarification_q,
        "original_query": q,
        "requires_confirmation": True,
        "summary": (
            f"Simulated {flow_type.title()}: "
            f"{'$' + f'{amount:,.0f}' if amount else 'amount needed'}"
            + (f" via {funding_method}" if funding_method else " (choose funding method)")
        ),
    }


def parse_trade_workflow_intent(query: str, portfolio: Portfolio) -> Optional[Dict[str, Any]]:
    """
    Parse natural-language trade questions into a structured proposal requiring confirmation.
    Returns None when the prompt is an open-ended analytical question or external cash flow.
    """
    q = (query or "").strip()
    if not q:
        return None
    q_up = q.upper()

    if any(kw in q_up for kw in ("WITHDRAW", "WITHDRAWAL", "TAKE OUT", "PULL OUT", "CASH OUT")):
        return None

    tickers = _find_tickers(q_up)
    if not tickers:
        return None

    is_buy = any(w in q_up for w in ("BUY", "ADD", "INCREASE", "PURCHASE"))
    is_sell = any(w in q_up for w in ("SELL", "REDUCE", "TRIM", "CUT"))
    if not (is_buy or is_sell):
        return None

    held = {h.ticker.upper() for h in portfolio.holdings}
    target_ticker = tickers[0]
    if is_buy:
        action = "INCREASE" if target_ticker in held else "BUY"
    else:
        action = "SELL" if "SELL" in q_up else "REDUCE"

    amount, amount_mode = _extract_dollar_or_share_amount(q)

    funding_source: Optional[str] = None
    funding_ticker: Optional[str] = None
    if action in ("BUY", "INCREASE"):
        if "FROM CASH" in q_up or "USING CASH" in q_up or "WITH CASH" in q_up:
            funding_source = "CASH"
        elif "NEW CASH" in q_up or "NEW CAPITAL" in q_up or "CONTRIBUTION" in q_up:
            funding_source = "NEW_CONTRIBUTION"
        elif len(tickers) >= 2 and any(w in q_up for w in ("SELL ", "FROM ", "FUND WITH ", "ROTATE ")):
            funding_source = "SELL_EXISTING"
            funding_ticker = tickers[1]
    else:
        funding_source = "PROCEEDS_TO_CASH"

    missing_fields: List[str] = []
    if amount is None:
        missing_fields.append("amount")
    if action in ("BUY", "INCREASE") and funding_source is None:
        missing_fields.append("funding_source")

    clarification_q = None
    if missing_fields:
        if "funding_source" in missing_fields and "amount" not in missing_fields:
            clarification_q = (
                f"How should the ${amount:,.0f} {action.lower()} of {target_ticker} be funded: "
                "from existing cash, rotating from another holding, or a new cash contribution?"
            )
        else:
            clarification_q = f"Specify dollar/share amount and funding source for {target_ticker}."

    return {
        "intent_type": "TRADE_SIMULATION",
        "action": action,
        "ticker": target_ticker,
        "ticker_name": UNIVERSE[target_ticker].name,
        "amount": amount,
        "amount_mode": amount_mode or "dollars",
        "funding_source": funding_source,
        "funding_ticker": funding_ticker,
        "missing_fields": missing_fields,
        "clarification_needed": len(missing_fields) > 0,
        "clarification_question": clarification_q,
        "original_query": q,
        "requires_confirmation": True,
        "summary": (
            f"{action} "
            + (f"${amount:,.0f}" if amount_mode == "dollars" and amount else (f"{amount} shares" if amount else "unspecified amount"))
            + f" of {target_ticker}"
            + (f" funded by {funding_source}" if funding_source else " (funding source needed)")
        ),
    }


def parse_stress_workflow_intent(query: str, portfolio: Portfolio) -> Optional[Dict[str, Any]]:
    """Detect structured macro/interest-rate or corporate shock queries like '+100 bps'."""
    q = (query or "").strip()
    if not q:
        return None
    q_up = q.upper()
    tickers = _find_tickers(q_up)
    target_tk = next((t for t in tickers if t in DCF_ELIGIBLE_TICKERS), _default_dcf_ticker(portfolio))

    dgs10_bps = 0
    eq_shock_pct = 0.0
    rev_shift = 0.0
    matched_shock = False

    # Interest rate / Treasury yield shift in basis points or percentage points
    m_bps = re.search(r"([+-]?\d+(?:\.\d+)?)\s*(?:bps|basis\s*points?)", q, re.IGNORECASE)
    if m_bps and any(w in q_up for w in ("RATE", "RATES", "YIELD", "TREASURY", "DGS10", "INCREASE", "RISE", "HIKE", "DROP", "CUT")):
        val = int(round(float(m_bps.group(1))))
        if any(w in q_up for w in ("DECREASE", "DROP", "FALL", "CUT", "LOWER")) and val > 0:
            val = -val
        dgs10_bps = max(-300, min(500, val))
        matched_shock = True
    elif any(w in q_up for w in ("INTEREST RATE", "RATES INCREASE", "YIELD SHOCK", "TREASURY YIELD")):
        m_pct = re.search(r"([+-]?\d+(?:\.\d+)?)\s*(?:%|percentage\s*points?)", q, re.IGNORECASE)
        if m_pct:
            val = int(round(float(m_pct.group(1)) * 100.0))
            if any(w in q_up for w in ("DECREASE", "DROP", "FALL", "CUT", "LOWER")) and val > 0:
                val = -val
            dgs10_bps = max(-300, min(500, val))
            matched_shock = True

    # Broad market shock
    if any(w in q_up for w in ("MARKET DROP", "MARKET CRASH", "MARKET SHOCK", "EQUITY SHOCK", "S&P DROPS", "MARKET FALLS")):
        m_eq = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", q, re.IGNORECASE)
        if m_eq:
            sh = float(m_eq.group(1)) / 100.0
            if sh > 0 and any(w in q_up for w in ("DROP", "FALL", "CRASH", "DECLINE", "DOWN")):
                sh = -sh
            eq_shock_pct = max(-0.40, min(0.25, sh))
            matched_shock = True

    if not matched_shock:
        return None

    return {
        "intent_type": "STRESS_SIM",
        "target_ticker": target_tk,
        "dgs10_shift_bps": dgs10_bps,
        "equity_market_shock_pct": eq_shock_pct,
        "revenue_growth_shift_pp": rev_shift,
        "gross_margin_override": None,
        "capex_multiplier": 1.0,
        "original_query": q,
        "requires_confirmation": True,
        "summary": (
            f"Macro / Corporate Stress Test ({target_tk} anchor): "
            f"DGS10 {dgs10_bps:+d} bps | Equity shock {eq_shock_pct * 100:+.1f}%"
        ),
    }


def _optional_llm_route_fallback(query: str, portfolio: Portfolio) -> Optional[Dict[str, Any]]:
    """Bounded Purdue LLM fallback for phrasing not caught by deterministic rules."""
    if not get_ai_config()["api_key_configured"]:
        return None
    sys_p = (
        "You are a strict financial query router. Return ONLY JSON with keys: "
        "route (one of COMPREHENSIVE_PORTFOLIO, WITHDRAWAL_SIM, CONTRIBUTION_SIM, TRADE_SIMULATION, "
        "STRESS_SIM, CORPORATE_AND_PORTFOLIO, CORPORATE_RESEARCH, RISK_ANALYSIS, EXECUTIVE_REPORT, SIMPLE_QA), "
        "ticker (string or null), amount_usd (number or null), dgs10_shift_bps (integer or 0), "
        "summary (short 1-line description). Never invent financial results."
    )
    usr_p = f"Active holdings: {[h.ticker for h in portfolio.holdings]}.\nUser query: {query}"
    try:
        env = call_genai_chat(sys_p, usr_p, timeout_sec=12, temperature=0.0)
        if env.status != "OK" or not env.raw_text:
            return None
        obj = extract_json_payload(env.raw_text)
        if not obj or obj.get("route") not in {
            "COMPREHENSIVE_PORTFOLIO",
            "WITHDRAWAL_SIM",
            "CONTRIBUTION_SIM",
            "TRADE_SIMULATION",
            "STRESS_SIM",
            "CORPORATE_AND_PORTFOLIO",
            "CORPORATE_RESEARCH",
            "RISK_ANALYSIS",
            "EXECUTIVE_REPORT",
            "SIMPLE_QA",
        }:
            return None
        return obj
    except Exception:
        return None


def detect_analytical_workflow_route(
    query: str,
    portfolio: Portfolio,
    allow_llm_fallback: bool = False,
    conversation_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Classify any natural-language user prompt into the appropriate guided workspace route.
    Supports contextual follow-ups (method comparison, revised withdrawal sizes, volatility/gain
    follow-up questions) while preserving strict backward compatibility.
    """
    q = (query or "").strip()
    q_up = q.upper()
    tickers = _find_tickers(q_up)
    ctx_in = conversation_context or {}

    # 0. Contextual withdrawal comparison follow-up ("Compare that with cash-first", "Compare with proportional")
    if (
        ctx_in.get("last_flow_type") == "WITHDRAWAL"
        and ctx_in.get("last_amount")
        and any(kw in q_up for kw in ("COMPARE", "VS", "VERSUS"))
        and any(kw in q_up for kw in ("CASH-FIRST", "CASH FIRST", "PROPORTIONAL"))
    ):
        amt, mode = _extract_dollar_or_share_amount(q)
        cmp_amt = float(amt) if (amt and mode == "dollars") else float(ctx_in["last_amount"])
        return {
            "route": "WITHDRAWAL_COMPARE",
            "amount": cmp_amt,
            "ticker": None,
            "summary": f"Compare Proportional vs. Cash-First Withdrawal (${cmp_amt:,.0f})",
        }

    # 1. Explicit cash flow request (withdrawal / deposit)
    cf = parse_cash_flow_intent(q, portfolio, conversation_context=ctx_in)
    if cf is not None:
        route_name = "WITHDRAWAL_SIM" if cf["flow_type"] == "WITHDRAWAL" else "CONTRIBUTION_SIM"
        return {
            "route": route_name,
            "cashflow_intent": cf,
            "ticker": None,
            "summary": cf["summary"],
        }

    # 2. Contextual explanation follow-up ("Why did volatility increase?", "How would this affect my annual expected gain?")
    if ctx_in.get("last_summary") and (
        any(kw in q_up for kw in ("WHY DID VOLATILITY", "WHY DID RISK", "WHY DID EXPECTED", "HOW WOULD THIS AFFECT", "AFFECT MY ANNUAL EXPECTED GAIN", "WHY DID THAT"))
        or (q_up.startswith(("WHY DID", "HOW WOULD THIS")) and not tickers)
    ):
        return {
            "route": "CONTEXT_FOLLOWUP_QA",
            "ticker": tickers[0] if tickers else ctx_in.get("last_ticker"),
            "summary": "Contextual explanation of the most recent simulation or metric change",
        }

    # 3. Actionable single-security trade simulation
    trade = parse_trade_workflow_intent(q, portfolio)
    if trade is not None:
        return {
            "route": "TRADE_SIMULATION",
            "trade_intent": trade,
            "ticker": trade["ticker"],
            "summary": trade["summary"],
        }

    # 4. Structured macro / rate stress shock (e.g. "+100 basis points")
    stress = parse_stress_workflow_intent(q, portfolio)
    if stress is not None:
        return {
            "route": "STRESS_SIM",
            "stress_intent": stress,
            "ticker": stress["target_ticker"],
            "summary": stress["summary"],
        }

    # 5. Executive report generation
    if any(
        kw in q_up
        for kw in (
            "EXECUTIVE REPORT",
            "EXECUTIVE PORTFOLIO REPORT",
            "COMPLETE EXECUTIVE",
            "GENERATE A REPORT",
            "INVESTMENT COMMITTEE REPORT",
        )
    ):
        return {
            "route": "EXECUTIVE_REPORT",
            "ticker": None,
            "summary": "Generate a complete 12-section Executive Portfolio Report.",
        }

    # 6. Combined Corporate Valuation + Portfolio Impact (e.g. "Analyze IREN's valuation and its impact on my portfolio" or "How does IREN's valuation affect my portfolio?")
    if (
        tickers
        and any(kw in q_up for kw in ("VALUATION", "INTRINSIC", "DCF", "IMPACT", "AFFECT"))
        and "PORTFOLIO" in q_up
    ):
        return {
            "route": "CORPORATE_AND_PORTFOLIO",
            "ticker": tickers[0],
            "summary": f"Corporate Valuation & Portfolio Impact Analysis for {tickers[0]}",
        }

    # 7. Corporate research focus when a company is named for deep valuation/10-K/filings/drivers
    if tickers and any(
        kw in q_up
        for kw in ("RESEARCH", "VALUATION", "INTRINSIC", "10-K", "FILING", "DCF", "FAIR VALUE", "OPERATING DRIVER", "FUNDAMENTAL")
    ):
        return {
            "route": "CORPORATE_RESEARCH",
            "ticker": tickers[0],
            "summary": f"Guided Corporate Research & Valuation for {tickers[0]}",
        }

    # 7. Conversational single-topic Q&A ("Why is IREN contributing so much...", "How can I reduce...", "What is my current cash weight?")
    is_direct_question = (
        q_up.startswith(("WHY ", "HOW ", "WHAT IS ", "WHICH ", "DOES ", "CAN "))
        and not any(kw in q_up for kw in ("STRESS TEST", "STRESS-TEST", "ANALYZE MY PORTFOLIO", "FULL PORTFOLIO"))
    )
    if is_direct_question:
        return {
            "route": "SIMPLE_QA",
            "ticker": tickers[0] if tickers else None,
            "summary": "Grounded conversational Q&A",
        }

    # 8. Risk & Stress analysis
    if any(
        kw in q_up
        for kw in (
            "RISK",
            "STRESS",
            "VOLATILITY",
            "VAR",
            "VALUE AT RISK",
            "DOWNSIDE",
            "CRASH",
            "CONCENTRATION",
            "RESTRICTION",
            "MANDATE",
            "IMPROVE MY PORTFOLIO",
        )
    ):
        if any(kw in q_up for kw in ("ANALYZE MY PORTFOLIO", "PERFORMANCE", "ALLOCATION", "OVERALL", "STRENGTHS", "WEAKNESSES")):
            return {
                "route": "COMPREHENSIVE_PORTFOLIO",
                "ticker": tickers[0] if tickers else None,
                "summary": "Guided Portfolio Analysis (performance, risk, restrictions, improvements)",
            }
        return {
            "route": "RISK_ANALYSIS",
            "ticker": tickers[0] if tickers else None,
            "summary": "Guided Risk & Stress Testing (concentration, VaR, liquidity, mandate)",
        }

    # 9. Comprehensive portfolio review
    if any(
        kw in q_up
        for kw in (
            "ANALYZE MY PORTFOLIO",
            "PORTFOLIO ANALYSIS",
            "REVIEW MY PORTFOLIO",
            "FULL PORTFOLIO",
            "PORTFOLIO HEALTH",
            "IMPROVE",
            "REBALANCE",
            "PERFORMANCE",
            "ALLOCATION",
        )
    ):
        return {
            "route": "COMPREHENSIVE_PORTFOLIO",
            "ticker": tickers[0] if tickers else None,
            "summary": "Guided Portfolio Analysis (performance, risk, restrictions, improvements)",
        }

    # 10. Optional bounded Purdue LLM fallback for phrasing not matched above
    if allow_llm_fallback and len(q.split()) >= 4:
        llm_hit = _optional_llm_route_fallback(q, portfolio)
        if llm_hit and llm_hit.get("route") != "SIMPLE_QA":
            r_name = llm_hit["route"]
            tk = llm_hit.get("ticker")
            amt = llm_hit.get("amount_usd")
            if r_name == "WITHDRAWAL_SIM":
                return {
                    "route": "WITHDRAWAL_SIM",
                    "cashflow_intent": {
                        "intent_type": "CASH_FLOW_SIM",
                        "flow_type": "WITHDRAWAL",
                        "amount": float(amt) if amt else None,
                        "funding_method": None,
                        "referenced_tickers": [],
                        "missing_fields": ["funding_method"] + ([] if amt else ["amount"]),
                        "clarification_needed": True,
                        "clarification_question": "Choose liquidation method: proportional, cash-first, or selected holdings.",
                        "original_query": q,
                        "requires_confirmation": True,
                        "summary": llm_hit.get("summary") or "Simulated Portfolio Withdrawal",
                    },
                    "ticker": None,
                    "summary": llm_hit.get("summary") or "Simulated Portfolio Withdrawal",
                }
            if r_name == "CONTRIBUTION_SIM":
                return {
                    "route": "CONTRIBUTION_SIM",
                    "cashflow_intent": {
                        "intent_type": "CASH_FLOW_SIM",
                        "flow_type": "CONTRIBUTION",
                        "amount": float(amt) if amt else None,
                        "funding_method": None,
                        "referenced_tickers": [],
                        "missing_fields": ["funding_method"] + ([] if amt else ["amount"]),
                        "clarification_needed": True,
                        "clarification_question": "Choose contribution allocation: keep in cash, proportional, or selected securities.",
                        "original_query": q,
                        "requires_confirmation": True,
                        "summary": llm_hit.get("summary") or "Simulated Portfolio Contribution",
                    },
                    "ticker": None,
                    "summary": llm_hit.get("summary") or "Simulated Portfolio Contribution",
                }
            if r_name in ("COMPREHENSIVE_PORTFOLIO", "RISK_ANALYSIS", "CORPORATE_RESEARCH", "CORPORATE_AND_PORTFOLIO", "EXECUTIVE_REPORT"):
                return {
                    "route": r_name,
                    "ticker": tk if tk in UNIVERSE else None,
                    "summary": llm_hit.get("summary") or "AI-routed analytical workflow",
                }

    # Default direct grounded Q&A
    return {
        "route": "SIMPLE_QA",
        "ticker": tickers[0] if tickers else None,
        "summary": "Quick grounded portfolio question",
    }
