from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Candidate:
    market: str
    symbol: str
    score: float
    last_date: str
    close: float
    return_5d: float
    return_20d: float
    volume_ratio: float
    dugy_bullish: bool


@dataclass(frozen=True)
class TechnicalAnalysis:
    market: str
    symbol: str
    as_of: str
    trend: str
    signal: str
    close: float
    return_5d: float
    return_20d: float
    volatility_20d: float
    rsi_short: float | None
    rsi_long: float | None
    fast_s: float | None
    slow_s: float | None
    bollinger_position: float | None
    rationale: str


@dataclass(frozen=True)
class RiskAssessment:
    market: str
    symbol: str
    risk_score: float
    position_size_pct: float
    recommendation: str
    reasons: list[str]


@dataclass(frozen=True)
class MarketReport:
    market: str
    as_of: str
    regime: str
    trend_score: float
    breadth_score: float
    volume_score: float
    volatility_score: float
    dugy_bullish_ratio: float
    coverage_count: int
    summary: str


@dataclass(frozen=True)
class ResearchPick:
    market: str
    symbol: str
    score: float
    signal: str
    risk_score: float
    recommendation: str
    thesis: str


@dataclass(frozen=True)
class ResearcherView:
    role: str
    market: str
    as_of: str
    conviction: float
    theses: list[str]
    symbol_scores: dict[str, float]
    summary: str


@dataclass(frozen=True)
class ResearchPlan:
    market: str
    as_of: str
    stance: str
    regime: str
    picks: list[ResearchPick]
    summary: str


@dataclass(frozen=True)
class TradeProposal:
    market: str
    symbol: str
    action: str
    confidence: float
    suggested_position_pct: float
    reason: str


@dataclass(frozen=True)
class RiskDebateView:
    role: str
    market: str
    as_of: str
    verdict: str
    risk_score: float
    exposure_cap_pct: float
    reasons: list[str]
    summary: str


@dataclass(frozen=True)
class RiskDecision:
    market: str
    as_of: str
    final_verdict: str
    approved_exposure_cap: float
    risk_score: float
    reasons: list[str]
    summary: str


@dataclass(frozen=True)
class Allocation:
    market: str
    symbol: str
    action: str
    position_pct: float
    capital_krw: float


@dataclass(frozen=True)
class PortfolioPlan:
    market: str
    capital: float
    cash_pct: float
    total_position_pct: float
    allocations: list[Allocation]
    summary: str


@dataclass(frozen=True)
class InfoReport:
    agent: str
    enabled: bool
    symbols: list[str]
    as_of: str
    sentiment: str
    score: float
    summary: str


@dataclass(frozen=True)
class FundamentalAssessment:
    """Per-symbol as-of fundamental assessment from a local DART snapshot.

    Every field mirrors an eligible snapshot record (published_at <= as_of)
    plus the deterministic derived ``score``/``signal``/``rationale``.
    Observational only; never feeds a trade decision.
    """

    symbol: str
    published_at: str
    source: str
    snapshot_id: str
    period_end: str
    pbr: float | None
    retained_earnings_to_market_cap: float | None
    cash_to_retained_earnings: float | None
    major_shareholder_pct: float | None
    legal_issue: bool
    score: float
    signal: str
    rationale: str


@dataclass(frozen=True)
class FundamentalReport:
    """Aggregate fundamental report.

    Keeps the ``InfoReport``-compatible surface (``agent``..``summary``) so the
    existing ``info_reports`` pipeline shape is unchanged, and adds observational
    detail (``coverage_count``, ``missing_symbols``, ``assessments``,
    ``snapshot_path``). Never wired into Research/Trader/Risk/Portfolio.
    """

    agent: str
    enabled: bool
    symbols: list[str]
    as_of: str
    sentiment: str
    score: float
    summary: str
    coverage_count: int
    missing_symbols: list[str]
    assessments: list[FundamentalAssessment]
    snapshot_path: str | None


@dataclass(frozen=True)
class OvernightDirectionSignal:
    """Observational opening-direction prior from overnight reference ETFs.

    Built ONLY from supplied point-in-time daily returns for EWY, FLKR and KORU
    (no download, no broker/API/network). EWY and FLKR form the primary
    consensus; KORU (3x leveraged) is a direction cross-check only and is never
    converted into a KOSPI return forecast. The emitted ``direction`` is a
    bounded, explainable label (``positive``/``negative``/``mixed``/``neutral``)
    that is deliberately NOT wired into portfolio/risk/trader/order paths.
    """

    as_of: str
    ewy_return: float | None
    flkr_return: float | None
    koru_return: float | None
    inputs: dict[str, float | None]
    flat_threshold: float
    primary_consensus: str
    koru_crosscheck: str
    direction: str
    rationale: str
    disclaimer: str


@dataclass(frozen=True)
class ReportResult:
    markdown_path: Path
    csv_path: Path
