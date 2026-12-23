"""The raw layer: every version of every day, exactly as received, in one DuckDB file."""

import hashlib
import json
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import duckdb

from energy_pipeline.schema import ALL_COLUMNS, TOTAL_COLUMNS
from energy_pipeline.source import Totals

_TABLES = f"""
create schema if not exists raw;
create sequence if not exists raw.batch_ids;

-- One line per version of a day. A corrected day gets a new line, the old one stays.
create table if not exists raw.batches (
    batch_id     bigint primary key,
    dataset      varchar not null,
    day          date not null,
    nature       varchar not null,
    row_count    integer not null,
    content_hash varchar not null,
    loaded_at    timestamp not null  -- UTC
);

-- The rows of these versions. Values stay text here, dbt converts them.
create table if not exists raw.eco2mix (
    batch_id  bigint not null,
    dataset   varchar not null,
    day       date not null,
    loaded_at timestamp not null,
    {", ".join(f"{name} varchar" for name in ALL_COLUMNS)}
);
"""


@contextmanager
def connect(path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open the warehouse, create the raw tables if needed, and close it at the end."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as con:
        con.execute("set timezone = 'UTC'")
        con.execute(_TABLES)
        yield con


def content_hash(rows: list[dict]) -> str:
    """Return a fingerprint of the rows of a day. The order of rows and columns is ignored."""
    lines = sorted(json.dumps(row, sort_keys=True, ensure_ascii=False) for row in rows)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def store_day(con: duckdb.DuckDBPyConnection, dataset: str, day: date, rows: list[dict]) -> bool:
    """Store a day if it is new or different from its last version. Return True if stored."""
    digest = content_hash(rows)
    latest = con.execute(
        "select content_hash from raw.batches where dataset = ? and day = ? "
        "order by batch_id desc limit 1",
        [dataset, day],
    ).fetchone()
    if latest and latest[0] == digest:
        return False

    batch_id = con.execute("select nextval('raw.batch_ids')").fetchone()[0]
    con.execute(
        "insert into raw.batches values (?, ?, ?, ?, ?, ?, now()::timestamp)",
        [batch_id, dataset, day, rows[0]["nature"], len(rows), digest],
    )
    _insert_rows(con, batch_id, rows)
    return True


def _insert_rows(con: duckdb.DuckDBPyConnection, batch_id: int, rows: list[dict]) -> None:
    """Copy the rows through a temporary JSON file, much faster than one insert per row."""
    names = ", ".join(ALL_COLUMNS)
    types = ", ".join(f"{name}: 'VARCHAR'" for name in ALL_COLUMNS)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "rows.json"
        path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        con.execute(
            f"""
            insert into raw.eco2mix (batch_id, dataset, day, loaded_at, {names})
            select b.batch_id, b.dataset, b.day, b.loaded_at, r.*
            from read_json(?, format = 'array', columns = {{{types}}}) as r
            cross join (select * from raw.batches where batch_id = ?) as b
            """,
            [str(path), batch_id],
        )


def replace_table(con: duckdb.DuckDBPyConnection, table: str, rows: list[dict]) -> None:
    """Replace a small reference table with its latest published version."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "rows.json"
        path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        con.execute(
            f"create or replace table raw.{table} as select *, now()::timestamp as loaded_at "
            "from read_json(?, format = 'array')",
            [str(path)],
        )


def stored_days(con: duckdb.DuckDBPyConnection) -> set[date]:
    """Return the days with at least one version, whatever the dataset."""
    return {row[0] for row in con.execute("select distinct day from raw.batches").fetchall()}


def stored_totals(con: duckdb.DuckDBPyConnection, dataset: str) -> dict[date, Totals]:
    """Return the totals of the last version of each day, in the format of the source."""
    sums = ", ".join(f"sum(e.{name}::bigint)" for name in TOTAL_COLUMNS)
    rows = con.execute(
        f"""
        with latest as (
            select max(batch_id) as batch_id from raw.batches where dataset = ? group by day
        )
        select e.day, any_value(e.nature), count(*), {sums}
        from raw.eco2mix as e
        inner join latest using (batch_id)
        group by e.day
        """,
        [dataset],
    ).fetchall()
    return {
        row[0]: (row[1], row[2], *(v if v is None else int(v) for v in row[3:])) for row in rows
    }
