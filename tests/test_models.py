"""Build the dbt models on small invented days and check the results by hand."""

from datetime import date, datetime

import pytest
from conftest import CONSOLIDATED, DEFINITIVE, REALTIME, make_day

from energy_pipeline.ingest import load_range, load_reference, refresh_corrections
from energy_pipeline.transform import DbtError, run_dbt
from energy_pipeline.warehouse import connect

MARCH, OCTOBER = date(2025, 3, 30), date(2025, 10, 26)


def load_and_build(source, config, *days: date) -> None:
    with connect(config.warehouse) as con:
        for day in days:
            load_range(con, source, config, day, day)
        load_reference(con, source, config)
        refresh_corrections(con, source, config)
    run_dbt(config.warehouse, "build")


def query(config, sql: str) -> list[tuple]:
    with connect(config.warehouse) as con:
        return con.execute(sql).fetchall()


def set_hour(rows: list[dict], hour: int, value: int) -> None:
    """Change the consumption of one hour, and the exchanges to keep the balance."""
    for row in rows:
        if row["heure"].startswith(f"{hour:02}") and row["consommation"] is not None:
            row["ech_physiques"] += value - row["consommation"]
            row["consommation"] = value


def test_clock_changes(source, config):
    """23 real hours in March, 25 in October, and energies that match a sum by hand."""
    march = make_day(MARCH)
    set_hour(march, 2, 90000)  # this hour never existed, its rows must have no effect
    october = make_day(OCTOBER)
    set_hour(october, 2, 53000)
    set_hour(october, 3, 47000)
    source.publish(march)
    source.publish(october)
    load_and_build(source, config, MARCH, OCTOBER)

    daily = query(
        config,
        "select hours_in_day, interpolated_half_hours, consumption_gwh from marts.fct_daily "
        "order by local_date",
    )
    # March: 23 hours at 50 GW. October: 23 hours at 50 GW, minus one at 47, plus 53 at 02:00
    # and the second passage, interpolated between 53 and 47: 51 then 49, so 50 on average.
    assert daily[0] == (23, 0, pytest.approx(23 * 50))
    assert daily[1] == (25, 2, pytest.approx(22 * 50 + 53 + 50 + 47))

    night = query(
        config,
        "select start_utc, hour(start_local), status, consumption_mw from marts.fct_half_hourly "
        "where local_date = '2025-10-26' and hour(start_local) = 2 order by 1",
    )
    assert night == [
        (datetime(2025, 10, 26, 0, 0), 2, "published", 53000),
        (datetime(2025, 10, 26, 0, 30), 2, "published", 53000),
        (datetime(2025, 10, 26, 1, 0), 2, "interpolated", pytest.approx(51000)),
        (datetime(2025, 10, 26, 1, 30), 2, "interpolated", pytest.approx(49000)),
    ]


def test_late_corrections_replace_real_time_data(source, config):
    """The corrected day is rebuilt, the other one is left alone, and both versions are kept."""
    first, second = date(2025, 1, 14), date(2025, 1, 15)
    realtime = make_day(first, REALTIME)
    for row in realtime[1::2]:  # quarters at :15 and :45
        row["consommation"], row["ech_physiques"] = 50200, -2800
    source.publish(realtime)
    source.publish(make_day(second, REALTIME))
    load_and_build(source, config, first, second)
    sql = "select nature, consumption_gwh from marts.fct_daily order by local_date"
    # two quarters at 50.0 and 50.2 GW give a half-hour at 50.1 GW
    assert query(config, sql) == [
        ("realtime", pytest.approx(24 * 50.1)),
        ("realtime", pytest.approx(24 * 50)),
    ]
    marker = "update marts.fct_half_hourly set co2_g_per_kwh = -1"
    query(config, marker)

    source.publish(make_day(first, CONSOLIDATED, consommation=51000, ech_physiques=-2000))
    load_and_build(source, config)
    assert query(config, sql) == [
        ("consolidated", pytest.approx(24 * 51)),
        ("realtime", pytest.approx(24 * 50)),
    ]
    touched = "select distinct local_date from marts.fct_half_hourly where co2_g_per_kwh <> -1"
    assert query(config, touched) == [(first,)]
    history = (
        "select previous_nature, nature, consumption_change_mw from marts.fct_day_versions "
        "where consumption_change_mw is not null"
    )
    assert query(config, history) == [("realtime", "consolidated", pytest.approx(900))]


def test_an_older_kind_of_data_never_replaces_a_better_one(source, config):
    day = date(2025, 1, 14)
    source.publish(make_day(day, DEFINITIVE))
    load_and_build(source, config, day)
    source.publish(make_day(day, REALTIME, consommation=60000))
    load_and_build(source, config, day)
    sql = "select nature, avg(consumption_mw) from marts.fct_half_hourly group by all"
    assert query(config, sql) == [("definitive", 50000)]


@pytest.mark.parametrize(
    ("changes", "failed_test"),
    [
        ({"consommation": 5}, "between_stg_eco2mix_consumption"),
        ({"ech_physiques": 3000}, "assert_supply_equals_consumption"),  # wrong sign
    ],
)
def test_implausible_data_stops_the_build(source, config, changes, failed_test):
    day = date(2025, 1, 14)
    source.publish(make_day(day, **changes))
    with pytest.raises(DbtError, match=failed_test):
        load_and_build(source, config, day)


def test_an_empty_warehouse_does_not_pass(source, config):
    with pytest.raises(DbtError, match="assert_not_empty"):
        load_and_build(source, config)
