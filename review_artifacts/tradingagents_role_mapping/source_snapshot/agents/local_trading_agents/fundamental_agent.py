"""
Fundamental Agent — deterministic, as-of, leak-free snapshot reader + scorer.

Contract (see ``data/fundamentals/dart_snapshots/README.md``):
  * The ONLY input is ``data/fundamentals/dart_snapshots/{market_lower}.csv``
    (project-root relative). No broker/API/network, no DART download, no
    credentials, and the legacy ``research/dart_screening/*.csv`` files (which
    lack ``published_at``) are NEVER accepted as input.
  * Required columns:
        symbol, published_at, source, snapshot_id, period_end, pbr,
        retained_earnings_to_market_cap, cash_to_retained_earnings,
        major_shareholder_pct, legal_issue
  * ``published_at`` must be an ISO date/datetime. For each symbol only the
    latest record with ``published_at <= as_of`` is used. Future rows, malformed
    dates, missing required columns and invalid/empty rows are dropped safely and
    the reason is recorded in the report summary.
  * No snapshot / no eligible record -> ``enabled=False``, neutral, ``score=50``,
    and NO estimation/backfill/current-web substitution.

The emitted fundamental signal is OBSERVATIONAL ONLY. It is deliberately not
consumed by Research/Trader/Risk/Portfolio in this stage — it exists for
monitoring, storage and future attribution.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

from .schemas import FundamentalAssessment, FundamentalReport

AGENT_NAME = "fundamental"

# A safe bare batch-id slug: starts alnum, then alnum/dot/underscore/hyphen; no
# path separators, no ".." traversal, and no other market's token (so a KOSPI
# batch can never point at a KOSDAQ lineage). Shared by the ingestor.
_BATCH_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_MARKET_TOKENS = ("kospi", "kosdaq")


def validate_batch_id(batch_id: str, market: str) -> str:
    """Return ``batch_id`` if it is a safe bare slug for ``market``; else raise.

    Rejects path separators/traversal (not matched by the slug pattern or the
    explicit ``..`` guard) and any cross-market token, so a batch id can never
    escape ``dart_snapshots/{market_lower}/`` nor reference another market.
    """
    if not isinstance(batch_id, str) or not _BATCH_ID_RE.match(batch_id):
        raise ValueError(f"unsafe batch_id {batch_id!r}")
    if ".." in batch_id:
        raise ValueError(f"batch_id must not contain '..': {batch_id!r}")
    low = batch_id.lower()
    for token in _MARKET_TOKENS:
        if token != market.lower() and token in low:
            raise ValueError(f"batch_id {batch_id!r} references another market token {token!r}")
    return batch_id

REQUIRED_COLUMNS: tuple[str, ...] = (
    "symbol",
    "published_at",
    "source",
    "snapshot_id",
    "period_end",
    "pbr",
    "retained_earnings_to_market_cap",
    "cash_to_retained_earnings",
    "major_shareholder_pct",
    "legal_issue",
)

_NUMERIC_FIELDS = (
    "pbr",
    "retained_earnings_to_market_cap",
    "cash_to_retained_earnings",
    "major_shareholder_pct",
)

# Annual-report inputs become stale before an unrestricted historical replay can
# silently treat multi-year-old fundamentals as current evidence.
MAX_PUBLISHED_AGE_DAYS = 400


# --------------------------------------------------------------------------- #
# Input location (the ONLY path this agent will ever read)
# --------------------------------------------------------------------------- #
def snapshot_path_for(root: str | Path, market: str, batch_id: str | None = None) -> Path:
    """Return the allowed snapshot path for ``market`` under ``root``.

    With ``batch_id=None`` this is the canonical
    ``data/fundamentals/dart_snapshots/{market_lower}.csv`` (unchanged). With a
    validated ``batch_id`` it is the immutable per-batch snapshot
    ``data/fundamentals/dart_snapshots/{market_lower}/{batch_id}.csv``; an unsafe
    batch id raises :class:`ValueError`.
    """
    base = Path(root) / "data" / "fundamentals" / "dart_snapshots"
    if batch_id is None:
        return base / f"{market.lower()}.csv"
    validate_batch_id(batch_id, market)
    return base / market.lower() / f"{batch_id}.csv"


# --------------------------------------------------------------------------- #
# Parsing helpers (never raise)
# --------------------------------------------------------------------------- #
def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_bool(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "t", "yes", "y", "있음"}


# --------------------------------------------------------------------------- #
# Deterministic, documented value/quality/risk scoring
# --------------------------------------------------------------------------- #
def _score_record(rec: dict) -> tuple[float, str, str]:
    """Return (score in [0,100], signal, rationale). Pure and deterministic.

    Rules (observational, NOT a trade recommendation):
      base 50
      value  — PBR<=0.5 +20 | PBR<=1.0 +10 | PBR>=3.0 -10
      quality— RE/MktCap>=1.0 +15 | >=0.5 +8 | <0 -8
               cash/RE>=1.0 +10 | >=0.5 +5
               major_shareholder_pct>=30 +5
      risk   — legal_issue True -25
    """
    score = 50.0
    parts: list[str] = []

    pbr = rec["pbr"]
    if pbr is not None:
        if pbr <= 0.5:
            score += 20
            parts.append(f"PBR {pbr:.2f} deep-value (+20)")
        elif pbr <= 1.0:
            score += 10
            parts.append(f"PBR {pbr:.2f} below book (+10)")
        elif pbr >= 3.0:
            score -= 10
            parts.append(f"PBR {pbr:.2f} rich (-10)")
        else:
            parts.append(f"PBR {pbr:.2f} neutral")

    re_mc = rec["retained_earnings_to_market_cap"]
    if re_mc is not None:
        if re_mc >= 1.0:
            score += 15
            parts.append(f"RE/MktCap {re_mc:.2f} strong (+15)")
        elif re_mc >= 0.5:
            score += 8
            parts.append(f"RE/MktCap {re_mc:.2f} solid (+8)")
        elif re_mc < 0:
            score -= 8
            parts.append(f"RE/MktCap {re_mc:.2f} deficit (-8)")

    cash_re = rec["cash_to_retained_earnings"]
    if cash_re is not None:
        if cash_re >= 1.0:
            score += 10
            parts.append(f"cash/RE {cash_re:.2f} high (+10)")
        elif cash_re >= 0.5:
            score += 5
            parts.append(f"cash/RE {cash_re:.2f} moderate (+5)")

    major = rec["major_shareholder_pct"]
    if major is not None and major >= 30:
        score += 5
        parts.append(f"major {major:.1f}% stable (+5)")

    if rec["legal_issue"]:
        score -= 25
        parts.append("legal issue flagged (-25)")

    score = max(0.0, min(100.0, round(score, 2)))
    if score >= 65:
        signal = "value"
    elif score <= 35:
        signal = "caution"
    else:
        signal = "neutral"
    rationale = "; ".join(parts) if parts else "insufficient fields for scoring"
    return score, signal, rationale


# --------------------------------------------------------------------------- #
# Report builders
# --------------------------------------------------------------------------- #
def _disabled_report(symbols: list[str], as_of: str, snapshot_path: str | None, reason: str) -> FundamentalReport:
    return FundamentalReport(
        agent=AGENT_NAME,
        enabled=False,
        symbols=list(symbols),
        as_of=as_of,
        sentiment="neutral",
        score=50.0,
        summary=f"fundamental disabled: {reason}. No estimation/backfill applied.",
        coverage_count=0,
        missing_symbols=list(symbols),
        assessments=[],
        snapshot_path=snapshot_path,
    )


# --------------------------------------------------------------------------- #
# Agent
# --------------------------------------------------------------------------- #
class FundamentalSnapshotAgent:
    agent_name = AGENT_NAME

    def analyze(
        self,
        symbols: list[str],
        as_of: str,
        root: str | Path | None = None,
        market: str | None = None,
        snapshot_batch_id: str | None = None,
    ) -> FundamentalReport:
        symbols = list(symbols)
        if root is None or market is None:
            # No snapshot source configured -> disabled/neutral (no estimation).
            return _disabled_report(symbols, as_of, None, "no snapshot source (root/market not provided)")
        try:
            path = snapshot_path_for(root, market, batch_id=snapshot_batch_id)
        except ValueError as exc:
            # An unsafe/cross-market batch id -> disabled/neutral (no estimation).
            return _disabled_report(symbols, as_of, None, f"invalid snapshot batch id: {exc}")
        path_str = str(path)

        as_of_date = _parse_date(as_of)
        if as_of_date is None:
            return _disabled_report(symbols, as_of, path_str, f"unparseable as_of '{as_of}'")

        if not path.is_file():
            return _disabled_report(symbols, as_of, path_str, f"snapshot not found at {path_str}")

        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                fieldnames = reader.fieldnames or []
                missing_cols = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
                if missing_cols:
                    return _disabled_report(
                        symbols,
                        as_of,
                        path_str,
                        "missing required columns: " + ", ".join(missing_cols),
                    )
                raw_rows = list(reader)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            return _disabled_report(symbols, as_of, path_str, f"snapshot unreadable ({exc.__class__.__name__})")

        # Validate + collect eligible records, tracking exclusion reasons.
        eligible: dict[str, dict] = {}
        skipped_future = 0
        skipped_stale = 0
        skipped_malformed = 0
        skipped_invalid = 0

        for idx, row in enumerate(raw_rows):
            symbol = (row.get("symbol") or "").strip()
            if not symbol:
                skipped_invalid += 1
                continue
            pub_raw = (row.get("published_at") or "").strip()
            pub_date = _parse_date(pub_raw)
            if pub_date is None:
                skipped_malformed += 1
                continue
            if pub_date > as_of_date:
                skipped_future += 1
                continue
            if (as_of_date - pub_date).days > MAX_PUBLISHED_AGE_DAYS:
                skipped_stale += 1
                continue

            rec = {
                "symbol": symbol,
                "published_at": pub_raw,
                "published_date": pub_date,
                "source": (row.get("source") or "").strip(),
                "snapshot_id": (row.get("snapshot_id") or "").strip(),
                "period_end": (row.get("period_end") or "").strip(),
                "legal_issue": _parse_bool(row.get("legal_issue")),
                "_index": idx,
            }
            for field in _NUMERIC_FIELDS:
                rec[field] = _parse_float(row.get(field))

            prev = eligible.get(symbol)
            # keep the latest published_at; deterministic tie-break by row order
            if prev is None or (rec["published_date"], rec["_index"]) > (
                prev["published_date"],
                prev["_index"],
            ):
                eligible[symbol] = rec

        # Build per-symbol assessments only for requested symbols with a record.
        assessments: list[FundamentalAssessment] = []
        covered: list[str] = []
        for symbol in symbols:
            rec = eligible.get(symbol)
            if rec is None:
                continue
            score, signal, rationale = _score_record(rec)
            assessments.append(
                FundamentalAssessment(
                    symbol=symbol,
                    published_at=rec["published_at"],
                    source=rec["source"],
                    snapshot_id=rec["snapshot_id"],
                    period_end=rec["period_end"],
                    pbr=rec["pbr"],
                    retained_earnings_to_market_cap=rec["retained_earnings_to_market_cap"],
                    cash_to_retained_earnings=rec["cash_to_retained_earnings"],
                    major_shareholder_pct=rec["major_shareholder_pct"],
                    legal_issue=rec["legal_issue"],
                    score=score,
                    signal=signal,
                    rationale=rationale,
                )
            )
            covered.append(symbol)

        missing = [s for s in symbols if s not in covered]
        exclusion_notes: list[str] = []
        if skipped_future:
            exclusion_notes.append(f"{skipped_future} future rows excluded (published_at>as_of)")
        if skipped_stale:
            exclusion_notes.append(
                f"{skipped_stale} stale rows excluded "
                f"(published_at older than {MAX_PUBLISHED_AGE_DAYS} days)"
            )
        if skipped_malformed:
            exclusion_notes.append(f"{skipped_malformed} malformed-date rows excluded")
        if skipped_invalid:
            exclusion_notes.append(f"{skipped_invalid} invalid rows excluded")
        notes = ("; " + "; ".join(exclusion_notes)) if exclusion_notes else ""

        if not assessments:
            reason = "no eligible record (published_at<=as_of) for requested symbols" + notes
            return _disabled_report(symbols, as_of, path_str, reason)

        agg_score = round(sum(a.score for a in assessments) / len(assessments), 2)
        if agg_score >= 60:
            sentiment = "positive"
        elif agg_score <= 40:
            sentiment = "negative"
        else:
            sentiment = "neutral"

        summary = (
            f"fundamental enabled: coverage {len(covered)}/{len(symbols)} from {path.name}; "
            f"as_of={as_of}; mean_score={agg_score}; sentiment={sentiment}"
            f"{notes}. Observational only — not used in trade decisions."
        )

        return FundamentalReport(
            agent=AGENT_NAME,
            enabled=True,
            symbols=list(symbols),
            as_of=as_of,
            sentiment=sentiment,
            score=agg_score,
            summary=summary,
            coverage_count=len(covered),
            missing_symbols=missing,
            assessments=assessments,
            snapshot_path=path_str,
        )
