from __future__ import annotations

import math

import pandas as pd

from .data_adapter import CSVMarketDataAdapter
from .screener import _safe_pct_change
from .schemas import TechnicalAnalysis


class TechnicalAnalystAgent:
    """Produce a compact technical view for one symbol."""

    def __init__(self, adapter: CSVMarketDataAdapter):
        self.adapter = adapter

    def analyze(self, market: str, symbol: str, as_of: str | None = None) -> TechnicalAnalysis:
        df = self.adapter.load_symbol(market, symbol)
        if as_of:
            df = df[df["Date"] <= pd.to_datetime(as_of)].copy()
        if len(df) < 30:
            raise ValueError(f"not enough rows for analysis: {market} {symbol}")
        close = df["Close"].astype(float)
        ret5 = _safe_pct_change(close, 5)
        ret20 = _safe_pct_change(close, 20)
        daily_ret = close.pct_change().dropna()
        volatility = float(daily_ret.tail(20).std() * math.sqrt(252) * 100.0) if len(daily_ret) else 0.0
        fast_s = self._last_float(df, "fast_s")
        slow_s = self._last_float(df, "slow_s")
        rsi_short = self._last_float(df, "rsi_short")
        rsi_long = self._last_float(df, "rsi_long")
        bb_upper = self._last_float(df, "bb_upper")
        bb_lower = self._last_float(df, "bb_lower")
        last_close = float(close.iloc[-1])
        bb_pos = None
        if bb_upper is not None and bb_lower is not None and bb_upper != bb_lower:
            bb_pos = (last_close - bb_lower) / (bb_upper - bb_lower)
        bullish_points = 0
        bullish_points += 1 if ret20 > 0 else 0
        bullish_points += 1 if ret5 > 0 else 0
        bullish_points += 1 if fast_s is not None and slow_s is not None and fast_s >= slow_s else 0
        bullish_points += 1 if rsi_short is not None and 45 <= rsi_short <= 75 else 0
        trend = "bullish" if bullish_points >= 3 else "bearish" if bullish_points <= 1 else "neutral"
        signal = "buy_watch" if trend == "bullish" and volatility < 80 else "avoid" if trend == "bearish" or volatility > 120 else "hold"
        rationale = (
            f"20d return={ret20:.2f}%, 5d return={ret5:.2f}%, "
            f"volatility={volatility:.2f}%, fast_s={fast_s}, slow_s={slow_s}, rsi_short={rsi_short}."
        )
        return TechnicalAnalysis(
            market=market.upper(), symbol=symbol, as_of=df["Date"].iloc[-1].strftime("%Y-%m-%d"),
            trend=trend, signal=signal, close=last_close,
            return_5d=round(ret5, 4), return_20d=round(ret20, 4), volatility_20d=round(volatility, 4),
            rsi_short=rsi_short, rsi_long=rsi_long, fast_s=fast_s, slow_s=slow_s,
            bollinger_position=round(bb_pos, 4) if bb_pos is not None else None,
            rationale=rationale,
        )

    @staticmethod
    def _last_float(df: pd.DataFrame, col: str) -> float | None:
        if col not in df.columns:
            return None
        val = df[col].iloc[-1]
        try:
            if pd.isna(val):
                return None
            return round(float(val), 4)
        except Exception:
            return None
