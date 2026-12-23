"""A small imitation of the source. It makes the same clock-change mistakes as the real one."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest

from energy_pipeline import warehouse
from energy_pipeline.calendar import PARIS
from energy_pipeline.config import Config, load_config
from energy_pipeline.schema import NUMERIC_COLUMNS
from energy_pipeline.source import totals

REALTIME, CONSOLIDATED, DEFINITIVE = (
    "Données temps réel",
    "Données consolidées",
    "Données définitives",
)

# Physically balanced: 50,000 = 40,000 + 5,000 + 2,000 + 1,000 + 6,000 - 1,000 - 3,000
VALUES = {
    "consommation": 50000,
    "nucleaire": 40000,
    "eolien": 5000,
    "solaire": 2000,
    "gaz": 1000,
    "hydraulique": 6000,
    "pompage": -1000,
    "ech_physiques": -3000,
}


def make_day(day: date, nature: str = DEFINITIVE, **changes: int) -> list[dict]:
    """Return the 96 rows of a day, labelled 00:00 to 23:45 like the source does every day."""
    rows = []
    for quarter in range(96):
        local = datetime(day.year, day.month, day.day) + timedelta(minutes=15 * quarter)
        # What the source does: in March 02:00 gets the timestamp of 03:00, in October it gets the
        # timestamp of its second passage.
        utc = local.replace(tzinfo=PARIS, fold=int(day.month == 10)).astimezone(UTC)
        measured = nature == REALTIME or quarter % 2 == 0
        values = {name: 0 for name in NUMERIC_COLUMNS} | VALUES | changes
        row = {name: value if measured else None for name, value in values.items()}
        row["prevision_j1"] = 51000
        rows.append(
            {
                "perimetre": "France",
                "nature": nature,
                "date": day.isoformat(),
                "heure": f"{local:%H:%M}",
                "date_heure": utc.isoformat(),
                **row,
            }
        )
    return rows


class FakeSource:
    """Datasets held in memory. It counts the days it sends."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.days: dict[str, dict[date, list[dict]]] = {
            config.source.consolidated: {},
            config.source.realtime: {},
        }
        self.sent: list[tuple[str, date]] = []

    def publish(self, rows: list[dict]) -> None:
        """Publish a day. Consolidated data replaces real-time data."""
        day = date.fromisoformat(rows[0]["date"])
        realtime = self.days[self.config.source.realtime]
        if rows[0]["nature"] == REALTIME:
            realtime[day] = rows
        else:
            realtime.pop(day, None)
            self.days[self.config.source.consolidated][day] = rows

    def fetch(self, dataset: str, start: date, end: date) -> list[dict]:
        found = {d: rows for d, rows in self.days[dataset].items() if start <= d <= end}
        self.sent += [(dataset, day) for day in found]
        return [row for rows in found.values() for row in rows]

    def daily_totals(self, dataset: str, start: date, end: date) -> dict:
        return {d: totals(rows) for d, rows in self.days[dataset].items() if start <= d <= end}

    def fetch_table(self, dataset: str) -> list[dict]:
        if dataset == self.config.source.monthly_balance:
            row = {"production_totale": 1.0, "pompage": 1.0, "solde_echanges_physiques": 1.0}
            return [{"mois": "2000-01", "consommation_brute": 1.0, **row}]
        return [{"date_du_max_conso": "2000-01-01", "pic_annuel_consommation": 1.0}]


@pytest.fixture
def config(tmp_path, monkeypatch) -> Config:
    monkeypatch.setenv("ENERGY_WAREHOUSE", str(tmp_path / "test.duckdb"))
    monkeypatch.delenv("ENERGY_SAMPLE_DIR", raising=False)
    return load_config()


@pytest.fixture
def source(config) -> FakeSource:
    return FakeSource(config)


@pytest.fixture
def con(config) -> Iterator[duckdb.DuckDBPyConnection]:
    with warehouse.connect(config.warehouse) as connection:
        yield connection
