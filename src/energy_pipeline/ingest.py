"""Load days into the raw layer: backfill, daily load, and search for corrected days."""

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import duckdb

from energy_pipeline import warehouse
from energy_pipeline.calendar import days_between, group_days, split_range
from energy_pipeline.config import Config
from energy_pipeline.schema import SchemaError, validate
from energy_pipeline.source import Source

log = logging.getLogger(__name__)


class MissingDaysError(RuntimeError):
    """The source has nothing for some of the requested days."""


@dataclass
class LoadResult:
    """What a load did."""

    received: int = 0  # days sent by the source
    stored: int = 0  # days that were new or changed


def _load(
    con: duckdb.DuckDBPyConnection, source: Source, dataset: str, start: date, end: date
) -> LoadResult:
    """Load one dataset over one range. Everything is stored, or nothing."""
    rows = source.fetch(dataset, start, end)
    validate(rows)
    by_day: dict[date, list[dict]] = defaultdict(list)
    for row in rows:
        by_day[date.fromisoformat(row["date"])].append(row)
    if outside := [day for day in by_day if not start <= day <= end]:
        raise SchemaError(f"{dataset}: days outside the request: {sorted(outside)[:5]}")

    con.begin()
    try:
        stored = sum(warehouse.store_day(con, dataset, day, by_day[day]) for day in sorted(by_day))
        con.commit()
    except Exception:
        con.rollback()
        raise
    return LoadResult(len(by_day), stored)


def load_range(
    con: duckdb.DuckDBPyConnection, source: Source, config: Config, start: date, end: date
) -> LoadResult:
    """Load every day from start to end. Running it twice changes nothing."""
    if start > end:
        raise ValueError(f"start {start} is after end {end}")
    if start < config.source.first_day:
        raise ValueError(f"nothing is published before {config.source.first_day}")
    result = LoadResult()
    for first, last in split_range(start, end, config.chunk_days):
        for dataset in (config.source.consolidated, config.source.realtime):
            loaded = _load(con, source, dataset, first, last)
            log.info(
                "%s %s to %s: %d days received, %d new or changed",
                *(dataset, first, last, loaded.received, loaded.stored),
            )
            result.received += loaded.received
            result.stored += loaded.stored
    missing = sorted(set(days_between(start, end)) - warehouse.stored_days(con))
    if missing:
        shown = ", ".join(map(str, missing[:5]))
        raise MissingDaysError(f"no data at the source for {len(missing)} day(s): {shown}")
    return result


def load_day(
    con: duckdb.DuckDBPyConnection, source: Source, config: Config, day: date
) -> LoadResult:
    """Load one day, and reload the few days before it because real-time data is still revised."""
    start = max(day - timedelta(days=config.lookback_days), config.source.first_day)
    return load_range(con, source, config, start, day)


def refresh_corrections(
    con: duckdb.DuckDBPyConnection, source: Source, config: Config
) -> LoadResult:
    """Reload the days whose consolidated version differs from the one we hold.

    One request gives the daily totals of the whole stored period. Only the days whose totals
    changed, or that are consolidated for the first time, are downloaded again.
    """
    days = warehouse.stored_days(con)
    if not days:
        return LoadResult()
    dataset = config.source.consolidated
    published = source.daily_totals(dataset, min(days), max(days))
    stored = warehouse.stored_totals(con, dataset)
    changed = [day for day, totals in published.items() if stored.get(day) != totals]
    log.info("%d of the %d consolidated days are new or corrected", len(changed), len(published))

    result = LoadResult()
    for start, end in group_days(changed):
        for first, last in split_range(start, end, config.chunk_days):
            loaded = _load(con, source, dataset, first, last)
            result.received += loaded.received
            result.stored += loaded.stored
    return result


def load_reference(con: duckdb.DuckDBPyConnection, source: Source, config: Config) -> None:
    """Load the totals published by RTE, used to check our own totals."""
    for table, dataset in (
        ("rte_monthly_balance", config.source.monthly_balance),
        ("rte_yearly_peak", config.source.yearly_peak),
    ):
        rows = source.fetch_table(dataset)
        warehouse.replace_table(con, table, rows)
        log.info("%s: %d rows", dataset, len(rows))
