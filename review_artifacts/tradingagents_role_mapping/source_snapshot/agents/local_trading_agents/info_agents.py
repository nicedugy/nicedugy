from __future__ import annotations

from pathlib import Path

from .fundamental_agent import FundamentalSnapshotAgent
from .schemas import FundamentalReport, InfoReport


class _NeutralStubAgent:
    agent_name = "stub"

    def analyze(self, symbols: list[str], as_of: str) -> InfoReport:
        return InfoReport(
            agent=self.agent_name,
            enabled=False,
            symbols=list(symbols),
            as_of=as_of,
            sentiment="neutral",
            score=50.0,
            summary=f"{self.agent_name} is disabled; neutral placeholder report for {len(symbols)} symbols.",
        )


class NewsAgent(_NeutralStubAgent):
    agent_name = "news"


class SocialAgent(_NeutralStubAgent):
    agent_name = "social"


class FundamentalAgent:
    """Facade over :class:`FundamentalSnapshotAgent`.

    Requires ``root`` and ``market`` so the deterministic as-of snapshot reader
    can locate ``data/fundamentals/dart_snapshots/{market}.csv``. Without a
    snapshot the report is neutral/disabled (no estimation). Signal is
    observational only and is not consumed by any trade decision.
    """

    agent_name = "fundamental"

    def __init__(self) -> None:
        self._impl = FundamentalSnapshotAgent()

    def analyze(
        self,
        symbols: list[str],
        as_of: str,
        root: str | Path | None = None,
        market: str | None = None,
        snapshot_batch_id: str | None = None,
    ) -> FundamentalReport:
        return self._impl.analyze(
            symbols, as_of, root=root, market=market, snapshot_batch_id=snapshot_batch_id
        )
