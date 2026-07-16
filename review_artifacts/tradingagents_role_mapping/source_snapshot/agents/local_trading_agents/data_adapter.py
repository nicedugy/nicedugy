from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd


class CSVMarketDataAdapter:
    """Read canonical/derived Korean market CSVs for local trading agents."""

    MARKET_DIRS = {
        "KOSPI": "kospi",
        "KOSDAQ": "kosdaq",
        "ETF": "etf",
    }

    def __init__(self, project_root: str | Path, derived_version: str = "latest"):
        self.project_root = Path(project_root)
        self.derived_version = derived_version
        self.derived_root = self.project_root / "data" / "derived" / "daily_with_dugy" / derived_version

    def market_dir(self, market: str) -> Path:
        key = market.upper()
        if key not in self.MARKET_DIRS:
            raise ValueError(f"unsupported market: {market}")
        return self.derived_root / self.MARKET_DIRS[key]

    def symbols(self, market: str) -> list[str]:
        d = self.market_dir(market)
        return sorted(p.stem for p in d.glob("*.csv") if not p.name.startswith("._"))

    @lru_cache(maxsize=4096)
    def load_symbol(self, market: str, symbol: str) -> pd.DataFrame:
        p = self.market_dir(market) / f"{symbol}.csv"
        if not p.exists():
            raise FileNotFoundError(p)
        df = pd.read_csv(p, encoding="utf-8-sig")
        if "Date" not in df.columns:
            raise ValueError(f"missing Date column: {p}")
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)
        return df

    def load_universe(self, market: str, limit: int | None = None) -> dict[str, pd.DataFrame]:
        symbols = self.symbols(market)
        if limit is not None:
            symbols = symbols[:limit]
        out: dict[str, pd.DataFrame] = {}
        for symbol in symbols:
            try:
                out[symbol] = self.load_symbol(market.upper(), symbol)
            except Exception:
                continue
        return out
