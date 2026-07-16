from __future__ import annotations

from pathlib import Path

from agents.local_trading_agents.data_adapter import CSVMarketDataAdapter
from agents.local_trading_agents.market_analyst import MarketAnalystAgent
from agents.local_trading_agents.research_debate import BearResearcherAgent, BullResearcherAgent
from agents.local_trading_agents.research_manager import ResearchManagerAgent
from agents.local_trading_agents.risk_agent import RiskAgent
from agents.local_trading_agents.screener import ScreenerAgent
from agents.local_trading_agents.technical_analyst import TechnicalAnalystAgent


ROOT = Path(__file__).resolve().parents[1]


def _kosdaq_inputs(top_n=8):
    adapter = CSVMarketDataAdapter(ROOT)
    market_report = MarketAnalystAgent(adapter).analyze_market("KOSDAQ", as_of="2026-07-08", limit=180)
    candidates = ScreenerAgent(adapter).screen("KOSDAQ", top_n=top_n, as_of="2026-07-08", limit=180)
    analyses = [TechnicalAnalystAgent(adapter).analyze(c.market, c.symbol, as_of="2026-07-08") for c in candidates]
    risks = [RiskAgent().assess(c, a) for c, a in zip(candidates, analyses)]
    return market_report, candidates, analyses, risks


def test_bull_and_bear_researchers_produce_structured_views():
    market_report, candidates, analyses, risks = _kosdaq_inputs()

    bull = BullResearcherAgent().analyze(market_report, candidates, analyses, risks)
    bear = BearResearcherAgent().analyze(market_report, candidates, analyses, risks)

    assert bull.role == "bull"
    assert bear.role == "bear"
    assert bull.market == "KOSDAQ"
    assert bear.market == "KOSDAQ"
    assert 0 <= bull.conviction <= 100
    assert 0 <= bear.conviction <= 100
    assert bull.theses
    assert bear.theses
    assert bull.symbol_scores
    assert bear.symbol_scores


def test_research_manager_includes_debate_in_summary_and_pick_thesis():
    market_report, candidates, analyses, risks = _kosdaq_inputs()
    bull = BullResearcherAgent().analyze(market_report, candidates, analyses, risks)
    bear = BearResearcherAgent().analyze(market_report, candidates, analyses, risks)

    plan = ResearchManagerAgent().create_plan(
        market_report,
        candidates,
        analyses,
        risks,
        top_n=5,
        bull_view=bull,
        bear_view=bear,
    )

    assert plan.picks
    assert "bull=" in plan.summary
    assert "bear=" in plan.summary
    assert any("debate=" in pick.thesis for pick in plan.picks)
