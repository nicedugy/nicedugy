from __future__ import annotations

"""Selection v2: cross-sectional candidate scoring from validated IC evidence.

Evidence base (KOSDAQ 2021-09 ~ 2026-07, feature_ic_analyzer + dugy_segment_features):

- volatility_20d: strongest signal, low-is-good (mean IC -0.10 ~ -0.13).
- rsi_long / rsi_short: low-is-good (mean IC -0.05 ~ -0.07).
- bb_position / return_20d / return_5d: high values are NEGATIVE (overheat);
  low/non-overheated is good.
- drawdown_20d: nonlinear. Moderate drawdown has the best win rate; near-zero
  drawdown (at 20d highs) has the worst forward average; extreme drawdown is
  lottery-like (high mean, lowest win rate). Scored with buckets, not a rank.
- dugy_phase (zero-crossing segment phase): neg_early has positive excess,
  pos_peak/neg_peak negative. Used as a categorical bonus/penalty only.
- dugy_current_abs / dugy_peak_abs_so_far: low-is-good but overlaps with
  volatility, so only a mild weight.

DOMAIN RULE: the Dugy indicator mean-reverts to 0. Raw slow_s / fast_s /
dugy_gap values or their sign must NEVER be used as a directional linear
alpha here. Only segment-derived phase and amplitude features enter the score
(see FORBIDDEN_DIRECT_FEATURES).

All inputs are LIVE-safe: every feature at row t uses rows <= t only, so a
full-history frame sliced at as_of equals a frame computed on truncated data.
ANALYSIS_ONLY labels from dugy_segment_features are never copied.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data_adapter import CSVMarketDataAdapter
from .dugy_segment_features import build_segment_features
from .feature_ic_analyzer import compute_rsi
from .schemas import Candidate

# Raw dugy series that must never enter the score as a directional feature.
FORBIDDEN_DIRECT_FEATURES = ("slow_s", "fast_s", "dugy_gap", "dugy_segment_sign")

COMPONENT_COLUMNS = [
    "low_volatility_score",
    "low_rsi_score",
    "non_overheat_score",
    "drawdown_control_score",
    "dugy_phase_score",
    "low_dugy_amplitude_score",
    "penalty_score",
]

# dugy_phase excess-vs-universe evidence (10d): neg_early +0.38, neg_decay +0.22,
# pos_early +0.03, pos_decay -0.05, neg_peak -0.15, pos_peak -0.22.
DEFAULT_PHASE_SCORES = {
    "neg_early": 1.0,
    "neg_decay": 0.5,
    "pos_early": 0.0,
    "pos_decay": -0.2,
    "neg_peak": -0.5,
    "pos_peak": -1.0,
}


@dataclass(frozen=True)
class SelectionV2Config:
    """Weights and thresholds for the Selection v2 score (score = scale * sum)."""

    weight_low_volatility: float = 3.0
    weight_low_rsi: float = 2.0
    weight_non_overheat: float = 2.0
    weight_drawdown_control: float = 1.0
    weight_dugy_phase: float = 1.0
    weight_low_dugy_amplitude: float = 0.5
    # hard overheat penalties (each subtracts up to `overheat_penalty`)
    overheat_penalty: float = 1.0
    rsi_long_overheat: float = 70.0
    rsi_short_overheat: float = 75.0
    return_20d_overheat_pct: float = 30.0
    bb_position_overheat: float = 95.0
    extreme_volatility_rank: float = 0.9
    scale: float = 10.0
    phase_scores: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_PHASE_SCORES))


def compute_selection_v2_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Per-symbol LIVE-safe raw features for Selection v2 (and v1 replication).

    Row t only uses rows <= t (rolling/cumulative windows are backward-looking
    and dugy segments are assigned causally), so this can be computed once on
    full history and sliced at any as_of without lookahead.
    """
    close = pd.to_numeric(df["Close"], errors="coerce").reset_index(drop=True)
    if "Volume" in df.columns:
        volume = pd.to_numeric(df["Volume"], errors="coerce").reset_index(drop=True)
    else:
        volume = pd.Series(np.nan, index=range(len(df)))

    out = pd.DataFrame({"Date": pd.to_datetime(df["Date"]).reset_index(drop=True)})
    out["close"] = close
    out["return_5d"] = close.pct_change(5) * 100
    out["return_20d"] = close.pct_change(20) * 100
    out["volatility_20d"] = close.pct_change().rolling(20).std() * 100
    out["drawdown_20d"] = (close / close.rolling(20).max() - 1) * 100

    v20 = volume.rolling(20).mean()
    v60 = volume.rolling(60).mean()
    ratio = v20 / v60.replace(0, np.nan)
    out["volume_ratio_v1"] = ratio.fillna(1.0)

    for col in ("rsi_short", "rsi_long"):
        if col in df.columns:
            series = pd.to_numeric(df[col], errors="coerce").reset_index(drop=True)
            if series.notna().sum() >= 20:
                out[col] = series
    if "rsi_short" not in out.columns:
        out["rsi_short"] = compute_rsi(close, 14)

    if {"bb_upper", "bb_lower"} <= set(df.columns):
        upper = pd.to_numeric(df["bb_upper"], errors="coerce").reset_index(drop=True)
        lower = pd.to_numeric(df["bb_lower"], errors="coerce").reset_index(drop=True)
        width = (upper - lower).replace(0, np.nan)
        if width.notna().sum() >= 20:
            out["bb_position"] = (close - lower) / width * 100

    # v1 metadata (Candidate fields / v1 score replication) — NOT v2 score inputs.
    fast = pd.to_numeric(df["fast_s"], errors="coerce").reset_index(drop=True).fillna(0.0) if "fast_s" in df.columns else pd.Series(0.0, index=out.index)
    slow = pd.to_numeric(df["slow_s"], errors="coerce").reset_index(drop=True).fillna(0.0) if "slow_s" in df.columns else pd.Series(0.0, index=out.index)
    if "signal" in df.columns:
        text = df["signal"].astype(str).str.lower().reset_index(drop=True)
        bullish = text.str.contains("매수|buy|bull|상승", regex=True, na=False)
        bearish = text.str.contains("매도|sell|bear|하락", regex=True, na=False)
        signal_bullish = bullish & ~bearish
    else:
        signal_bullish = pd.Series(False, index=out.index)
    out["dugy_bullish"] = ((fast >= slow) | signal_bullish).astype(bool)

    seg = build_segment_features(df, source="auto")
    if seg is not None:
        seg_frame, _meta = seg
        # LIVE columns only — ANALYSIS_ONLY labels must never leak into scoring.
        out["dugy_phase"] = seg_frame["dugy_phase"]
        out["dugy_current_abs"] = seg_frame["dugy_current_abs"]
        out["dugy_peak_abs_so_far"] = seg_frame["dugy_peak_abs_so_far"]
    else:
        out["dugy_phase"] = None
        out["dugy_current_abs"] = np.nan
        out["dugy_peak_abs_so_far"] = np.nan
    return out


