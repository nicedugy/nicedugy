from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

from .data_adapter import CSVMarketDataAdapter
from .market_analyst import MarketAnalystAgent
from .policy import AgentPolicy, get_policy, selection_v2_config_for_policy
from .portfolio_manager import PortfolioManagerAgent
from .research_debate import BearResearcherAgent, BullResearcherAgent
from .research_manager import ResearchManagerAgent
from .risk_agent import RiskAgent
from .risk_debate import AggressiveRiskDebator, ConservativeRiskDebator, NeutralRiskDebator, aggregate_risk_debate
from .screener import ScreenerAgent
from .technical_analyst import TechnicalAnalystAgent
from .trader import TraderAgent


@dataclass(frozen=True)
class BacktestRecord:
    market: str
    as_of: str
    exit_date: str
    stance: str
    regime: str
    total_position_pct: float
    cash_pct: float
    portfolio_return_pct: float
    benchmark_return_pct: float
    next_return_pct: float
    top_symbols: list[str]
    actions: dict[str, str]


@dataclass(frozen=True)
class BacktestResult:
    market: str
    start: str
    end: str
    periods: int
    trades: int
    total_return_pct: float
    benchmark_return_pct: float
    excess_return_pct: float
    avg_period_return_pct: float
    win_rate_pct: float
    max_drawdown_pct: float
    records: list[BacktestRecord]


