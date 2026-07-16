from __future__ import annotations

from .policy import AgentPolicy, get_policy
from .schemas import Candidate, RiskAssessment, TechnicalAnalysis


class RiskAgent:
    """Convert technical context into risk score and conservative position sizing."""

    def __init__(self, policy: str | AgentPolicy | None = None):
        self.policy = get_policy(policy)

    def assess(self, candidate: Candidate, analysis: TechnicalAnalysis) -> RiskAssessment:
        reasons: list[str] = []
        risk = 35.0
        if analysis.volatility_20d > 80:
            risk += 25
            reasons.append("high volatility")
        elif analysis.volatility_20d < 35:
            risk -= 8
            reasons.append("contained volatility")
        if analysis.return_20d < -10:
            risk += self.policy.negative_20d_risk_penalty
            reasons.append("negative 20d momentum")
        elif analysis.return_20d > 10:
            risk -= 5
            reasons.append("positive 20d momentum")
        if analysis.rsi_short is not None and analysis.rsi_short > 80:
            risk += 12
            reasons.append("short RSI overbought")
        if not candidate.dugy_bullish:
            risk += self.policy.dugy_not_bullish_risk_penalty
            reasons.append("Dugy trend not bullish")
        risk = max(0.0, min(100.0, round(risk, 2)))
        if (self.policy.technical_avoid_forces_avoid and analysis.signal == "avoid") or risk >= self.policy.risk_avoid_threshold:
            recommendation = "avoid"
            position = 0.0
        elif risk >= self.policy.risk_trim_threshold:
            recommendation = "reduced"
            position = 2.5
        else:
            recommendation = "eligible"
            position = 5.0 if risk < 40 else 3.5
        if not reasons:
            reasons.append("balanced risk profile")
        return RiskAssessment(candidate.market, candidate.symbol, risk, position, recommendation, reasons)
