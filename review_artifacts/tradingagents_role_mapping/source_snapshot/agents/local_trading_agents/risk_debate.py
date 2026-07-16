from __future__ import annotations

from statistics import mean

from .policy import AgentPolicy, get_policy
from .schemas import (
    Candidate,
    MarketReport,
    ResearchPlan,
    RiskAssessment,
    RiskDebateView,
    RiskDecision,
    TechnicalAnalysis,
    TradeProposal,
)


class _BaseRiskDebator:
    role = "base"
    risk_bias = 0.0
    cap_multiplier = 1.0

    def __init__(self, policy: str | AgentPolicy | None = None):
        self.policy = get_policy(policy)

    def evaluate(
        self,
        market_report: MarketReport,
        plan: ResearchPlan,
        proposals: list[TradeProposal],
        candidates: list[Candidate],
        analyses: list[TechnicalAnalysis],
        risks: list[RiskAssessment],
    ) -> RiskDebateView:
        avg_risk = mean([r.risk_score for r in risks]) if risks else 50.0
        avg_vol = mean([a.volatility_20d for a in analyses]) if analyses else 50.0
        proposed_exposure = sum(max(0.0, p.suggested_position_pct) for p in proposals if p.action not in {"AVOID", "EXIT"})
        avoid_ratio = sum(1 for p in proposals if p.action in {"AVOID", "EXIT"}) / len(proposals) if proposals else 1.0
        risk = avg_risk * 0.55 + min(avg_vol, 160.0) * 0.25 + avoid_ratio * 20.0 + self.risk_bias
        if market_report.regime in {"bearish", "risk_off"}:
            risk += 12.0
        elif market_report.regime == "bullish":
            risk -= 7.0
        risk = round(max(0.0, min(100.0, risk)), 4)

        base_cap = max(0.0, proposed_exposure)
        if plan.stance == "risk_off":
            stance_cap = 0.0
        elif plan.stance == "defensive":
            stance_cap = min(base_cap, self.policy.risk_debate_defensive_cap)
        elif plan.stance == "selective":
            stance_cap = min(base_cap, self.policy.risk_debate_selective_cap)
        else:
            stance_cap = min(base_cap, self.policy.risk_debate_risk_on_cap)
        exposure_cap = round(max(0.0, stance_cap * self.cap_multiplier), 4)

        if risk >= 75 or exposure_cap == 0.0:
            verdict = "reject" if plan.stance == "risk_off" or risk >= 85 else "reduce"
        elif risk >= 55:
            verdict = "reduce"
        else:
            verdict = "approve"
        reasons = [
            f"avg_risk={avg_risk:.1f}",
            f"avg_volatility={avg_vol:.1f}",
            f"avoid_ratio={avoid_ratio:.2f}",
            f"stance={plan.stance}",
            f"regime={market_report.regime}",
        ]
        summary = f"{self.role} risk verdict={verdict}; risk={risk:.1f}; cap={exposure_cap:.2f}%; " + "; ".join(reasons)
        return RiskDebateView(self.role, market_report.market, market_report.as_of, verdict, risk, exposure_cap, reasons, summary)


class ConservativeRiskDebator(_BaseRiskDebator):
    role = "conservative"
    risk_bias = 4.0
    cap_multiplier = 1.0


class NeutralRiskDebator(_BaseRiskDebator):
    role = "neutral"
    risk_bias = -4.0
    cap_multiplier = 1.15


class AggressiveRiskDebator(_BaseRiskDebator):
    role = "aggressive"
    risk_bias = -16.0
    cap_multiplier = 1.30


def aggregate_risk_debate(
    market_report: MarketReport,
    plan: ResearchPlan,
    proposals: list[TradeProposal],
    views: list[RiskDebateView],
    policy: str | AgentPolicy | None = None,
) -> RiskDecision:
    if not views:
        return RiskDecision(market_report.market, market_report.as_of, "approve", 100.0, 0.0, ["no risk debate"], "risk_decision=approve; no risk debate")
    avg_risk = round(mean(v.risk_score for v in views), 4)
    min_cap = min(v.exposure_cap_pct for v in views)
    verdicts = [v.verdict for v in views]
    if "reject" in verdicts:
        final = "reject"
        cap = 0.0 if plan.stance == "risk_off" else min(min_cap, 5.0)
    elif verdicts.count("reduce") >= 2 or avg_risk >= 60:
        final = "reduce"
        cap = min(min_cap, sum(max(0.0, p.suggested_position_pct) for p in proposals) * 0.85)
    else:
        final = "approve"
        cap = min_cap
        # Scoped, research/backtester-only approve-cap passthrough (never touches
        # reduce/reject and never changes the verdict above). Baseline leaves this off, so
        # its behavior is bit-for-bit unchanged.
        pol = get_policy(policy) if policy is not None else None
        if pol is not None and getattr(pol, "risk_approve_cap_passthrough", False):
            proposal_supply = sum(
                max(0.0, p.suggested_position_pct)
                for p in proposals
                if p.action not in {"AVOID", "EXIT"}
            )
            if min_cap < proposal_supply:
                stance_bound = pol.market_caps.get(plan.stance, pol.market_caps["selective"])
                cap = min(proposal_supply, stance_bound)
    cap = round(max(0.0, min(100.0, cap)), 4)
    reasons = [f"{v.role}:{v.verdict}/risk={v.risk_score:.1f}/cap={v.exposure_cap_pct:.2f}" for v in views]
    summary = f"risk_decision={final}; avg_risk={avg_risk:.1f}; approved_cap={cap:.2f}%; " + "; ".join(reasons)
    return RiskDecision(market_report.market, market_report.as_of, final, cap, avg_risk, reasons, summary)
