from __future__ import annotations

from .schemas import Allocation, PortfolioPlan, ResearchPlan, RiskDecision, TradeProposal


DEFAULT_MARKET_CAPS = {
    "risk_off": 0.0,
    "defensive": 15.0,
    "selective": 30.0,
    "risk_on": 50.0,
}


class PortfolioManagerAgent:
    """Create a capped allocation plan from trader proposals."""

    def __init__(self, max_symbol_pct: float = 5.0, market_caps: dict[str, float] | None = None):
        self.max_symbol_pct = float(max_symbol_pct)
        self.market_caps = dict(DEFAULT_MARKET_CAPS)
        if market_caps:
            self.market_caps.update({k: float(v) for k, v in market_caps.items()})

    def allocate(
        self,
        plan: ResearchPlan,
        proposals: list[TradeProposal],
        capital: float = 10_000_000,
        risk_decision: RiskDecision | None = None,
    ) -> PortfolioPlan:
        market_cap = self.market_caps.get(plan.stance, self.market_caps["selective"])
        if risk_decision is not None:
            market_cap = min(market_cap, risk_decision.approved_exposure_cap)
        eligible = [p for p in proposals if p.action not in {"AVOID", "EXIT"}]
        capped = [(p, min(max(p.suggested_position_pct, 0.0), self.max_symbol_pct)) for p in eligible]
        raw_total = sum(pct for _, pct in capped)
        scale = min(1.0, market_cap / raw_total) if raw_total > 0 else 0.0
        pct_by_symbol = {p.symbol: round(pct * scale, 4) for p, pct in capped}
        allocations: list[Allocation] = []
        total = 0.0
        for p in proposals:
            pct = pct_by_symbol.get(p.symbol, 0.0)
            total += pct
            allocations.append(Allocation(p.market, p.symbol, p.action, pct, round(capital * pct / 100.0, 2)))
        total = round(total, 4)
        cash = round(max(0.0, 100.0 - total), 4)
        risk_summary = f" risk_decision={risk_decision.final_verdict};" if risk_decision is not None else ""
        summary = (
            f"Portfolio stance={plan.stance}; allocated={total:.2f}%, cash={cash:.2f}%, "
            f"market_cap={market_cap:.2f}%, max_symbol={self.max_symbol_pct:.2f}%, capital={capital:,.0f}.{risk_summary}"
        )
        return PortfolioPlan(plan.market, float(capital), cash, total, allocations, summary)
