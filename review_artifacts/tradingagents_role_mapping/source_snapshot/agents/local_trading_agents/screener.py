from __future__ import annotations

import math

import pandas as pd

from .data_adapter import CSVMarketDataAdapter
from .schemas import Candidate


def _safe_pct_change(series: pd.Series, periods: int) -> float:
    if len(series) <= periods:
        return 0.0
    old = float(series.iloc[-periods - 1])
    new = float(series.iloc[-1])
    if old == 0 or math.isnan(old) or math.isnan(new):
        return 0.0
    return (new / old - 1.0) * 100.0


class ScreenerAgent:
    """Rank symbols using deterministic momentum/volume/Dugy features."""

    def __init__(self, adapter: CSVMarketDataAdapter, min_rows: int = 120):
        self.adapter = adapter
        self.min_rows = min_rows

    def screen(self, market: str, top_n: int = 20, as_of: str | None = None, limit: int | None = None) -> list[Candidate]:
        rows: list[Candidate] = []
        cutoff = pd.to_datetime(as_of) if as_of else None
        for symbol, df in self.adapter.load_universe(market, limit=limit).items():
            if cutoff is not None:
                df = df[df["Date"] <= cutoff].copy()
                if df.empty or df["Date"].iloc[-1].normalize() != cutoff.normalize():
                    continue
            if len(df) < self.min_rows:
                continue
            close = df["Close"].astype(float)
            volume = df["Volume"].astype(float)
            ret5 = _safe_pct_change(close, 5)
            ret20 = _safe_pct_change(close, 20)
            vol20 = float(volume.tail(20).mean()) if len(volume) >= 20 else 0.0
            vol60 = float(volume.tail(60).mean()) if len(volume) >= 60 else vol20
            volume_ratio = vol20 / vol60 if vol60 > 0 else 1.0
            fast_s = float(df["fast_s"].iloc[-1]) if "fast_s" in df else 0.0
            slow_s = float(df["slow_s"].iloc[-1]) if "slow_s" in df else 0.0
            signal_text = str(df["signal"].iloc[-1]) if "signal" in df else ""
            bullish_words = ("매수", "buy", "bull", "상승")
            bearish_words = ("매도", "sell", "bear", "하락")
            signal_bullish = any(w in signal_text.lower() for w in bullish_words) and not any(w in signal_text.lower() for w in bearish_words)
            dugy_bullish = fast_s >= slow_s or signal_bullish
            # Momentum dominates; volume confirms; Dugy adds a small regime bonus.
            score = ret20 * 2.0 + ret5 * 1.5 + min(volume_ratio, 3.0) * 8.0 + (12.0 if dugy_bullish else -8.0)
            rows.append(Candidate(
                market=market.upper(),
                symbol=symbol,
                score=round(float(score), 4),
                last_date=df["Date"].iloc[-1].strftime("%Y-%m-%d"),
                close=float(close.iloc[-1]),
                return_5d=round(ret5, 4),
                return_20d=round(ret20, 4),
                volume_ratio=round(float(volume_ratio), 4),
                dugy_bullish=dugy_bullish,
            ))
        return sorted(rows, key=lambda c: c.score, reverse=True)[:top_n]