class AgentBacktester:
    """Replay the deterministic local trading-agent pipeline on past as-of dates.

    The agents only receive rows with Date <= as_of. Returns are calculated after the
    decision date, from the as-of close to the next rebalance/exit close.
    """

    def __init__(
        self,
        project_root: str | Path,
        market: str = "KOSPI",
        top: int = 10,
        limit: int | None = 300,
        capital: float = 10_000_000,
        max_symbol_pct: float = 5.0,
        policy: str | AgentPolicy | None = None,
        cost_bps: float = 0.0,
        slippage_bps: float = 0.0,
    ):
        self.project_root = Path(project_root).resolve()
        self.market = market.upper()
        self.top = int(top)
        self.limit = limit
        self.capital = float(capital)
        self.max_symbol_pct = float(max_symbol_pct)
        self.policy = get_policy(policy)
        self.cost_bps = float(cost_bps)
        self.slippage_bps = float(slippage_bps)
        self.adapter = CSVMarketDataAdapter(self.project_root)
        self._screener = None

    def _make_screener(self):
        # Reused across cycles: SelectionV2Screener caches per-symbol feature frames.
        if self._screener is None:
            if getattr(self.policy, "selection_version", "v1") == "v2":
                from .selection_v2 import SelectionV2Screener

                self._screener = SelectionV2Screener(self.adapter, config=selection_v2_config_for_policy(self.policy))
            else:
                self._screener = ScreenerAgent(self.adapter)
        return self._screener

    def _available_dates(self, start: str, end: str) -> list[pd.Timestamp]:
        start_ts = pd.to_datetime(start)
        end_ts = pd.to_datetime(end)
        dates: set[pd.Timestamp] = set()
        for df in self.adapter.load_universe(self.market, limit=self.limit).values():
            if "Date" not in df:
                continue
            ds = df[(df["Date"] >= start_ts) & (df["Date"] <= end_ts)]["Date"]
            dates.update(pd.Timestamp(d).normalize() for d in ds)
        return sorted(dates)

    def _run_agent_cycle(self, as_of: str):
        market_agent = MarketAnalystAgent(self.adapter, regime_version=getattr(self.policy, "regime_version", "v1"))
        screener = self._make_screener()
        tech = TechnicalAnalystAgent(self.adapter)
        risk_agent = RiskAgent(self.policy)
        candidates = screener.screen(self.market, top_n=self.top, as_of=as_of, limit=self.limit)
        if not candidates:
            return None
        market_report = market_agent.analyze_market(self.market, as_of=as_of, limit=self.limit)
        analyses = [tech.analyze(c.market, c.symbol, as_of=as_of) for c in candidates]
        risks = [risk_agent.assess(c, a) for c, a in zip(candidates, analyses)]
        bull_view = BullResearcherAgent().analyze(market_report, candidates, analyses, risks)
        bear_view = BearResearcherAgent().analyze(market_report, candidates, analyses, risks)
        research_plan = ResearchManagerAgent(self.policy).create_plan(
            market_report, candidates, analyses, risks, top_n=self.top, bull_view=bull_view, bear_view=bear_view
        )
        proposals = TraderAgent(self.policy).create_proposals(research_plan)
        risk_views = [
            ConservativeRiskDebator(self.policy).evaluate(market_report, research_plan, proposals, candidates, analyses, risks),
            NeutralRiskDebator(self.policy).evaluate(market_report, research_plan, proposals, candidates, analyses, risks),
            AggressiveRiskDebator(self.policy).evaluate(market_report, research_plan, proposals, candidates, analyses, risks),
        ]
        risk_decision = aggregate_risk_debate(market_report, research_plan, proposals, risk_views, policy=self.policy)
        portfolio = PortfolioManagerAgent(max_symbol_pct=self.max_symbol_pct, market_caps=self.policy.market_caps).allocate(
            research_plan, proposals, capital=self.capital, risk_decision=risk_decision
        )
        return candidates, market_report, research_plan, proposals, portfolio

    def _close_on_or_before(self, symbol: str, date: str) -> float | None:
        try:
            df = self.adapter.load_symbol(self.market, symbol)
        except Exception:
            return None
        cutoff = pd.to_datetime(date)
        hist = df[df["Date"] <= cutoff]
        if hist.empty:
            return None
        return float(hist["Close"].iloc[-1])

    def _period_return(self, allocations, as_of: str, exit_date: str) -> tuple[float, int]:
        total = 0.0
        trades = 0
        for alloc in allocations:
            if alloc.position_pct <= 0:
                continue
            start_close = self._close_on_or_before(alloc.symbol, as_of)
            end_close = self._close_on_or_before(alloc.symbol, exit_date)
            if not start_close or not end_close or start_close <= 0:
                continue
            symbol_return = (end_close / start_close - 1.0) * 100.0
            round_trip_drag_pct = alloc.position_pct * ((self.cost_bps + self.slippage_bps) * 2.0) / 10000.0
            total += (alloc.position_pct / 100.0) * symbol_return - round_trip_drag_pct
            trades += 1
        return round(total, 4), trades

    def _benchmark_return(self, as_of: str, exit_date: str) -> float:
        returns: list[float] = []
        for symbol in self.adapter.symbols(self.market)[: self.limit or None]:
            start_close = self._close_on_or_before(symbol, as_of)
            end_close = self._close_on_or_before(symbol, exit_date)
            if start_close and end_close and start_close > 0:
                returns.append((end_close / start_close - 1.0) * 100.0)
        if not returns:
            return 0.0
        return round(sum(returns) / len(returns), 4)

    @staticmethod
    def _max_drawdown(equity_curve: list[float]) -> float:
        peak = equity_curve[0] if equity_curve else 1.0
        max_dd = 0.0
        for value in equity_curve:
            peak = max(peak, value)
            if peak > 0:
                max_dd = min(max_dd, value / peak - 1.0)
        return round(max_dd * 100.0, 4)

    def run(self, start: str, end: str, rebalance_days: int = 5) -> BacktestResult:
        dates = self._available_dates(start, end)
        if len(dates) < 2:
            raise RuntimeError(f"not enough trading dates for {self.market}: {start}~{end}")
        step = max(1, int(rebalance_days))
        anchors = dates[::step]
        if anchors[-1] != dates[-1]:
            anchors.append(dates[-1])

        records: list[BacktestRecord] = []
        trades = 0
        equity = 1.0
        benchmark_equity = 1.0
        equity_curve = [equity]

        for idx in range(len(anchors) - 1):
            as_of = anchors[idx].strftime("%Y-%m-%d")
            exit_date = anchors[idx + 1].strftime("%Y-%m-%d")
            cycle = self._run_agent_cycle(as_of)
            if cycle is None:
                continue
            candidates, market_report, research_plan, proposals, portfolio = cycle
            period_return, period_trades = self._period_return(portfolio.allocations, as_of, exit_date)
            benchmark_return = self._benchmark_return(as_of, exit_date)
            trades += period_trades
            equity *= 1.0 + period_return / 100.0
            benchmark_equity *= 1.0 + benchmark_return / 100.0
            equity_curve.append(equity)
            records.append(
                BacktestRecord(
                    market=self.market,
                    as_of=as_of,
                    exit_date=exit_date,
                    stance=research_plan.stance,
                    regime=market_report.regime,
                    total_position_pct=portfolio.total_position_pct,
                    cash_pct=portfolio.cash_pct,
                    portfolio_return_pct=period_return,
                    benchmark_return_pct=benchmark_return,
                    next_return_pct=period_return,
                    top_symbols=[c.symbol for c in candidates[: self.top]],
                    actions={p.symbol: p.action for p in proposals},
                )
            )

        if not records:
            raise RuntimeError(f"no replay records for {self.market}: {start}~{end}")
        wins = sum(1 for r in records if r.portfolio_return_pct > 0)
        total_return = (equity - 1.0) * 100.0
        benchmark_total = (benchmark_equity - 1.0) * 100.0
        avg_period = sum(r.portfolio_return_pct for r in records) / len(records)
        return BacktestResult(
            market=self.market,
            start=records[0].as_of,
            end=records[-1].exit_date,
            periods=len(records),
            trades=trades,
            total_return_pct=round(total_return, 4),
            benchmark_return_pct=round(benchmark_total, 4),
            excess_return_pct=round(total_return - benchmark_total, 4),
            avg_period_return_pct=round(avg_period, 4),
            win_rate_pct=round(wins / len(records) * 100.0, 4),
            max_drawdown_pct=self._max_drawdown(equity_curve),
            records=records,
        )

    @staticmethod
    def _atomic_write(path: Path, writer: Callable[[Path], None]) -> None:
        """Write via ``writer`` to a same-directory temp file, flush it to stable
        storage, then os.replace onto the final path only after the write fully
        succeeds. The final target is therefore never left partial: on any failure the
        temp file is removed and the previous target (if any) is untouched.

        The temp bytes are fsynced *before* the atomic rename so a crash right after the
        rename cannot expose a published file whose contents never reached disk — an
        atomic rename alone does not guarantee the data behind it is durable. On POSIX
        the containing directory is fsynced afterwards to make the rename itself durable;
        that step is skipped on Windows, where directory fds cannot be opened/fsynced.
        """
        tmp = path.with_name(path.name + ".tmp")
        try:
            writer(tmp)
            # Flush the freshly written temp bytes to disk before publishing. Reopen
            # O_RDWR (no truncation) so the fsync/FlushFileBuffers has write access on
            # Windows while leaving the serialized bytes untouched.
            fd = os.open(tmp, os.O_RDWR)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp, path)
            if os.name != "nt":
                dir_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise

    def write_outputs(self, result: BacktestResult, output_dir: str | Path) -> dict[str, Path]:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        stem = f"agent_backtest_{result.market.lower()}_{self.policy.name}_{result.start.replace('-', '')}_{result.end.replace('-', '')}"
        json_path = out / f"{stem}.json"
        csv_path = out / f"{stem}.csv"
        md_path = out / f"{stem}.md"

        self._atomic_write(
            json_path,
            lambda p: p.write_text(json.dumps(asdict(result), ensure_ascii=False, indent=2), encoding="utf-8"),
        )
        self._atomic_write(
            csv_path,
            lambda p: pd.DataFrame([asdict(r) for r in result.records]).to_csv(p, index=False, encoding="utf-8-sig"),
        )
        md = [
            f"# Agent Backtest — {result.market}",
            "",
            f"- 기간: {result.start} ~ {result.end}",
            f"- 리밸런싱 횟수: {result.periods}",
            f"- 거래 종목 수 합계: {result.trades}",
            f"- 전략 누적수익률: {result.total_return_pct:.2f}%",
            f"- 벤치마크 동일가중 수익률: {result.benchmark_return_pct:.2f}%",
            f"- 초과수익률: {result.excess_return_pct:.2f}%",
            f"- 평균 기간 수익률: {result.avg_period_return_pct:.2f}%",
            f"- 승률: {result.win_rate_pct:.2f}%",
            f"- 최대낙폭: {result.max_drawdown_pct:.2f}%",
            "",
            "## Period records",
            "",
            "| as_of | exit | stance | regime | position% | return% | benchmark% | top symbols |",
            "|---|---:|---|---|---:|---:|---:|---|",
        ]
        for r in result.records:
            md.append(
                f"| {r.as_of} | {r.exit_date} | {r.stance} | {r.regime} | "
                f"{r.total_position_pct:.2f} | {r.portfolio_return_pct:.2f} | {r.benchmark_return_pct:.2f} | "
                f"{', '.join(r.top_symbols[:5])} |"
            )
        self._atomic_write(md_path, lambda p: p.write_text("\n".join(md) + "\n", encoding="utf-8"))
        return {"json": json_path, "csv": csv_path, "markdown": md_path}
