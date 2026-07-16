from __future__ import annotations

from .policy import AgentPolicy, get_policy
from .schemas import Candidate, MarketReport, ResearchPick, ResearchPlan, ResearcherView, RiskAssessment, TechnicalAnalysis


class ResearchManagerAgent:
    """Combine market regime, technical analysis, and risk into a ranked plan."""

    def __init__(self, policy: str | AgentPolicy | None = None):
        self.policy = get_policy(policy)

    def create_plan(
        self,
        market_report: MarketReport,
        candidates: list[Candidate],
        analyses: list[TechnicalAnalysis],
        risks: list[RiskAssessment],
        top_n: int = 10,
        bull_view: ResearcherView | None = None,
        bear_view: ResearcherView | None = None,
    ) -> ResearchPlan:
        by_analysis = {a.symbol: a for a in analyses}
        by_risk = {r.symbol: r for r in risks}
        picks: list[ResearchPick] = []
        for c in candidates:
            a = by_analysis[c.symbol]
            r = by_risk[c.symbol]
            filter_reasons = self._filter_reasons(c, a)
            if filter_reasons:
                adjusted = c.score - 200 - r.risk_score
                recommendation = "avoid"
                thesis = f"filtered: {', '.join(filter_reasons)}; {a.trend}/{a.signal}; risk={r.risk_score}; {a.rationale}"
                thesis = self._with_debate(c.symbol, thesis, bull_view, bear_view)
                picks.append(ResearchPick(c.market, c.symbol, round(adjusted, 4), a.signal, r.risk_score, recommendation, thesis))
                continue
            if r.recommendation == "avoid":
                adjusted = c.score - 80 - r.risk_score
            else:
                adjusted = c.score - r.risk_score + (20 if a.signal == "buy_watch" else 0)
            if bull_view and c.symbol in bull_view.symbol_scores:
                adjusted += (bull_view.symbol_scores[c.symbol] - 50.0) * 0.15
            if bear_view and c.symbol in bear_view.symbol_scores:
                adjusted -= max(0.0, bear_view.symbol_scores[c.symbol] - 50.0) * 0.20
            thesis = f"{a.trend}/{a.signal}; risk={r.risk_score}; {a.rationale}"
            thesis = self._with_debate(c.symbol, thesis, bull_view, bear_view)
            picks.append(ResearchPick(c.market, c.symbol, round(adjusted, 4), a.signal, r.risk_score, r.recommendation, thesis))
        picks = sorted(picks, key=lambda p: p.score, reverse=True)[:top_n]
        if market_report.regime == "risk_off":
            stance = "risk_off"
        elif market_report.regime == "bearish":
            stance = self.policy.bearish_stance
        elif market_report.regime == "volatile":
            stance = self.policy.volatile_stance
        elif any(p.recommendation == "eligible" for p in picks):
            stance = "risk_on" if market_report.regime == "bullish" else "selective"
        else:
            stance = "defensive"
        debate_summary = ""
        if bull_view and bear_view:
            debate_summary = f" bull={bull_view.conviction:.1f}; bear={bear_view.conviction:.1f};"
            if bear_view.conviction - bull_view.conviction >= 15 and stance == "risk_on":
                stance = "selective"
        summary = f"Research stance={stance};{debate_summary} market {market_report.summary}; picks={len(picks)}."
        return ResearchPlan(market_report.market, market_report.as_of, stance, market_report.regime, picks, summary)

    @staticmethod
    def _with_debate(symbol: str, thesis: str, bull_view: ResearcherView | None, bear_view: ResearcherView | None) -> str:
        if not bull_view or not bear_view:
            return thesis
        bull = bull_view.symbol_scores.get(symbol, 0.0)
        bear = bear_view.symbol_scores.get(symbol, 0.0)
        return f"{thesis}; debate=bull:{bull:.1f}/bear:{bear:.1f}"

    def _filter_reasons(self, candidate: Candidate, analysis: TechnicalAnalysis) -> list[str]:
        reasons: list[str] = []
        if self.policy.max_volatility_20d is not None and analysis.volatility_20d > self.policy.max_volatility_20d:
            reasons.append(f"volatility_20d>{self.policy.max_volatility_20d:g}")
        if self.policy.max_return_20d is not None and analysis.return_20d > self.policy.max_return_20d:
            reasons.append(f"return_20d>{self.policy.max_return_20d:g}")
        if self.policy.min_return_5d is not None and analysis.return_5d < self.policy.min_return_5d:
            reasons.append(f"return_5d<{self.policy.min_return_5d:g}")
        if self.policy.max_rsi_short is not None and analysis.rsi_short is not None and analysis.rsi_short > self.policy.max_rsi_short:
            reasons.append(f"rsi_short>{self.policy.max_rsi_short:g}")
        if self.policy.min_volume_ratio is not None and candidate.volume_ratio < self.policy.min_volume_ratio:
            reasons.append(f"volume_ratio<{self.policy.min_volume_ratio:g}")
        return reasons
