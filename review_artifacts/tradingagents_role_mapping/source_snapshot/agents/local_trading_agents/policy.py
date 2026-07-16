from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentPolicy:
    """Deterministic knobs for local trading-agent risk/exposure tuning."""

    name: str = "baseline"
    bearish_stance: str = "risk_off"
    volatile_stance: str = "defensive"
    risk_off_cap: float = 0.0
    defensive_cap: float = 15.0
    selective_cap: float = 30.0
    risk_on_cap: float = 50.0
    buy_small_pct: float = 3.0
    buy_normal_pct: float = 5.0
    hold_pct: float = 1.0
    trim_pct: float = 1.5
    defensive_hold_pct: float = 1.0
    risk_off_exit_only: bool = True
    risk_avoid_threshold: float = 80.0
    risk_trim_threshold: float = 55.0
    allow_buy_small_on_hold_signal: bool = False
    allow_buy_small_on_avoid_signal: bool = False
    buy_small_on_avoid_pct: float = 1.0
    max_volatility_20d: float | None = None
    max_return_20d: float | None = None
    min_return_5d: float | None = None
    max_rsi_short: float | None = None
    min_volume_ratio: float | None = None
    technical_avoid_forces_avoid: bool = True
    negative_20d_risk_penalty: float = 20.0
    dugy_not_bullish_risk_penalty: float = 10.0
    selection_version: str = "v1"
    selection_v2_config_preset: str = "default"
    regime_version: str = "v1"
    market_caps_override: dict[str, float] = field(default_factory=dict)
    risk_debate_defensive_cap: float = 10.0
    risk_debate_selective_cap: float = 20.0
    risk_debate_risk_on_cap: float = 35.0
    # Research/backtester-only scoped rule (no live integration): when the aggregated risk
    # verdict is exactly ``approve`` AND the baseline approved cap is strictly below the
    # pre-risk proposal supply, remove that additional approve-cap cut and let the effective
    # cap rise to min(proposal supply, stance/portfolio bound). Never affects reduce/reject.
    risk_approve_cap_passthrough: bool = False

    @property
    def market_caps(self) -> dict[str, float]:
        caps = {
            "risk_off": self.risk_off_cap,
            "defensive": self.defensive_cap,
            "selective": self.selective_cap,
            "risk_on": self.risk_on_cap,
        }
        caps.update(self.market_caps_override)
        return caps


