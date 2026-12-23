"""Rebuild the files of data/sample from the API. Only needed if the sample must change."""

import gzip
import json
from datetime import date

from energy_pipeline.config import PROJECT_DIR, load_config
from energy_pipeline.source import ApiSource

CONSOLIDATED_DAYS = (
    (date(2025, 3, 1), date(2025, 3, 31)),  # a full month with a day of 23 hours
    (date(2025, 10, 1), date(2025, 10, 31)),  # a full month with a day of 25 hours
    (date(2026, 10, 30), date(2026, 10, 31)),
)
REALTIME_DAYS = (date(2026, 11, 1), date(2026, 11, 3))
FIRST_REFERENCE_YEAR = "2025"


def save(name: str, rows: list[dict]) -> None:
    """Write a compressed JSON file, identical from one run to the next for the same rows."""
    path = PROJECT_DIR / "data" / "sample" / f"{name}.json.gz"
    content = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(content, mtime=0))
    print(f"{path.name}: {len(rows)} rows, {path.stat().st_size // 1024} KB")


def main() -> None:
    """Download the chosen days and the reference tables."""
    config = load_config().source
    api = ApiSource(config)
    rows = [row for days in CONSOLIDATED_DAYS for row in api.fetch(config.consolidated, *days)]
    save(config.consolidated, rows)
    save(config.realtime, api.fetch(config.realtime, *REALTIME_DAYS))
    for name, column in (
        (config.monthly_balance, "mois"),
        (config.yearly_peak, "date_du_max_conso"),
    ):
        table = sorted(api.fetch_table(name), key=lambda row: row[column])
        save(name, [row for row in table if row[column] >= FIRST_REFERENCE_YEAR])


if __name__ == "__main__":
    main()
