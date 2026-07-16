from __future__ import annotations

import math

import pandas as pd

from .data_adapter import CSVMarketDataAdapter
from .schemas import MarketReport


class MarketAnalystAgent:
    """Analyze broad market regime from local derived CSV data."""

    def __init__(self, adapter: CSVMarketDataAdapter, min_rows: int = 80, regime_version: str = "v1"):
        self.adapter = adapter
        self.min_rows = min_rows
        self.regime_version = regime_version

    def analyze_market(self, market: str, as_of: str | None = None, limit: int | None = None) -> MarketReport:
        cutoff = pd.to_datetime(as_of) if as_of else None
        metrics = []
        for symbol, df in self.adapter.load_universe(market, limit=limit).items():
            if cutoff is not None:
                df = df[df["Date"] <= cutoff].copy()
                if df.empty or df["Date"].iloc[-1].normalize() != cutoff.normalize():
                    continue
            if len(df) < self.min_rows:
                continue
            close = df["Close"].astype(float)
            volume = df["Volume"].astype(float)
            ret5 = self._pct(close, 5)
            ret20 = self._pct(close, 20)
            ret60 = self._pct(close, 60) if len(close) > 60 else ret20
            drawdown20 = float((close.iloc[-1] / close.tail(20).max() - 1.0) * 100.0) if len(close) >= 20 and close.tail(20).max() else 0.0
            ma20 = close.tail(20).mean()
            ma60 = close.tail(60).mean() if len(close) >= 60 else ma20
            vol20 = volume.tail(20).mean()
            vol60 = volume.tail(60).mean() if len(volume) >= 60 else vol20
            daily = close.pct_change().dropna()
            vol = float(daily.tail(20).std() * math.sqrt(252) * 100) if len(daily) else 0.0
            fast_s = self._last_float(df, "fast_s") or 0.0
            slow_s = self._last_float(df, "slow_s") or 0.0
            metrics.append({
                "ret5": ret5,
                "ret20": ret20,
                "ret60": ret60,
                "drawdown20": drawdown20,
                "above20": close.iloc[-1] > ma20,
                "above60": close.iloc[-1] > ma60,
                "vol_ratio": float(vol20 / vol60) if vol60 else 1.0,
                "volatility": vol,
                "dugy": fast_s >= slow_s,
            })
        if not metrics:
            raise RuntimeError(f"no market coverage for {market} as_of={as_of}")
        n = len(metrics)
        breadth = sum(1 for m in metrics if m["ret5"] > 0) / n * 100
        trend = (
            sum(1 for m in metrics if m["ret20"] > 0) / n * 35
            + sum(1 for m in metrics if m["above20"]) / n * 35
            + sum(1 for m in metrics if m["above60"]) / n * 30
        )
        volume_score = max(0, min(100, (sum(min(m["vol_ratio"], 2.5) for m in metrics) / n - 0.5) / 2.0 * 100))
        avg_vol = sum(m["volatility"] for m in metrics) / n
        volatility_score = max(0, min(100, avg_vol / 120 * 100))
        dugy_ratio = sum(1 for m in metrics if m["dugy"]) / n * 100
        avg_ret5 = sum(m["ret5"] for m in metrics) / n
        avg_ret20 = sum(m["ret20"] for m in metrics) / n
        avg_ret60 = sum(m["ret60"] for m in metrics) / n
        avg_drawdown20 = sum(m["drawdown20"] for m in metrics) / n
        above20_ratio = sum(1 for m in metrics if m["above20"]) / n * 100
        above60_ratio = sum(1 for m in metrics if m["above60"]) / n * 100
        if self.regime_version == "v2":
            regime = self._classify_regime_v2(
                trend=trend,
                breadth=breadth,
                breadth20=sum(1 for m in metrics if m["ret20"] > 0) / n * 100,
                avg_ret5=avg_ret5,
                avg_ret20=avg_ret20,
                avg_ret60=avg_ret60,
                avg_vol=avg_vol,
                avg_drawdown20=avg_drawdown20,
                above20_ratio=above20_ratio,
                above60_ratio=above60_ratio,
            )
        elif volatility_score >= 75 and trend < 55:
            regime = "risk_off"
        elif volatility_score >= 75:
            regime = "volatile"
        elif trend >= 62 and breadth >= 55:
            regime = "bullish"
        elif trend <= 38 and breadth <= 45:
            regime = "bearish"
        else:
            regime = "neutral"
        as_of_final = as_of or "latest"
        summary = (
            f"{market.upper()} regime={regime}; version={self.regime_version}; coverage={n}, trend={trend:.1f}, "
            f"breadth5={breadth:.1f}, breadth20={sum(1 for m in metrics if m['ret20'] > 0) / n * 100:.1f}, "
            f"avg_ret20={avg_ret20:.2f}%, avg_dd20={avg_drawdown20:.2f}%, "
            f"volatility={volatility_score:.1f}, dugy_bullish={dugy_ratio:.1f}%."
        )
        return MarketReport(market.upper(), as_of_final, regime, round(trend, 2), round(breadth, 2), round(volume_score, 2), round(volatility_score, 2), round(dugy_ratio, 2), n, summary)

    @staticmethod
    def _classify_regime_v2(
        trend: float,
        breadth: float,
        breadth20: float,
        avg_ret5: float,
        avg_ret20: float,
        avg_ret60: float,
        avg_vol: float,
        avg_drawdown20: float,
        above20_ratio: float,
        above60_ratio: float,
    ) -> str:
        """Regime v2 exposure-timing filter from holdout/attribution evidence.

        KOSDAQ short-horizon tests showed recent strength/breadth can be
        mean-reverting rather than trend-following. v2 therefore avoids two
        problematic states and allows exposure mainly in neutral/rebound zones:
        (1) panic continuation risk (deep 20d loss with very poor 5d breadth),
        (2) overheated breadth/near-high state. Volatile pullbacks are not
        automatically risk-off because v2.1 selection often needs rebound
        opportunity, not momentum confirmation.
        """
        if avg_ret20 < -12.0 and breadth < 25.0:
            return "neutral"  # panic pullback behaved more like rebound watch than trend risk-off in v2.1 tests
        if breadth >= 75.0 or above20_ratio >= 75.0 or (avg_ret20 > 12.0 and breadth20 >= 65.0):
            return "bearish"  # overheat: bearish_stance keeps exposure at zero in KOSDAQ policies
        if avg_drawdown20 <= -8.0 or avg_vol >= 50.0:
            return "neutral"  # rebound/volatile opportunity -> selective when picks are eligible
        if 35.0 <= breadth <= 70.0 and avg_ret20 <= 10.0:
            return "neutral"
        if trend >= 62.0 and breadth >= 55.0 and avg_ret20 <= 8.0:
            return "bullish"
        if breadth <= 30.0 and avg_ret20 < -6.0:
            return "neutral"
        return "bearish"

    @staticmethod
    def _pct(s: pd.Series, periods: int) -> float:
        if len(s) <= periods or s.iloc[-periods - 1] == 0:
            return 0.0
        return float((s.iloc[-1] / s.iloc[-periods - 1] - 1) * 100)

    @staticmethod
    def _last_float(df: pd.DataFrame, col: str) -> float | None:
        if col not in df:
            return None
        v = df[col].iloc[-1]
        try:
            if pd.isna(v):
                return None
            return float(v)
        except Exception:
            return None
