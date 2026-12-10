"""
core/models.py — Canonical Data Models for Portfolio Intelligence AI

Strict separation of concerns:
  - Companies, SEC financials, and valuation outputs
  - Portfolio holdings, flexible mandates, and transactions
  - Scenario definitions and corporate-to-portfolio transmission results
  - Guarded AI disclosure assessment records

Distinct return & risk concepts are explicitly typed so DCF valuation upside,
historical trailing returns, CAPM modeled expected returns, and scenario shocks
are never conflated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional


AssetClass = Literal["cash", "sovereign_short", "sovereign_bond", "ig_credit", "equity"]
TradeAction = Literal["BUY", "SELL", "INCREASE", "REDUCE", "REBALANCE"]
FundingSource = Literal["CASH", "SELL_HOLDING", "NEW_CONTRIBUTION"]
AIRoute = Literal["PURDUE_GENAI_API", "MANUAL_PROTOCOL", "UNAVAILABLE"]


@dataclass(frozen=True)
class SecurityCapabilities:
    """Explicit capability & limitation matrix per security."""
    portfolio_analytics: bool = True
    legend_screening: bool = False
    dcf_valuation: bool = False
    ai_disclosure_review: bool = False
    dcf_status_label: str = "Not Supported"
    limitation_note: str = ""


@dataclass(frozen=True)
class SecurityMetadata:
    """Reference metadata for each supported stock, fund, or cash instrument."""
    ticker: str
    name: str
    asset_class: AssetClass
    sector: str
    issuer: str
    exempt_from_issuer_limit: bool
    reserve_eligible: bool
    redemption_days: int
    expense_ratio: float
    cik: Optional[str] = None
    approx_effective_duration: Optional[float] = None
    capabilities: SecurityCapabilities = field(default_factory=SecurityCapabilities)


@dataclass
class Holding:
    """Single portfolio position with explicit quantity, market price, and weight."""
    ticker: str
    quantity: float
    market_price: float
    asset_class: AssetClass
    sector: str
    issuer: str
    exempt_from_issuer_limit: bool = False
    reserve_eligible: bool = False
    redemption_days: int = 1
    expense_ratio: float = 0.0
    price_as_of: str = ""

    @property
    def market_value(self) -> float:
        return self.quantity * self.market_price


@dataclass
class MandateConstraints:
    """Configurable portfolio mandate & policy parameters (not hardcoded to Meridian)."""
    preset_name: str = "Custom Balanced Portfolio"
    horizon_years: int = 5
    benchmark_ticker: str = "SPY"
    target_net_return_pct: Optional[float] = 6.50
    min_cash_pct: float = 0.00
    min_reserve_pct: float = 3.00
    min_liquidity_pct: float = 90.00
    liquidity_window_days: int = 5
    max_single_issuer_pct: float = 8.00
    max_sector_pct: Optional[float] = None
    max_equity_pct: float = 100.00
    max_volatility_pct: Optional[float] = None
    max_turnover_pct: float = 25.00
    downside_alert_pct: float = 10.00
    advisory_fee_bps: float = 10.0
    transaction_cost_bps: float = 10.0
    allow_short: bool = False
    allow_leverage: bool = False


@dataclass
class Portfolio:
    """Complete user or institutional portfolio state at a common as-of cutoff."""
    portfolio_id: str
    name: str
    as_of_date: str
    cash_balance: float
    holdings: List[Holding]
    constraints: MandateConstraints

    @property
    def invested_value(self) -> float:
        return sum(h.market_value for h in self.holdings)

    @property
    def total_value(self) -> float:
        return self.cash_balance + self.invested_value

    def weights_by_ticker(self) -> Dict[str, float]:
        tot = self.total_value
        if tot <= 0:
            raise ValueError("Total portfolio value must be strictly positive.")
        weights: Dict[str, float] = {"CASH": self.cash_balance / tot}
        for h in self.holdings:
            weights[h.ticker] = weights.get(h.ticker, 0.0) + (h.market_value / tot)
        return weights


@dataclass(frozen=True)
class TransactionRequest:
    """Validated trade simulation request."""
    action: TradeAction
    ticker: str
    dollar_amount: float
    funding_source: FundingSource = "CASH"
    funding_ticker: Optional[str] = None
    note: str = ""

    def validate(self) -> None:
        if self.dollar_amount <= 0:
            raise ValueError("Transaction dollar_amount must be strictly positive.")
        if self.action in {"BUY", "INCREASE"} and self.funding_source == "SELL_HOLDING":
            if not self.funding_ticker or self.funding_ticker.upper() == self.ticker.upper():
                raise ValueError("SELL_HOLDING funding requires a distinct funding_ticker.")


@dataclass
class CompanyFinancials:
    """Standardized 5-year audited SEC EDGAR 10-K historical metrics."""
    ticker: str
    cik: str
    entity_name: str
    accounting_standard: str
    latest_filing_form: str
    latest_filing_date: str
    latest_fiscal_year_end: str
    rows: List[Dict[str, Any]]
    source_tags: Dict[str, str]
    data_notes: List[str] = field(default_factory=list)


@dataclass
class ValuationResult:
    """Corporate valuation output with explicit DCF eligibility and refusal tracking."""
    ticker: str
    as_of_date: str
    dcf_supported: bool
    refusal_reason: Optional[str]
    market_price: Optional[float]
    fcff_base_per_share: Optional[float] = None
    fcff_bull_per_share: Optional[float] = None
    fcff_bear_per_share: Optional[float] = None
    fcfe_base_per_share: Optional[float] = None
    enterprise_value_m: Optional[float] = None
    equity_value_m: Optional[float] = None
    net_debt_m: Optional[float] = None
    shares_m: Optional[float] = None
    wacc: Optional[float] = None
    terminal_growth: Optional[float] = None
    balance_sheet_balanced: Optional[bool] = None
    max_bs_gap_m: Optional[float] = None
    dcf_upside_downside_pct: Optional[float] = None
    fcfe_upside_downside_pct: Optional[float] = None
    methodology_note: str = (
        "DCF valuation upside/downside is an intrinsic value gap vs. market price, "
        "NOT a 1-year expected annual return."
    )


@dataclass
class ScenarioDefinition:
    """Explicit corporate + macro scenario parameters."""
    scenario_id: str
    label: str
    target_ticker: Optional[str] = None
    gross_margin_override: Optional[float] = None
    revenue_growth_shift_pp: float = 0.0
    capex_multiplier: float = 1.0
    dgs10_shift_bps: float = 0.0
    equity_market_shock_pct: float = 0.0


@dataclass
class ScenarioBridgeResult:
    """
    Measurable corporate-to-portfolio transmission output.
    Separates valuation shock from expected annual return and probability of loss.
    """
    scenario_id: str
    as_of_date: str
    target_ticker: str
    corporate_base_dcf_vps: float
    corporate_shocked_dcf_vps: float
    corporate_repricing_pct: float
    stock_scenario_shock_pct: float
    fixed_income_duration_impact_pct: float
    portfolio_pre_value: float
    portfolio_post_value: float
    portfolio_dollar_impact: float
    portfolio_pct_impact: float
    is_probability_forecast: bool = False
    methodology_note: str = (
        "Scenario-based valuation repricing and duration stress impact; "
        "not a statistical return forecast or probability of loss."
    )


@dataclass
class AIDisclosureAssessment:
    """Schema-validated, evidence-checked qualitative AI analyst output."""
    ticker: str
    route: AIRoute
    model_id: str
    as_of_date: str
    overall_stance: Literal["ALIGNED", "CAUTION", "CONTRADICTION", "UNAVAILABLE"]
    risks: List[Dict[str, Any]] = field(default_factory=list)
    contradictions: List[Dict[str, Any]] = field(default_factory=list)
    human_review_flags: List[Dict[str, Any]] = field(default_factory=list)
    guard_passed: bool = False
    guard_errors: List[str] = field(default_factory=list)
    prompt_sha256: str = ""
