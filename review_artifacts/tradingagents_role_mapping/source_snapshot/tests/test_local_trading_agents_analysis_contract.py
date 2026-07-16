"""Data-contract tests for the local analysis team (market/technical/screener).

Goal: freeze the deterministic, leak-free data contract of the analysis agents.
These tests DO NOT touch strategy scores/policy/live behavior. They only assert:

1. No look-ahead: rows dated after ``as_of`` must not change analysis output.
2. Stale symbols (no close exactly on ``as_of``) are dropped by market/screener.
3. Determinism: same snapshot + same ``as_of`` -> identical report and candidate
   order/scores across independent adapter instances.
4. Schema completeness + date bound: required dataclass fields are populated and
   no emitted date exceeds ``as_of``.

Everything is built under ``tmp_path``; no live CSVs, network, or credentials.
"""
from __future__ import annotations

import math
from dataclasses import fields
from pathlib import Path

import pandas as pd

from agents.local_trading_agents.data_adapter import CSVMarketDataAdapter
from agents.local_trading_agents.market_analyst import MarketAnalystAgent
from agents.local_trading_agents.screener import ScreenerAgent
from agents.local_trading_agents.technical_analyst import TechnicalAnalystAgent

AS_OF = "2026-06-30"  # a Tuesday business day
MARKET = "KOSPI"

# Healthy symbols with distinct drifts so ranking is well-separated & deterministic.
# (symbol, drift_per_bar, base_price, bullish_dugy)
_HEALTHY = [
    ("000101", 0.0060, 10000.0, True),
    ("000102", 0.0035, 12000.0, True),
    ("000103", 0.0010, 8000.0, False),
    ("000104", -0.0020, 15000.0, False),
    ("000105", 0.0045, 9000.0, True),
]
_STALE_SYMBOL = "000199"  # last close lands BEFORE as_of -> must be excluded


def _price_path(n: int, base: float, drift: float) -> list[float]:
    out = []
    for i in range(n):
        c = base * ((1.0 + drift) ** i) * (1.0 + 0.012 * math.sin(i / 5.0))
        out.append(round(c, 1))
    return out


def _build_symbol_df(dates: pd.DatetimeIndex, base: float, drift: float, bullish: bool) -> pd.DataFrame:
    n = len(dates)
    close = _price_path(n, base, drift)
    open_ = [round(close[i] * 0.995, 1) for i in range(n)]
    high = [round(max(open_[i], close[i]) * 1.01, 1) for i in range(n)]
    low = [round(min(open_[i], close[i]) * 0.99, 1) for i in range(n)]
    volume = [100000 + (i % 20) * 3000 + (2000 if bullish else 0) for i in range(n)]
    fast_s = [5.0 if bullish else -4.0 for _ in range(n)]
    slow_s = [3.0 for _ in range(n)]
    signal = ["약매수" if bullish else "약매도" for _ in range(n)]
    return pd.DataFrame({
        "Date": [d.strftime("%Y-%m-%d") for d in dates],
        "Open": open_, "High": high, "Low": low, "Close": close, "Volume": volume,
        "slow_s": slow_s, "fast_s": fast_s, "signal": signal,
        "rsi_short": [55.0 if bullish else 40.0 for _ in range(n)],
        "rsi_long": [52.0 for _ in range(n)],
        "bb_middle": [round(c, 1) for c in close],
        "bb_upper": [round(c * 1.05, 1) for c in close],
        "bb_lower": [round(c * 0.95, 1) for c in close],
    })


def _write_universe(root: Path, *, with_future: bool) -> Path:
    """Create the synthetic KOSPI universe. When ``with_future`` is set, append
    extreme rows dated after ``as_of`` to every healthy symbol."""
    kospi_dir = root / "data" / "derived" / "daily_with_dugy" / "latest" / "kospi"
    kospi_dir.mkdir(parents=True, exist_ok=True)

    hist = pd.bdate_range(end=AS_OF, periods=160)
    future = pd.bdate_range(start="2026-07-01", periods=6)

    for symbol, drift, base, bullish in _HEALTHY:
        df = _build_symbol_df(hist, base, drift, bullish)
        if with_future:
            # Intentionally extreme, leak-tempting rows AFTER as_of.
            fut = _build_symbol_df(future, base, drift, bullish)
            last_close = df["Close"].iloc[-1]
            fut["Close"] = round(last_close * 10.0, 1)
            fut["Open"] = round(last_close * 9.5, 1)
            fut["High"] = round(last_close * 11.0, 1)
            fut["Low"] = round(last_close * 9.0, 1)
            fut["Volume"] = int(df["Volume"].iloc[-1]) * 100
            fut["fast_s"] = 9999.0
            fut["slow_s"] = -9999.0
            fut["signal"] = "강매수"
            df = pd.concat([df, fut], ignore_index=True)
        df.to_csv(kospi_dir / f"{symbol}.csv", index=False, encoding="utf-8-sig")

    # Stale symbol: enough rows (> min_rows) but last close is BEFORE as_of.
    stale_dates = pd.bdate_range(end="2026-06-19", periods=160)
    stale_df = _build_symbol_df(stale_dates, 11000.0, 0.005, True)
    stale_df.to_csv(kospi_dir / f"{_STALE_SYMBOL}.csv", index=False, encoding="utf-8-sig")

    return root


