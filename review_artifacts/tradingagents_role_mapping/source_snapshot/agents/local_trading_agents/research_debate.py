from __future__ import annotations

from .schemas import Candidate, MarketReport, ResearcherView, RiskAssessment, TechnicalAnalysis


class BullResearcherAgent:
    """Deterministic bullish researcher: argues for upside using local indicators."""

    role = "bull"

    def analyze(
        self,
        market_report: MarketReport,
        candidates: list[Candidate],
        analyses: list[TechnicalAnalysis],
        risks: list[RiskAssessment],
    ) -> ResearcherView:
        by_analysis = {a.symbol: a for a in analyses}
        by_risk = {r.symbol: r for r in risks}
        scores: dict[str, float] = {}
        theses: list[str] = []
        for c in candidates:
            a = by_analysis[c.symbol]
            r = by_risk[c.symbol]
            score = 50.0
            score += max(min(a.return_20d, 40.0), -40.0) * 0.55
            score += max(min(a.return_5d, 20.0), -20.0) * 0.65
            score += 10.0 if a.signal == "buy_watch" else 0.0
            score += 6.0 if a.trend == "bullish" else -4.0 if a.trend == "bearish" else 0.0
            score += 5.0 if c.dugy_bullish else -3.0
            score += min(max(c.volume_ratio - 1.0, -1.0), 2.0) * 3.0
            score -= r.risk_score * 0.28
            scores[c.symbol] = round(max(0.0, min(100.0, score)), 4)
        leaders = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:3]
        if leaders:
            theses.append("upside leaders: " + ", ".join(f"{s}={v:.1f}" for s, v in leaders))
        if market_report.regime == "bullish":
            theses.append("market regime supports higher exposure")
        elif market_report.regime in {"bearish", "risk_off"}:
            theses.append("market regime limits upside despite candidate momentum")
        if market_report.breadth_score >= 55:
            theses.append(f"breadth supportive at {market_report.breadth_score:.1f}")
        conviction = round(sum(scores.values()) / len(scores), 4) if scores else 0.0
        summary = f"Bull view conviction={conviction:.1f}; " + "; ".join(theses[:3])
        return ResearcherView(self.role, market_report.market, market_report.as_of, conviction, theses or ["no bullish evidence"], scores, summary)


class BearResearcherAgent:
    """Deterministic bearish researcher: argues downside/risk using local indicators."""

    role = "bear"

    def analyze(
        self,
        market_report: MarketReport,
        candidates: list[Candidate],
        analyses: list[TechnicalAnalysis],
        risks: list[RiskAssessment],
    ) -> ResearcherView:
        by_analysis = {a.symbol: a for a in analyses}
        by_risk = {r.symbol: r for r in risks}
        scores: dict[str, float] = {}
        theses: list[str] = []
        for c in candidates:
            a = by_analysis[c.symbol]
            r = by_risk[c.symbol]
            score = 35.0
            score += r.risk_score * 0.55
            score += max(a.volatility_20d - 45.0, 0.0) * 0.25
            score += max(-a.return_5d, 0.0) * 1.0
            score += max(-a.return_20d, 0.0) * 0.5
            score += 12.0 if a.signal == "avoid" else 0.0
            score += 8.0 if a.rsi_short is not None and a.rsi_short > 75 else 0.0
            score += 5.0 if not c.dugy_bullish else 0.0
            scores[c.symbol] = round(max(0.0, min(100.0, score)), 4)
        leaders = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:3]
        if leaders:
            theses.append("risk leaders: " + ", ".join(f"{s}={v:.1f}" for s, v in leaders))
        if market_report.regime in {"bearish", "risk_off", "volatile"}:
            theses.append(f"market regime is {market_report.regime}")
        if market_report.volatility_score >= 55:
            theses.append(f"market volatility elevated at {market_report.volatility_score:.1f}")
        conviction = round(sum(scores.values()) / len(scores), 4) if scores else 0.0
        summary = f"Bear view conviction={conviction:.1f}; " + "; ".join(theses[:3])
        return ResearcherView(self.role, market_report.market, market_report.as_of, conviction, theses or ["no bearish evidence"], scores, summary)
