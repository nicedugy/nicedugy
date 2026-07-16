from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .data_adapter import CSVMarketDataAdapter
from .info_agents import FundamentalAgent, NewsAgent, SocialAgent
from .market_analyst import MarketAnalystAgent
from .policy import get_policy, selection_v2_config_for_policy
from .portfolio_manager import PortfolioManagerAgent
from .report_agent import ReportAgent
from .research_debate import BearResearcherAgent, BullResearcherAgent
from .research_manager import ResearchManagerAgent
from .risk_agent import RiskAgent
from .risk_debate import AggressiveRiskDebator, ConservativeRiskDebator, NeutralRiskDebator, aggregate_risk_debate
from .screener import ScreenerAgent
from .technical_analyst import TechnicalAnalystAgent
from .trader import TraderAgent


def parse_args():
    p = argparse.ArgumentParser(description="Run local CSV-backed trading agents")
    p.add_argument("--market", default="KOSPI", choices=["KOSPI", "KOSDAQ", "ETF"])
    p.add_argument("--as-of", default=None)
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--limit", type=int, default=None, help="Optional universe limit for fast smoke tests")
    p.add_argument("--capital", type=float, default=10_000_000)
    p.add_argument("--max-symbol-pct", type=float, default=5.0)
    p.add_argument("--policy", default="baseline", choices=["baseline", "tuned", "tuned_v1", "growth", "kosdaq", "kosdaq_conservative", "kosdaq_v1", "selection_v2", "kosdaq_selection_v2", "selection_v21", "kosdaq_selection_v21", "regime_v2", "kosdaq_regime_v2", "selection_v21_regime_v2", "kosdaq_selection_v21_regime_v2", "selection_v21_regime_v2_entry_v1", "kosdaq_selection_v21_regime_v2_entry_v1", "selection_v21_regime_v2_entry_v2", "kosdaq_selection_v21_regime_v2_entry_v2"])
    p.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    p.add_argument("--output-dir", default=None)
    return p.parse_args()


def run(
    market: str,
    as_of: str | None,
    top: int,
    root: str | Path,
    output_dir: str | Path | None = None,
    limit: int | None = None,
    capital: float = 10_000_000,
    max_symbol_pct: float = 5.0,
    policy: str = "baseline",
):
    root = Path(root).resolve()
    agent_policy = get_policy(policy)
    adapter = CSVMarketDataAdapter(root)
    market_agent = MarketAnalystAgent(adapter, regime_version=getattr(agent_policy, "regime_version", "v1"))
    if getattr(agent_policy, "selection_version", "v1") == "v2":
        from .selection_v2 import SelectionV2Screener

        screener = SelectionV2Screener(adapter, config=selection_v2_config_for_policy(agent_policy))
    else:
        screener = ScreenerAgent(adapter)
    tech = TechnicalAnalystAgent(adapter)
    risk_agent = RiskAgent(agent_policy)

    candidates = screener.screen(market, top_n=top, as_of=as_of, limit=limit)
    if not candidates:
        raise RuntimeError(f"no candidates for {market}")
    as_of_final = as_of or candidates[0].last_date
    market_report = market_agent.analyze_market(market, as_of=as_of_final, limit=limit)
    analyses = [tech.analyze(c.market, c.symbol, as_of=as_of_final) for c in candidates]
    risks = [risk_agent.assess(c, a) for c, a in zip(candidates, analyses)]
    bull_view = BullResearcherAgent().analyze(market_report, candidates, analyses, risks)
    bear_view = BearResearcherAgent().analyze(market_report, candidates, analyses, risks)
    symbols = [c.symbol for c in candidates]
    info_reports = [
        NewsAgent().analyze(symbols, as_of_final),
        SocialAgent().analyze(symbols, as_of_final),
        FundamentalAgent().analyze(symbols, as_of_final, root=root, market=market),
    ]
    research_plan = ResearchManagerAgent(agent_policy).create_plan(
        market_report, candidates, analyses, risks, top_n=top, bull_view=bull_view, bear_view=bear_view
    )
    trade_proposals = TraderAgent(agent_policy).create_proposals(research_plan)
    risk_views = [
        ConservativeRiskDebator().evaluate(market_report, research_plan, trade_proposals, candidates, analyses, risks),
        NeutralRiskDebator().evaluate(market_report, research_plan, trade_proposals, candidates, analyses, risks),
        AggressiveRiskDebator().evaluate(market_report, research_plan, trade_proposals, candidates, analyses, risks),
    ]
    risk_decision = aggregate_risk_debate(market_report, research_plan, trade_proposals, risk_views)
    portfolio_plan = PortfolioManagerAgent(max_symbol_pct=max_symbol_pct, market_caps=agent_policy.market_caps).allocate(
        research_plan, trade_proposals, capital=capital, risk_decision=risk_decision
    )

    out_dir = Path(output_dir) if output_dir else root / "reports" / "local_trading_agents"
    result = ReportAgent(out_dir).write_report(market, as_of_final, candidates, analyses, risks)
    json_path = out_dir / f"local_trading_agents_{market.lower()}_{as_of_final.replace('-', '')}_pipeline.json"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    pipeline = {
        "framework_reference": {
            "name": "TradingAgents-inspired local deterministic pipeline",
            "source": "https://github.com/TauricResearch/TradingAgents",
            "policy": agent_policy.name,
            "note": "Role decomposition mirrors TradingAgents, but execution uses local CSV indicators and deterministic rules instead of live LLM debate/external data.",
        },
        "market_report": asdict(market_report),
        "research_plan": asdict(research_plan),
        "research_debate": {
            "bull": asdict(bull_view),
            "bear": asdict(bear_view),
        },
        "risk_debate": {
            "views": [asdict(v) for v in risk_views],
            "decision": asdict(risk_decision),
        },
        "info_reports": [asdict(r) for r in info_reports],
        "trade_proposals": [asdict(p) for p in trade_proposals],
        "portfolio_plan": asdict(portfolio_plan),
    }
    json_path.write_text(json.dumps(pipeline, ensure_ascii=False, indent=2), encoding="utf-8")
    payload = {
        "market": market,
        "as_of": as_of_final,
        "policy": agent_policy.name,
        "candidate_count": len(candidates),
        "regime": market_report.regime,
        "research_stance": research_plan.stance,
        "portfolio_total_position_pct": portfolio_plan.total_position_pct,
        "portfolio_cash_pct": portfolio_plan.cash_pct,
        "risk_decision": asdict(risk_decision),
        "info_reports": [asdict(r) for r in info_reports],
        "markdown_path": str(result.markdown_path),
        "csv_path": str(result.csv_path),
        "pipeline_json_path": str(json_path),
        "top_candidates": [asdict(c) for c in candidates[:5]],
        "trade_proposals": [asdict(p) for p in trade_proposals[:5]],
    }
    return payload


def main() -> int:
    args = parse_args()
    payload = run(args.market, args.as_of, args.top, args.root, args.output_dir, args.limit, args.capital, args.max_symbol_pct, args.policy)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