def _run_agents(root: Path):
    """Independent adapter each call so lru_cache never masks a leak."""
    adapter = CSVMarketDataAdapter(root)
    report = MarketAnalystAgent(adapter).analyze_market(MARKET, as_of=AS_OF)
    candidates = ScreenerAgent(adapter).screen(MARKET, top_n=5, as_of=AS_OF)
    techs = [TechnicalAnalystAgent(adapter).analyze(MARKET, s, as_of=AS_OF) for s, *_ in _HEALTHY]
    return report, candidates, techs


# --------------------------------------------------------------------------- #
# Contract 2 (+1): future rows must not influence any analysis output.
# --------------------------------------------------------------------------- #
def test_future_rows_do_not_leak_into_analysis(tmp_path):
    base_root = _write_universe(tmp_path / "clean", with_future=False)
    leak_root = _write_universe(tmp_path / "leaky", with_future=True)

    report_a, cands_a, techs_a = _run_agents(base_root)
    report_b, cands_b, techs_b = _run_agents(leak_root)

    assert report_a == report_b, "market report changed after appending post-as_of rows"
    assert cands_a == cands_b, "screener candidates/scores changed after future rows"
    assert techs_a == techs_b, "technical analyses changed after future rows"


# --------------------------------------------------------------------------- #
# Contract 3: stale symbol excluded from market coverage and screener output.
# --------------------------------------------------------------------------- #
def test_stale_symbol_excluded_from_market_and_screener(tmp_path):
    root = _write_universe(tmp_path / "u", with_future=False)
    report, candidates, _ = _run_agents(root)

    assert report.coverage_count == len(_HEALTHY), "stale symbol leaked into market coverage"
    assert _STALE_SYMBOL not in {c.symbol for c in candidates}
    assert {c.symbol for c in candidates} == {s for s, *_ in _HEALTHY}


# --------------------------------------------------------------------------- #
# Contract 4: determinism across independent runs.
# --------------------------------------------------------------------------- #
def test_repeated_runs_are_identical(tmp_path):
    root = _write_universe(tmp_path / "u", with_future=False)
    report_1, cands_1, techs_1 = _run_agents(root)
    report_2, cands_2, techs_2 = _run_agents(root)

    assert report_1 == report_2
    assert [c.symbol for c in cands_1] == [c.symbol for c in cands_2]
    assert [c.score for c in cands_1] == [c.score for c in cands_2]
    assert techs_1 == techs_2


# --------------------------------------------------------------------------- #
# Contract 5: required schema fields populated; no emitted date exceeds as_of.
# --------------------------------------------------------------------------- #
def test_outputs_fill_required_schema_fields_within_as_of(tmp_path):
    root = _write_universe(tmp_path / "u", with_future=True)  # even with leak rows present
    report, candidates, techs = _run_agents(root)
    cutoff = pd.to_datetime(AS_OF)

    # MarketReport
    for f in fields(report):
        assert getattr(report, f.name) is not None, f"MarketReport.{f.name} is None"
    assert report.market == MARKET
    assert report.as_of == AS_OF
    assert report.regime in {"bullish", "bearish", "neutral", "volatile", "risk_off"}
    assert report.coverage_count == len(_HEALTHY)

    # Candidates: required (non-optional) fields + date bound.
    assert candidates, "screener returned no candidates"
    for c in candidates:
        for f in fields(c):
            assert getattr(c, f.name) is not None, f"Candidate.{f.name} is None"
        assert c.market == MARKET
        assert c.last_date == AS_OF
        assert pd.to_datetime(c.last_date) <= cutoff

    # TechnicalAnalysis: required (non-Optional) fields must be populated.
    required_tech = {
        "market", "symbol", "as_of", "trend", "signal", "close",
        "return_5d", "return_20d", "volatility_20d", "rationale",
    }
    for t in techs:
        for name in required_tech:
            assert getattr(t, name) is not None, f"TechnicalAnalysis.{name} is None"
        assert t.trend in {"bullish", "neutral", "bearish"}
        assert t.signal in {"buy_watch", "hold", "avoid"}
        assert t.as_of == AS_OF
        assert pd.to_datetime(t.as_of) <= cutoff
