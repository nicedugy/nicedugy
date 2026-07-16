from __future__ import annotations

from pathlib import Path

from agents.local_trading_agents.data_adapter import CSVMarketDataAdapter
from agents.local_trading_agents.market_analyst import MarketAnalystAgent
from agents.local_trading_agents.portfolio_manager import PortfolioManagerAgent
from agents.local_trading_agents.research_debate import BearResearcherAgent, BullResearcherAgent
from agents.local_trading_agents.research_manager import ResearchManagerAgent
from agents.local_trading_agents.risk_agent import RiskAgent
from agents.local_trading_agents.risk_debate import AggressiveRiskDebator, ConservativeRiskDebator, NeutralRiskDebator, aggregate_risk_debate
from agents.local_trading_agents.screener import ScreenerAgent
from agents.local_trading_agents.technical_analyst import TechnicalAnalystAgent
from agents.local_trading_agents.trader import TraderAgent


ROOT = Path(__file__).resolve().parents[1]


def _kosdaq_pipeline_inputs(top_n=8):
    adapter = CSVMarketDataAdapter(ROOT)
    market_report = MarketAnalystAgent(adapter).analyze_market("KOSDAQ", as_of="2026-07-08", limit=180)
    candidates = ScreenerAgent(adapter).screen("KOSDAQ", top_n=top_n, as_of="2026-07-08", limit=180)
    analyses = [TechnicalAnalystAgent(adapter).analyze(c.market, c.symbol, as_of="2026-07-08") for c in candidates]
    risks = [RiskAgent().assess(c, a) for c, a in zip(candidates, analyses)]
    bull = BullResearcherAgent().analyze(market_report, candidates, analyses, risks)
    bear = BearResearcherAgent().analyze(market_report, candidates, analyses, risks)
    plan = ResearchManagerAgent("kosdaq_conservative").create_plan(
        market_report, candidates, analyses, risks, top_n=top_n, bull_view=bull, bear_view=bear
    )
    proposals = TraderAgent("kosdaq_conservative").create_proposals(plan)
    return market_report, candidates, analyses, risks, plan, proposals


def test_three_risk_debators_produce_structured_views():
    market_report, candidates, analyses, risks, plan, proposals = _kosdaq_pipeline_inputs()

    views = [
        ConservativeRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
        NeutralRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
        AggressiveRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
    ]

    assert [v.role for v in views] == ["conservative", "neutral", "aggressive"]
    assert all(v.market == "KOSDAQ" for v in views)
    assert all(v.verdict in {"approve", "reduce", "reject"} for v in views)
    assert all(0 <= v.risk_score <= 100 for v in views)
    assert all(v.reasons for v in views)
    assert views[0].risk_score >= views[1].risk_score
    assert views[2].risk_score <= views[1].risk_score


def test_aggregate_risk_debate_and_portfolio_summary_records_approval_reason():
    market_report, candidates, analyses, risks, plan, proposals = _kosdaq_pipeline_inputs()
    views = [
        ConservativeRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
        NeutralRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
        AggressiveRiskDebator().evaluate(market_report, plan, proposals, candidates, analyses, risks),
    ]
    decision = aggregate_risk_debate(market_report, plan, proposals, views)
    portfolio = PortfolioManagerAgent(max_symbol_pct=2.0).allocate(plan, proposals, capital=5_000_000, risk_decision=decision)

    assert decision.final_verdict in {"approve", "reduce", "reject"}
    assert 0 <= decision.approved_exposure_cap <= 100
    assert decision.summary
    assert "risk_decision=" in portfolio.summary
    assert portfolio.total_position_pct <= decision.approved_exposure_cap
