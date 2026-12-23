"""Read the open data, either from the API or from the sample files of the repository."""

import gzip
import json
import logging
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Protocol

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from energy_pipeline.calendar import day_start_utc
from energy_pipeline.config import Config, SourceConfig
from energy_pipeline.schema import TOTAL_COLUMNS

log = logging.getLogger(__name__)

# Nature of the data, number of rows and one sum per column of TOTAL_COLUMNS.
Totals = tuple[str, int, *tuple[int | None, ...]]


class SourceError(RuntimeError):
    """The source did not answer correctly, even after the retries."""


class Source(Protocol):
    """What the pipeline needs from a source."""

    def fetch(self, dataset: str, start: date, end: date) -> list[dict]:
        """Return the rows of the days start to end, both included."""

    def daily_totals(self, dataset: str, start: date, end: date) -> dict[date, Totals]:
        """Return a few totals per day, to find corrected days without downloading everything."""

    def fetch_table(self, dataset: str) -> list[dict]:
        """Return a whole small dataset."""


class ApiSource:
    """The ODRE open data portal (Opendatasoft Explore API, version 2.1)."""

    def __init__(self, config: SourceConfig) -> None:
        """Prepare a session that retries on network errors, 429 and 5xx answers."""
        self._config = config
        retry = Retry(
            total=config.max_retries,
            backoff_factor=config.backoff_seconds,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
        )
        self._session = requests.Session()
        for scheme in ("https://", "http://"):
            self._session.mount(scheme, HTTPAdapter(max_retries=retry))

    def _export(self, dataset: str, **params: str) -> list[dict]:
        url = f"{self._config.base_url}/{dataset}/exports/json"
        try:
            answer = self._session.get(url, params=params, timeout=self._config.timeout_seconds)
            answer.raise_for_status()
            rows = answer.json()
        except requests.RequestException as error:
            raise SourceError(f"{dataset}: {error}") from error
        if not isinstance(rows, list):
            raise SourceError(f"{dataset}: a list of rows was expected")
        return rows

    @staticmethod
    def _where(start: date, end: date) -> str:
        first, last = day_start_utc(start), day_start_utc(end + timedelta(days=1))
        return (
            f"date_heure >= date'{first:%Y-%m-%dT%H:%M:%SZ}' "
            f"and date_heure < date'{last:%Y-%m-%dT%H:%M:%SZ}'"
        )

    def fetch(self, dataset: str, start: date, end: date) -> list[dict]:
        """Return the rows of the days start to end, both included."""
        return self._export(dataset, where=self._where(start, end), order_by="date,heure")

    def daily_totals(self, dataset: str, start: date, end: date) -> dict[date, Totals]:
        """Let the API add up the columns, so that one small request covers many years."""
        sums = ",".join(f"sum({name}) as {name}" for name in TOTAL_COLUMNS)
        rows = self._export(
            dataset,
            select=f"date,nature,count(*) as n,{sums}",
            where=self._where(start, end),
            group_by="date,nature",
        )
        return {
            date.fromisoformat(row["date"]): (
                row["nature"],
                row["n"],
                *(row[name] for name in TOTAL_COLUMNS),
            )
            for row in rows
        }

    def fetch_table(self, dataset: str) -> list[dict]:
        """Return a whole small dataset."""
        return self._export(dataset)


class SampleSource:
    """The files of data/sample: same rows as the API, for a few days, without the network."""

    def __init__(self, folder: Path) -> None:
        """Remember the folder. Files are named after the datasets."""
        self._folder = folder

    def fetch_table(self, dataset: str) -> list[dict]:
        """Return every row of a sample file."""
        path = self._folder / f"{dataset}.json.gz"
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError as error:
            raise SourceError(f"no sample file {path}") from error

    def fetch(self, dataset: str, start: date, end: date) -> list[dict]:
        """Return the rows of the days start to end, both included."""
        first, last = start.isoformat(), end.isoformat()
        return [row for row in self.fetch_table(dataset) if first <= row["date"] <= last]

    def daily_totals(self, dataset: str, start: date, end: date) -> dict[date, Totals]:
        """Add up the columns of each day."""
        days: dict[str, list[dict]] = defaultdict(list)
        for row in self.fetch(dataset, start, end):
            days[row["date"]].append(row)
        return {date.fromisoformat(day): totals(rows) for day, rows in days.items()}


def totals(rows: list[dict]) -> Totals:
    """Compute the totals of one day from its rows."""

    def add(name: str) -> int | None:
        values = [int(row[name]) for row in rows if row[name] is not None]
        return sum(values) if values else None

    return (rows[0]["nature"], len(rows), *(add(name) for name in TOTAL_COLUMNS))


def make_source(config: Config) -> Source:
    """Return the sample files if ENERGY_SAMPLE_DIR is set, the API otherwise."""
    if config.sample_dir is not None:
        log.info("reading the sample files in %s", config.sample_dir)
        return SampleSource(config.sample_dir)
    return ApiSource(config.source)
