from __future__ import annotations

from .policy import AgentPolicy, get_policy
from .schemas import ResearchPlan, TradeProposal


class TraderAgent:
    """Translate research picks into conservative trade proposals."""

    ACTIONS = {"BUY_SMALL", "BUY_NORMAL", "HOLD", "TRIM", "EXIT", "AVOID"}

    def __init__(self, policy: str | AgentPolicy | None = None):
        self.policy = get_policy(policy)

    def create_proposals(self, plan: ResearchPlan) -> list[TradeProposal]:
        proposals: list[TradeProposal] = []
        for pick in plan.picks:
            action: str
            pos: float
            confidence: float
            if plan.stance == "risk_off" and self.policy.risk_off_exit_only:
                action = "EXIT" if pick.recommendation != "avoid" and pick.risk_score < self.policy.risk_trim_threshold else "AVOID"
                pos = 0.0
                confidence = max(5.0, 45.0 - pick.risk_score / 2)
            elif pick.recommendation == "avoid" or pick.risk_score >= self.policy.risk_avoid_threshold:
                action = "AVOID"
                pos = 0.0
                confidence = max(5.0, 42.0 - pick.risk_score / 2)
            elif plan.stance == "defensive":
                if pick.signal == "buy_watch" and pick.recommendation == "eligible" and pick.risk_score < self.policy.risk_trim_threshold:
                    action = "BUY_SMALL"
                    pos = min(self.policy.buy_small_pct, 3.0)
                    confidence = 58.0
                elif pick.recommendation == "reduced":
                    action = "TRIM"
                    pos = self.policy.defensive_hold_pct
                    confidence = 55.0
                else:
                    action = "HOLD"
                    pos = self.policy.defensive_hold_pct
                    confidence = 50.0
            elif pick.signal == "buy_watch" and pick.recommendation == "eligible":
                if plan.stance == "risk_on" and pick.risk_score < 40 and pick.score > 0:
                    action = "BUY_NORMAL"
                    pos = self.policy.buy_normal_pct
                    confidence = min(95.0, 62.0 + max(pick.score, 0) / 12)
                else:
                    action = "BUY_SMALL"
                    pos = self.policy.buy_small_pct
                    confidence = min(85.0, 55.0 + max(pick.score, 0) / 15)
            elif self.policy.allow_buy_small_on_hold_signal and pick.signal == "hold" and pick.risk_score < self.policy.risk_trim_threshold:
                action = "BUY_SMALL"
                pos = self.policy.buy_small_pct
                confidence = 53.0
            elif self.policy.allow_buy_small_on_avoid_signal and pick.signal == "avoid" and pick.recommendation == "eligible" and pick.risk_score < self.policy.risk_trim_threshold:
                action = "BUY_SMALL"
                pos = min(self.policy.buy_small_pct, self.policy.buy_small_on_avoid_pct)
                confidence = 49.0
            elif pick.recommendation == "reduced" or pick.risk_score >= self.policy.risk_trim_threshold:
                action = "TRIM"
                pos = self.policy.trim_pct
                confidence = 52.0
            else:
                action = "HOLD"
                pos = self.policy.hold_pct
                confidence = 50.0
            proposals.append(TradeProposal(pick.market, pick.symbol, action, round(confidence, 2), pos, pick.thesis))
        return proposals