def get_policy(name: str | AgentPolicy | None = None) -> AgentPolicy:
    if isinstance(name, AgentPolicy):
        return name
    key = (name or "baseline").lower()
    if key == "baseline":
        return AgentPolicy()
    if key == "baseline_regime_v2":
        # Pre-registered exposure-control candidate: bit-for-bit identical to the frozen
        # `baseline` policy EXCEPT the v2 regime classifier for exposure timing. All
        # baseline allocation/sizing/risk/debate/cap rules are inherited unchanged.
        return AgentPolicy(name="baseline_regime_v2", regime_version="v2")
    if key == "risk_approve_passthrough_v1":
        # Pre-registered risk-policy candidate: bit-for-bit identical to the frozen
        # `baseline` policy EXCEPT the scoped approve-cap passthrough flag. All screener,
        # selection, research, trader, stance, sizing, cap, cost, and risk-verdict rules
        # are inherited unchanged. Research/backtester policy only; no live integration.
        return AgentPolicy(name="risk_approve_passthrough_v1", risk_approve_cap_passthrough=True)
    if key in {"tuned", "tuned_v1", "growth"}:
        return AgentPolicy(
            name="tuned_v1",
            bearish_stance="defensive",
            volatile_stance="selective",
            risk_off_cap=8.0,
            defensive_cap=25.0,
            selective_cap=45.0,
            risk_on_cap=70.0,
            buy_small_pct=4.0,
            buy_normal_pct=6.0,
            hold_pct=2.0,
            trim_pct=2.0,
            defensive_hold_pct=1.5,
            risk_off_exit_only=False,
            risk_avoid_threshold=90.0,
            risk_trim_threshold=65.0,
            allow_buy_small_on_hold_signal=True,
        )
    if key in {"kosdaq", "kosdaq_conservative", "kosdaq_v1"}:
        return AgentPolicy(
            name="kosdaq_filter_v1",
            bearish_stance="risk_off",
            volatile_stance="defensive",
            risk_off_cap=0.0,
            defensive_cap=8.0,
            selective_cap=15.0,
            risk_on_cap=25.0,
            buy_small_pct=2.0,
            buy_normal_pct=2.0,
            hold_pct=0.0,
            trim_pct=1.0,
            defensive_hold_pct=0.0,
            risk_off_exit_only=True,
            risk_avoid_threshold=80.0,
            risk_trim_threshold=55.0,
            allow_buy_small_on_hold_signal=False,
            max_volatility_20d=85.0,
            max_return_20d=20.0,
            min_return_5d=-12.0,
            max_rsi_short=65.0,
            min_volume_ratio=0.8,
        )
    if key in {"selection_v2", "kosdaq_selection_v2", "selection_v21", "kosdaq_selection_v21", "selection_v21_regime_v2", "kosdaq_selection_v21_regime_v2", "regime_v2", "kosdaq_regime_v2", "selection_v21_regime_v2_entry_v1", "kosdaq_selection_v21_regime_v2_entry_v1", "selection_v21_regime_v2_entry_v2", "kosdaq_selection_v21_regime_v2_entry_v2"}:
        # kosdaq_filter_v1 risk profile, but candidates can come from Selection v2/v2.1
        # rank score instead of v1 momentum, and optionally use Regime v2 exposure timing.
        preset = "v21" if key in {"selection_v21", "kosdaq_selection_v21", "selection_v21_regime_v2", "kosdaq_selection_v21_regime_v2", "selection_v21_regime_v2_entry_v1", "kosdaq_selection_v21_regime_v2_entry_v1", "selection_v21_regime_v2_entry_v2", "kosdaq_selection_v21_regime_v2_entry_v2"} else "default"
        use_selection_v2 = key not in {"regime_v2", "kosdaq_regime_v2"}
        use_regime_v2 = key in {"selection_v21_regime_v2", "kosdaq_selection_v21_regime_v2", "regime_v2", "kosdaq_regime_v2", "selection_v21_regime_v2_entry_v1", "kosdaq_selection_v21_regime_v2_entry_v1", "selection_v21_regime_v2_entry_v2", "kosdaq_selection_v21_regime_v2_entry_v2"}
        use_entry_v1 = key in {"selection_v21_regime_v2_entry_v1", "kosdaq_selection_v21_regime_v2_entry_v1"}
        use_entry_v2 = key in {"selection_v21_regime_v2_entry_v2", "kosdaq_selection_v21_regime_v2_entry_v2"}
        return AgentPolicy(
            name=("kosdaq_selection_v21_regime_v2_entry_v2" if use_entry_v2 else "kosdaq_selection_v21_regime_v2_entry_v1" if use_entry_v1 else "kosdaq_selection_v21_regime_v2" if preset == "v21" and use_regime_v2 else "kosdaq_selection_v21" if preset == "v21" else "kosdaq_regime_v2" if use_regime_v2 else "kosdaq_selection_v2"),
            bearish_stance="risk_off" if use_entry_v2 else "defensive" if use_entry_v1 else "risk_off",
            volatile_stance="selective" if (use_entry_v1 or use_entry_v2) else "defensive",
            risk_off_cap=0.0,
            defensive_cap=6.0 if use_entry_v2 else 12.0 if use_entry_v1 else 8.0,
            selective_cap=40.0 if use_entry_v2 else 20.0 if use_entry_v1 else 15.0,
            risk_on_cap=30.0 if use_entry_v2 else 30.0 if use_entry_v1 else 25.0,
            buy_small_pct=2.0,
            buy_normal_pct=2.0,
            hold_pct=0.0 if use_entry_v2 else 1.0 if use_entry_v1 else 0.0,
            trim_pct=1.0,
            defensive_hold_pct=0.0 if use_entry_v2 else 1.0 if use_entry_v1 else 0.0,
            risk_off_exit_only=True,
            risk_avoid_threshold=88.0 if (use_entry_v1 or use_entry_v2) else 80.0,
            risk_trim_threshold=62.0 if (use_entry_v1 or use_entry_v2) else 55.0,
            allow_buy_small_on_hold_signal=use_entry_v1,
            allow_buy_small_on_avoid_signal=(use_entry_v1 or use_entry_v2),
            buy_small_on_avoid_pct=2.0 if use_entry_v2 else 1.0,
            max_volatility_20d=110.0 if (use_entry_v1 or use_entry_v2) else 85.0,
            max_return_20d=35.0 if (use_entry_v1 or use_entry_v2) else 20.0,
            min_return_5d=-18.0 if (use_entry_v1 or use_entry_v2) else -12.0,
            max_rsi_short=75.0 if (use_entry_v1 or use_entry_v2) else 65.0,
            min_volume_ratio=0.5 if (use_entry_v1 or use_entry_v2) else 0.8,
            technical_avoid_forces_avoid=not (use_entry_v1 or use_entry_v2),
            negative_20d_risk_penalty=10.0 if (use_entry_v1 or use_entry_v2) else 20.0,
            dugy_not_bullish_risk_penalty=4.0 if (use_entry_v1 or use_entry_v2) else 10.0,
            selection_version="v2" if use_selection_v2 else "v1",
            selection_v2_config_preset=preset,
            regime_version="v2" if use_regime_v2 else "v1",
            risk_debate_selective_cap=40.0 if use_entry_v2 else 20.0,
            risk_debate_risk_on_cap=30.0 if use_entry_v2 else 35.0,
        )
    raise ValueError(f"unknown agent policy: {name}")


def selection_v2_config_for_policy(policy: AgentPolicy):
    """Return the SelectionV2Config attached to an AgentPolicy."""
    from .selection_v2 import SelectionV2Config

    if getattr(policy, "selection_v2_config_preset", "default") == "v21":
        # Selection v2.1 sweep winner (KOSDAQ monthly-random, 2021-09-01~2026-07-08,
        # seeds 7/13/42, limit 300, cost 15bps + slippage 10bps). Keep this as a
        # named candidate until holdout/split-period validation says it should be canonical.
        return SelectionV2Config(
            weight_low_volatility=2.0,
            weight_low_rsi=3.0,
            weight_non_overheat=3.0,
            weight_drawdown_control=0.0,
            weight_dugy_phase=1.0,
            weight_low_dugy_amplitude=0.5,
            overheat_penalty=0.5,
        )
    return SelectionV2Config()
