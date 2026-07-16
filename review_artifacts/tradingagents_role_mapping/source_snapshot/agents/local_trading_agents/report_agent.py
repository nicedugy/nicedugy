from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pandas as pd

from .schemas import Candidate, ReportResult, RiskAssessment, TechnicalAnalysis


class ReportAgent:
    """Write Markdown and CSV reports for local trading agent runs."""

    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir)

    def write_report(
        self,
        market: str,
        as_of: str,
        candidates: list[Candidate],
        analyses: list[TechnicalAnalysis],
        risks: list[RiskAssessment],
    ) -> ReportResult:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        by_analysis = {a.symbol: a for a in analyses}
        by_risk = {r.symbol: r for r in risks}
        rows = []
        for c in candidates:
            a = by_analysis[c.symbol]
            r = by_risk[c.symbol]
            rows.append({
                "market": c.market,
                "symbol": c.symbol,
                "last_date": c.last_date,
                "close": c.close,
                "score": c.score,
                "return_5d": c.return_5d,
                "return_20d": c.return_20d,
                "volume_ratio": c.volume_ratio,
                "trend": a.trend,
                "signal": a.signal,
                "volatility_20d": a.volatility_20d,
                "rsi_short": a.rsi_short,
                "risk_score": r.risk_score,
                "position_size_pct": r.position_size_pct,
                "recommendation": r.recommendation,
                "risk_reasons": "; ".join(r.reasons),
            })
        csv_path = self.output_dir / f"local_trading_agents_{market.lower()}_{as_of.replace('-', '')}.csv"
        pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8-sig")
        md_path = self.output_dir / f"local_trading_agents_{market.lower()}_{as_of.replace('-', '')}.md"
        lines = [
            "# Local Trading Agents Report",
            "",
            f"- Market: `{market.upper()}`",
            f"- As of: `{as_of}`",
            f"- Candidates: `{len(candidates)}`",
            "",
            "## Top Candidates",
            "",
            "| Rank | Symbol | Score | Signal | Risk | Position % | 5D % | 20D % | Rationale |",
            "|---:|---|---:|---|---:|---:|---:|---:|---|",
        ]
        for idx, row in enumerate(rows, 1):
            rationale = by_analysis[row["symbol"]].rationale.replace("|", "/")
            lines.append(
                f"| {idx} | {row['symbol']} | {row['score']:.2f} | {row['signal']} | "
                f"{row['risk_score']:.1f} | {row['position_size_pct']:.1f} | "
                f"{row['return_5d']:.2f} | {row['return_20d']:.2f} | {rationale} |"
            )
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ReportResult(markdown_path=md_path, csv_path=csv_path)
