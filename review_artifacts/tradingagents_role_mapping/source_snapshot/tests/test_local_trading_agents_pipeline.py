from __future__ import annotations

from pathlib import Path

from agents.local_trading_agents.data_adapter import CSVMarketDataAdapter
from agents.local_trading_agents.market_analyst import MarketAnalystAgent
from agents.local_trading_agents.portfolio_manager import PortfolioManagerAgent
from agents.local_trading_agents.research_manager import ResearchManagerAgent
from agents.local_trading_agents.risk_agent import RiskAgent
from agents.local_trading_agents.screener import ScreenerAgent
from agents.local_trading_agents.technical_analyst import TechnicalAnalystAgent
from agents.local_trading_agents.trader import TraderAgent


ROOT = Path(__file__).resolve().parents[1]


def _sample_inputs(top_n=8):
    adapter = CSVMarketDataAdapter(ROOT)
    market_report = MarketAnalystAgent(adapter).analyze_market("KOSPI", as_of="2026-07-08", limit=200)
    candidates = ScreenerAgent(adapter).screen("KOSPI", top_n=top_n, as_of="2026-07-08", limit=200)
    analyses = [TechnicalAnalystAgent(adapter).analyze(c.market, c.symbol, as_of="2026-07-08") for c in candidates]
    risks = [RiskAgent().assess(c, a) for c, a in zip(candidates, analyses)]
    return market_report, candidates, analyses, risks


def test_market_analyst_reports_regime_and_scores():
    adapter = CSVMarketDataAdapter(ROOT)
    report = MarketAnalystAgent(adapter).analyze_market("KOSPI", as_of="2026-07-08", limit=200)

    assert report.market == "KOSPI"
    assert report.as_of == "2026-07-08"
    assert report.regime in {"bullish", "neutral", "bearish", "volatile", "risk_off"}
    assert 0 <= report.trend_score <= 100
    assert 0 <= report.breadth_score <= 100
    assert 0 <= report.volatility_score <= 100
    assert report.coverage_count > 50
    assert report.summary


def test_research_manager_creates_ranked_plan():
    market_report, candidates, analyses, risks = _sample_inputs()
    plan = ResearchManagerAgent().create_plan(market_report, candidates, analyses, risks, top_n=5)

    assert plan.market == "KOSPI"
    assert plan.stance in {"risk_on", "selective", "defensive", "risk_off"}
    assert len(plan.picks) <= 5
    assert all(p.symbol for p in plan.picks)
    assert plan.summary


def test_trader_and_portfolio_manager_create_orders_and_allocation():
    market_report, candidates, analyses, risks = _sample_inputs()
    plan = ResearchManagerAgent().create_plan(market_report, candidates, analyses, risks, top_n=5)
    proposals = TraderAgent().create_proposals(plan)
    portfolio = PortfolioManagerAgent().allocate(plan, proposals, capital=10_000_000)

    assert len(proposals) == len(plan.picks)
    assert all(p.action in {"BUY_SMALL", "BUY_NORMAL", "HOLD", "TRIM", "EXIT", "AVOID"} for p in proposals)
    assert portfolio.market == "KOSPI"
    assert 0 <= portfolio.cash_pct <= 100
    assert portfolio.total_position_pct <= 100
    assert all(a.symbol and a.capital_krw >= 0 for a in portfolio.allocations)
