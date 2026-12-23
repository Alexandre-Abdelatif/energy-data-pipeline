"""After the DAG has run on the sample, check what it left in the warehouse."""

import duckdb

from energy_pipeline.config import load_config

EXPECTED = {
    "2025-10-26": ("definitive", 50),  # day of 25 hours
    "2026-10-31": ("consolidated", 48),
    "2026-11-02": ("realtime", 48),
}

with duckdb.connect(str(load_config().warehouse), read_only=True) as con:
    days = {
        str(day): (nature, half_hours)
        for day, nature, half_hours in con.execute(
            "select local_date, any_value(nature), count(*) from marts.fct_half_hourly group by 1"
        ).fetchall()
    }
    versions = con.execute(
        "select max(n) from (select count(*) as n from raw.batches group by dataset, day)"
    ).fetchone()[0]

found = {day: days.get(day) for day in EXPECTED}
assert found == EXPECTED, found
assert versions == 1, "loading the same day twice must not create a second version"
print(f"{len(days)} days in the warehouse, each stored once")
