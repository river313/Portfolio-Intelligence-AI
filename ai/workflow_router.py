"""
ai/workflow_router.py — Bounded Deterministic Natural-Language Workflow Router

Extracts explicit, structured simulation intents (action, supported universe ticker,
dollar/share amount, and funding source) from user questions so conversational requests
such as "What happens if I buy $50,000 more of IREN?" connect cleanly to confirmation-gated
deterministic trade simulation without arbitrary code execution or fabricated math.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.models import Portfolio
from core.universe import ALL_MARKET_TICKERS

COMPANY_ALIASES: Dict[str, str] = {
    "APPLE": "AAPL",
    "IREN": "IREN",
    "MICROSOFT": "MSFT",
    "NVIDIA": "NVDA",
    "COSTCO": "COST",
    "JPMORGAN": "JPM",
    "JP MORGAN": "JPM",
}


def _find_tickers(text_upper: str) -> List[str]:
    hits: List[tuple[int, str]] = []
    for tkr in ALL_MARKET_TICKERS:
        for m in re.finditer(rf"\b{re.escape(tkr)}\b", text_upper):
            hits.append((m.start(), tkr))
    for alias, tkr in COMPANY_ALIASES.items():
        for m in re.finditer(rf"\b{re.escape(alias)}\b", text_upper):
            hits.append((m.start(), tkr))
    hits.sort(key=lambda x: x[0])
    ordered: List[str] = []
    for _, tkr in hits:
        if tkr not in ordered:
            ordered.append(tkr)
    return ordered


def parse_trade_workflow_intent(query: str, portfolio: Portfolio) -> Optional[Dict[str, Any]]:
    """
    Detect an explicit buy/sell/increase/reduce simulation request against supported securities.
    Returns None for normal informational Q&A so analytical questions route straight to AI Q&A.
    """
    if not query or not query.strip():
        return None

    q_up = query.upper()
    action: Optional[str] = None
    if re.search(r"\b(INCREASE|ADD(?:\s+TO)?|BUY\s+MORE)\b", q_up):
        action = "INCREASE"
    elif re.search(r"\b(BUY|PURCHASE|INVEST)\b", q_up):
        action = "BUY"
    elif re.search(r"\b(REDUCE|TRIM|DECREASE|CUT)\b", q_up):
        action = "REDUCE"
    elif re.search(r"\b(SELL|LIQUIDATE|EXIT)\b", q_up):
        action = "SELL"

    if action is None:
        return None

    # Require explicit transaction framing or amount so general questions stay in AI Q&A
    dollar_m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)(?:\s*([KkMm])\b)?", q_up)
    share_m = re.search(r"\b([\d,]+(?:\.\d+)?)\s+SHARES?\b", q_up)
    tickers = _find_tickers(q_up)

    if not tickers and not (dollar_m or share_m):
        return None
    if not (dollar_m or share_m) and "SIMULATE" not in q_up and "WHAT HAPPENS IF" not in q_up:
        return None

    amount: Optional[float] = None
    amount_mode = "dollars"
    if dollar_m:
        raw = float(dollar_m.group(1).replace(",", ""))
        suffix = (dollar_m.group(2) or "").upper()
        if suffix == "K":
            raw *= 1_000.0
        elif suffix == "M":
            raw *= 1_000_000.0
        amount = raw
        amount_mode = "dollars"
    elif share_m:
        amount = float(share_m.group(1).replace(",", ""))
        amount_mode = "shares"

    target_ticker = tickers[0] if tickers else None
    held_map = {h.ticker.upper(): h.quantity for h in portfolio.holdings if h.quantity > 0}
    if target_ticker and action == "BUY" and target_ticker in held_map and "MORE" in q_up:
        action = "INCREASE"

    funding_source: Optional[str] = None
    funding_ticker: Optional[str] = None
    if action in ("BUY", "INCREASE"):
        if re.search(r"\b(FROM|USING|WITH|BY)\s+CASH\b", q_up):
            funding_source = "CASH"
        elif re.search(r"\b(NEW\s+CASH|NEW\s+CAPITAL|CONTRIBUTION|DEPOSIT)\b", q_up):
            funding_source = "NEW_CONTRIBUTION"
        elif re.search(r"\b(?:SELL|FUND(?:ED)?\s+BY\s+SELLING)\b", q_up) and len(tickers) >= 2:
            funding_source = "SELL_HOLDING"
            funding_ticker = tickers[1]

    missing: List[str] = []
    if not target_ticker:
        missing.append("target_ticker")
    if amount is None or amount <= 0:
        missing.append("amount")
    if action in ("BUY", "INCREASE") and funding_source is None:
        missing.append("funding_source")
    if funding_source == "SELL_HOLDING" and not funding_ticker:
        missing.append("funding_ticker")

    return {
        "intent_type": "TRADE_SIMULATION",
        "original_query": query.strip(),
        "action": action,
        "ticker": target_ticker,
        "amount": amount,
        "amount_mode": amount_mode,
        "funding_source": funding_source,
        "funding_ticker": funding_ticker,
        "missing_fields": missing,
        "requires_human_confirmation": True,
    }
