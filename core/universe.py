"""
core/universe.py — Supported Investment Universe & Capability Matrix

Defines the 12 MVP securities (6 equities + 6 funds) plus CASH, explicitly
recording asset class, sector, issuer exemption status, liquidity window,
SEC CIK, and supported vs. unsupported analytical modules.
"""

from __future__ import annotations

from typing import Dict, List
from core.models import SecurityCapabilities, SecurityMetadata


COMMON_AS_OF_DATE = "2026-12-04"


UNIVERSE: Dict[str, SecurityMetadata] = {
    "CASH": SecurityMetadata(
        ticker="CASH",
        name="U.S. Dollar Cash Balance",
        asset_class="cash",
        sector="Cash & Equivalents",
        issuer="U.S. Dollar",
        exempt_from_issuer_limit=True,
        reserve_eligible=True,
        redemption_days=0,
        expense_ratio=0.0,
        approx_effective_duration=0.0,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=False,
            dcf_valuation=False,
            ai_disclosure_review=False,
            dcf_status_label="Not Applicable",
            limitation_note="Cash instrument; zero price duration.",
        ),
    ),
    # ------------------------------------------------------------------
    # Individual Equities (6)
    # ------------------------------------------------------------------
    "IREN": SecurityMetadata(
        ticker="IREN",
        name="IREN Limited",
        asset_class="equity",
        sector="Information Technology / AI Infrastructure",
        issuer="IREN Limited",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0001878848",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=True,
            ai_disclosure_review=True,
            dcf_status_label="Full 3-Statement FCFF DCF Supported",
            limitation_note=(
                "FY2024 reported under IFRS on Form 20-F before FY2025-FY2026 US GAAP Form 10-K "
                "transition; pro-forma model uses audited FY2026 10-K baseline with zero inventory "
                "and hyperscaler customer prepayments."
            ),
        ),
    ),
    "AAPL": SecurityMetadata(
        ticker="AAPL",
        name="Apple Inc.",
        asset_class="equity",
        sector="Information Technology",
        issuer="Apple Inc.",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0000320193",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=True,
            ai_disclosure_review=True,
            dcf_status_label="Full 3-Statement FCFF DCF Supported",
            limitation_note=(
                "Standard industrial/tech working capital and buyback structure; negative working "
                "capital and debt-funded buybacks trigger Burry leverage flags."
            ),
        ),
    ),
    "NVDA": SecurityMetadata(
        ticker="NVDA",
        name="NVIDIA Corporation",
        asset_class="equity",
        sector="Information Technology / Semiconductors",
        issuer="NVIDIA Corporation",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0001045810",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=False,
            ai_disclosure_review=True,
            dcf_status_label="MVP: Screening & Portfolio Analytics Only (DCF Deferred)",
            limitation_note=(
                "MVP prioritizes IREN and AAPL for full 3-statement DCF. NVDA supports SEC XBRL "
                "screening, historical/CAPM risk analytics, and disclosure review."
            ),
        ),
    ),
    "MSFT": SecurityMetadata(
        ticker="MSFT",
        name="Microsoft Corporation",
        asset_class="equity",
        sector="Information Technology / Cloud",
        issuer="Microsoft Corporation",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0000789019",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=False,
            ai_disclosure_review=True,
            dcf_status_label="MVP: Screening & Portfolio Analytics Only (DCF Deferred)",
            limitation_note=(
                "MVP prioritizes IREN and AAPL for full 3-statement DCF. MSFT supports SEC XBRL "
                "screening, historical/CAPM risk analytics, and disclosure review."
            ),
        ),
    ),
    "COST": SecurityMetadata(
        ticker="COST",
        name="Costco Wholesale Corporation",
        asset_class="equity",
        sector="Consumer Staples",
        issuer="Costco Wholesale Corporation",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0000909832",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=False,
            ai_disclosure_review=True,
            dcf_status_label="MVP: Screening & Portfolio Analytics Only (DCF Deferred)",
            limitation_note=(
                "Supports Legend Panel & threshold probe (CR=1.06 vs 2.00) plus portfolio analytics; "
                "full DCF deferred in MVP."
            ),
        ),
    ),
    "JPM": SecurityMetadata(
        ticker="JPM",
        name="JPMorgan Chase & Co.",
        asset_class="equity",
        sector="Financials / Banking",
        issuer="JPMorgan Chase & Co.",
        exempt_from_issuer_limit=False,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0,
        cik="0000019617",
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            legend_screening=True,
            dcf_valuation=False,
            ai_disclosure_review=True,
            dcf_status_label="UNSUPPORTED / REFUSED (Financial Institution)",
            limitation_note=(
                "Commercial bank: industrial CapEx and current assets/liabilities are not reported "
                "in SEC XBRL, and deposits function as operating financing. Standard FCFF DCF is "
                "methodologically invalid and explicitly refused."
            ),
        ),
    ),
    # ------------------------------------------------------------------
    # Exchange-Traded Funds / Core Asset Sleeves (6)
    # ------------------------------------------------------------------
    "SPY": SecurityMetadata(
        ticker="SPY",
        name="SPDR S&P 500 ETF Trust",
        asset_class="equity",
        sector="Broad U.S. Equity Index",
        issuer="Diversified Fund",
        exempt_from_issuer_limit=True,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.000945,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Pooled Index ETF)",
            limitation_note="Pooled equity index ETF; exempt from corporate single-issuer limit.",
        ),
    ),
    "QQQ": SecurityMetadata(
        ticker="QQQ",
        name="Invesco QQQ Trust",
        asset_class="equity",
        sector="U.S. Large-Cap Growth / Nasdaq-100",
        issuer="Diversified Fund",
        exempt_from_issuer_limit=True,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0020,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Pooled Index ETF)",
            limitation_note="Pooled equity index ETF; heavy mega-cap tech overlap with AAPL/MSFT/NVDA.",
        ),
    ),
    "ACWI": SecurityMetadata(
        ticker="ACWI",
        name="iShares MSCI ACWI ETF",
        asset_class="equity",
        sector="Global All-Country Equity Index",
        issuer="Diversified Fund",
        exempt_from_issuer_limit=True,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0032,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Pooled Index ETF)",
            limitation_note="Pooled global equity index ETF; maps to Project 2 Global Equity sleeve.",
        ),
    ),
    "BIL": SecurityMetadata(
        ticker="BIL",
        name="SPDR Bloomberg 1-3 Month T-Bill ETF",
        asset_class="sovereign_short",
        sector="U.S. Sovereign T-Bills",
        issuer="U.S. Treasury",
        exempt_from_issuer_limit=True,
        reserve_eligible=True,
        redemption_days=1,
        expense_ratio=0.00135,
        approx_effective_duration=0.15,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Sovereign T-Bill ETF)",
            limitation_note="Reserve-eligible sovereign liquidity sleeve; ~0.15 yr duration.",
        ),
    ),
    "IEF": SecurityMetadata(
        ticker="IEF",
        name="iShares 7-10 Year Treasury Bond ETF",
        asset_class="sovereign_bond",
        sector="Intermediate U.S. Treasuries",
        issuer="U.S. Treasury",
        exempt_from_issuer_limit=True,
        reserve_eligible=True,
        redemption_days=1,
        expense_ratio=0.0015,
        approx_effective_duration=7.3,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Sovereign Bond ETF)",
            limitation_note=(
                "Reserve-eligible U.S. sovereign ETF; ~7.3 yr effective duration exposes portfolio "
                "to immediate mark-to-market price loss when DGS10 rises."
            ),
        ),
    ),
    "LQD": SecurityMetadata(
        ticker="LQD",
        name="iShares iBoxx $ Investment Grade Corporate Bond ETF",
        asset_class="ig_credit",
        sector="U.S. Investment-Grade Corporate Credit",
        issuer="Diversified Fund",
        exempt_from_issuer_limit=True,
        reserve_eligible=False,
        redemption_days=1,
        expense_ratio=0.0014,
        approx_effective_duration=8.2,
        capabilities=SecurityCapabilities(
            portfolio_analytics=True,
            dcf_status_label="Not Applicable (Pooled Credit ETF)",
            limitation_note=(
                "Pooled IG corporate bond ETF; not reserve-eligible; ~8.2 yr effective duration "
                "creates sensitivity to both DGS10 and credit spreads."
            ),
        ),
    ),
}


SUPPORTED_EQUITIES: List[str] = ["IREN", "AAPL", "NVDA", "MSFT", "COST", "JPM"]
SUPPORTED_FUNDS: List[str] = ["SPY", "QQQ", "ACWI", "BIL", "IEF", "LQD"]
ALL_MARKET_TICKERS: List[str] = SUPPORTED_EQUITIES + SUPPORTED_FUNDS