def _inverse_rank(cross: pd.DataFrame, columns: list[str]) -> pd.Series:
    """1 - mean cross-sectional pct-rank over available columns; 0.5 when unknown."""
    ranks = []
    for col in columns:
        if col not in cross.columns:
            continue
        series = pd.to_numeric(cross[col], errors="coerce")
        if series.notna().sum() >= 2:
            ranks.append(series.rank(pct=True, method="average"))
    if not ranks:
        return pd.Series(0.5, index=cross.index)
    mean_rank = pd.concat(ranks, axis=1).mean(axis=1)
    return (1.0 - mean_rank).fillna(0.5)


def _drawdown_control(dd: pd.Series) -> pd.Series:
    """Nonlinear drawdown buckets from the KOSDAQ quantile evidence.

    Near-zero drawdown = at 20d highs = worst forward average; moderate
    drawdown has the best win rate; extreme drawdown is lottery-like.
    """
    values = pd.to_numeric(dd, errors="coerce")
    score = np.select(
        [
            values.isna(),
            values > -1.5,   # at/near 20d high (overheat overlap)
            values > -4.0,   # mild pullback
            values > -12.0,  # controlled drawdown sweet spot
            values > -20.0,  # deep but survivable
            values > -30.0,  # severe
        ],
        [0.5, 0.0, 0.4, 1.0, 0.6, 0.3],
        default=0.1,         # crash: high lottery mean, lowest win rate
    )
    return pd.Series(score, index=dd.index)


