from dataclasses import replace
from datetime import date, timedelta

import pytest
from conftest import CONSOLIDATED, DEFINITIVE, REALTIME, make_day

from energy_pipeline.ingest import MissingDaysError, load_day, load_range, refresh_corrections
from energy_pipeline.schema import SchemaError

D1, D2, D3 = date(2025, 1, 14), date(2025, 1, 15), date(2025, 1, 16)


def count(con, table: str) -> int:
    return con.execute(f"select count(*) from raw.{table}").fetchone()[0]


def test_loading_twice_changes_nothing(con, source, config):
    for day in (D1, D2):
        source.publish(make_day(day))
    first = load_range(con, source, config, D1, D2)
    second = load_range(con, source, config, D1, D2)
    assert (first.stored, second.received, second.stored) == (2, 2, 0)
    assert (count(con, "batches"), count(con, "eco2mix")) == (2, 192)


def test_the_order_of_the_rows_does_not_matter(con, source, config):
    source.publish(make_day(D1))
    load_range(con, source, config, D1, D1)
    source.publish(make_day(D1)[::-1])
    assert load_range(con, source, config, D1, D1).stored == 0


def test_the_daily_load_also_picks_up_a_revision_of_the_day_before(con, source, config):
    for day in (D1, D2):
        source.publish(make_day(day, REALTIME))
    config = replace(config, lookback_days=1)
    load_range(con, source, config, D1, D2)
    source.publish(make_day(D2, REALTIME, consommation=50100))
    source.publish(make_day(D3, REALTIME))
    assert load_day(con, source, config, D3).stored == 2
    assert count(con, "batches") == 4  # both versions of D2 are kept


def test_refresh_downloads_only_the_days_that_changed(con, source, config):
    days = [D1 + timedelta(days=n) for n in range(10)]
    for day in days:
        source.publish(make_day(day, REALTIME if day == days[-1] else CONSOLIDATED))
    load_range(con, source, config, days[0], days[-1])
    source.sent.clear()
    assert refresh_corrections(con, source, config).received == 0

    source.publish(make_day(days[2], CONSOLIDATED, nucleaire=39900))  # corrected value
    source.publish(make_day(days[5], DEFINITIVE))  # same values, now definitive
    source.publish(make_day(days[-1], CONSOLIDATED))  # real-time replaced by consolidated
    assert refresh_corrections(con, source, config).stored == 3
    assert [day for _, day in source.sent] == [days[2], days[5], days[-1]]
    assert refresh_corrections(con, source, config).stored == 0


def test_a_day_the_source_does_not_have_is_an_error(con, source, config):
    source.publish(make_day(D1))
    with pytest.raises(MissingDaysError, match="2025-01-15"):
        load_range(con, source, config, D1, D2)


def test_nothing_is_stored_when_one_day_of_the_answer_is_wrong(con, source, config):
    source.publish(make_day(D1))
    source.publish(make_day(D2)[:-1])
    with pytest.raises(SchemaError):
        load_range(con, source, config, D1, D2)
    assert count(con, "batches") == 0


def test_impossible_ranges_are_refused(con, source, config):
    with pytest.raises(ValueError, match="after end"):
        load_range(con, source, config, D2, D1)
    with pytest.raises(ValueError, match="nothing is published before"):
        load_range(con, source, config, date(2011, 12, 31), D1)