def score_selection_v2(cross: pd.DataFrame, config: SelectionV2Config | None = None) -> pd.DataFrame:
    """Score one cross-section (one row per symbol, same as_of).

    Adds transparent component columns plus `selection_v2_score`. Never reads
    FORBIDDEN_DIRECT_FEATURES: raw dugy values/sign are not directional alpha.
    """
    cfg = config or SelectionV2Config()
    out = cross.copy()

    out["low_volatility_score"] = cfg.weight_low_volatility * _inverse_rank(out, ["volatility_20d"])
    out["low_rsi_score"] = cfg.weight_low_rsi * _inverse_rank(out, ["rsi_long", "rsi_short"])
    out["non_overheat_score"] = cfg.weight_non_overheat * _inverse_rank(out, ["bb_position", "return_20d"])
    dd_col = out["drawdown_20d"] if "drawdown_20d" in out.columns else pd.Series(np.nan, index=out.index)
    out["drawdown_control_score"] = cfg.weight_drawdown_control * _drawdown_control(dd_col)

    if "dugy_phase" in out.columns:
        phase = out["dugy_phase"].map(lambda p: cfg.phase_scores.get(p, 0.0) if isinstance(p, str) else 0.0)
    else:
        phase = pd.Series(0.0, index=out.index)
    out["dugy_phase_score"] = cfg.weight_dugy_phase * phase.astype(float)

    out["low_dugy_amplitude_score"] = cfg.weight_low_dugy_amplitude * _inverse_rank(
        out, ["dugy_current_abs", "dugy_peak_abs_so_far"]
    )

    penalty = pd.Series(0.0, index=out.index)
    rsi_long = pd.to_numeric(out["rsi_long"], errors="coerce") if "rsi_long" in out.columns else pd.Series(np.nan, index=out.index)
    rsi_short = pd.to_numeric(out["rsi_short"], errors="coerce") if "rsi_short" in out.columns else pd.Series(np.nan, index=out.index)
    rsi_hot = (rsi_long >= cfg.rsi_long_overheat) | (rsi_short >= cfg.rsi_short_overheat)
    penalty -= rsi_hot.fillna(False).astype(float) * cfg.overheat_penalty
    if "return_20d" in out.columns:
        r20 = pd.to_numeric(out["return_20d"], errors="coerce")
        penalty -= (r20 >= cfg.return_20d_overheat_pct).fillna(False).astype(float) * cfg.overheat_penalty
    if "bb_position" in out.columns:
        bb = pd.to_numeric(out["bb_position"], errors="coerce")
        penalty -= (bb >= cfg.bb_position_overheat).fillna(False).astype(float) * 0.5 * cfg.overheat_penalty
    if "volatility_20d" in out.columns:
        vol = pd.to_numeric(out["volatility_20d"], errors="coerce")
        if vol.notna().sum() >= 2:
            vol_rank = vol.rank(pct=True, method="average")
            penalty -= (vol_rank >= cfg.extreme_volatility_rank).fillna(False).astype(float) * 0.5 * cfg.overheat_penalty
    out["penalty_score"] = penalty

    total = sum(out[col] for col in COMPONENT_COLUMNS)
    out["selection_v2_score"] = (cfg.scale * total).round(4)
    for col in COMPONENT_COLUMNS:
        out[col] = out[col].astype(float).round(4)
    return out


class SelectionV2Screener:
    """Drop-in Candidate screener ranked by the Selection v2 score.

    Same contract as ScreenerAgent.screen(): only rows with Date <= as_of are
    used, symbols must trade exactly on as_of and have >= min_rows history.
    Per-symbol feature frames are cached (they are causal, see module doc).
    """

    def __init__(self, adapter: CSVMarketDataAdapter, min_rows: int = 120, config: SelectionV2Config | None = None):
        self.adapter = adapter
        self.min_rows = min_rows
        self.config = config or SelectionV2Config()
        self._frames: dict[tuple[str, str], pd.DataFrame] = {}

    def _symbol_frame(self, market: str, symbol: str, df: pd.DataFrame) -> pd.DataFrame:
        key = (market.upper(), symbol)
        frame = self._frames.get(key)
        if frame is None:
            frame = compute_selection_v2_frame(df)
            self._frames[key] = frame
        return frame

    def cross_section(self, market: str, as_of: str | None = None, limit: int | None = None) -> pd.DataFrame:
        cutoff = pd.to_datetime(as_of).normalize() if as_of else None
        rows = []
        for symbol, df in self.adapter.load_universe(market, limit=limit).items():
            frame = self._symbol_frame(market, symbol, df)
            if cutoff is not None:
                eligible = frame[frame["Date"] <= cutoff]
                if eligible.empty or eligible["Date"].iloc[-1].normalize() != cutoff:
                    continue
            else:
                eligible = frame
            if len(eligible) < self.min_rows:
                continue
            row = eligible.iloc[-1].to_dict()
            row["symbol"] = symbol
            rows.append(row)
        return pd.DataFrame(rows)

    def screen_detailed(self, market: str, top_n: int = 20, as_of: str | None = None, limit: int | None = None) -> pd.DataFrame:
        cross = self.cross_section(market, as_of=as_of, limit=limit)
        if cross.empty:
            return cross
        scored = score_selection_v2(cross, self.config)
        scored = scored.sort_values("selection_v2_score", ascending=False, kind="mergesort").reset_index(drop=True)
        return scored.head(top_n) if top_n else scored

    def screen(self, market: str, top_n: int = 20, as_of: str | None = None, limit: int | None = None) -> list[Candidate]:
        scored = self.screen_detailed(market, top_n=top_n, as_of=as_of, limit=limit)
        candidates: list[Candidate] = []
        for _, row in scored.iterrows():
            candidates.append(
                Candidate(
                    market=market.upper(),
                    symbol=str(row["symbol"]),
                    score=float(row["selection_v2_score"]),
                    last_date=pd.Timestamp(row["Date"]).strftime("%Y-%m-%d"),
                    close=float(row["close"]),
                    return_5d=round(float(row["return_5d"]) if pd.notna(row["return_5d"]) else 0.0, 4),
                    return_20d=round(float(row["return_20d"]) if pd.notna(row["return_20d"]) else 0.0, 4),
                    volume_ratio=round(float(row["volume_ratio_v1"]) if pd.notna(row["volume_ratio_v1"]) else 1.0, 4),
                    dugy_bullish=bool(row["dugy_bullish"]),
                )
            )
        return candidates
