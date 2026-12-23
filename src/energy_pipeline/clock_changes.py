"""Two outside checks of the way the clock changes are handled. Needs the network.

1. RTE publishes the exchanges of each month in another dataset. Are our monthly totals closer to
   it than a plain sum of the published rows?
2. In October the source publishes the hour from 02:00 to 03:00 once, although it happens twice.
   Which one is it? Energy-Charts (Fraunhofer ISE) publishes the same country in UTC, from the
   data France sends to ENTSO-E, and has both hours in most years since 2015.
"""

import csv
import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from energy_pipeline.config import PROJECT_DIR
from energy_pipeline.warehouse import connect

log = logging.getLogger(__name__)

ENERGY_CHARTS_URL = "https://api.energy-charts.info/public_power"
SECONDS_BETWEEN_REQUESTS = 5  # this free API limits the number of requests

# Published rows added up as they are, against the rows after correction, against RTE.
_EXCHANGES = """
with published as (
    select date_trunc('month', day) as month_start,
           sum(try_cast(ech_physiques as double)) * 0.5 / 1000 as plain_sum_gwh
    from raw.eco2mix
    where batch_id in (select batch_id from intermediate.int_current_versions)
    group by 1
)
select strftime(month_start, '%Y-%m') as month,
       case month(month_start) when 3 then 23 else 25 end as hours_in_clock_change_day,
       round(rte_net_import_gwh, 1) as rte_gwh,
       round(plain_sum_gwh, 1) as plain_sum_gwh,
       round(net_import_gwh, 1) as pipeline_gwh,
       round(abs(plain_sum_gwh - rte_net_import_gwh), 1) as plain_sum_error_gwh,
       round(abs(net_import_gap_gwh), 1) as pipeline_error_gwh
from marts.mart_monthly_reconciliation
inner join published using (month_start)
where month(month_start) in (3, 10)
order by month_start
"""

# Hour between 02:00 and 03:00 on the days of 25 hours, as published.
_OCTOBER_HOURS = """
select local_date, min(start_utc), avg(consumption_mw), avg(nuclear_mw)
from marts.fct_half_hourly
where hour(start_local) = 2 and status = 'published'
  and year(local_date) >= 2015  -- nothing before at Energy-Charts
  and local_date in (select local_date from marts.fct_daily where hours_in_day = 25)
group by local_date
order by local_date
"""


def _second_source(
    session: requests.Session, first_hour: datetime
) -> tuple[dict[str, float], dict[str, float]]:
    """Return consumption and nuclear output of the two hours, from Energy-Charts."""
    answer = session.get(
        ENERGY_CHARTS_URL,
        params={
            "country": "fr",
            "start": f"{first_hour - timedelta(hours=2):%Y-%m-%dT%H:%MZ}",
            "end": f"{first_hour + timedelta(hours=3):%Y-%m-%dT%H:%MZ}",
        },
        timeout=60,
    )
    answer.raise_for_status()
    content = answer.json()
    series = {item["name"]: item["data"] for item in content["production_types"]}

    def average(hour: datetime) -> dict[str, float]:
        rows = [
            index
            for index, seconds in enumerate(content["unix_seconds"])
            if hour <= datetime.fromtimestamp(seconds, UTC) < hour + timedelta(hours=1)
        ]
        result = {}
        for name in ("Load", "Nuclear"):
            values = [series[name][i] for i in rows if series[name][i] is not None]
            if values:
                result[name] = sum(values) / len(values)
        return result

    return average(first_hour), average(first_hour + timedelta(hours=1))


def _closer(ours: float, first: float | None, second: float | None) -> str:
    """Say which hour we are closer to. Empty if one is absent or if both are the same."""
    if first is None or second is None or first == second:
        return ""
    return "first" if abs(ours - first) < abs(ours - second) else "second"


def _october_evidence(rows: list[tuple]) -> list[dict]:
    """Compare the published hour with the first and the second passage of the clock."""
    session = requests.Session()
    retry = Retry(total=4, backoff_factor=15, status_forcelist=(429, 503))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    evidence = []
    for day, start, consumption, nuclear in rows:
        first, second = _second_source(session, start.replace(tzinfo=UTC))
        line = {"day": day}
        for name, ours in (("Load", consumption), ("Nuclear", nuclear)):
            label = name.lower()
            line[f"{label}_published_mw"] = round(ours)
            line[f"{label}_first_hour_mw"] = round(first[name]) if name in first else ""
            line[f"{label}_second_hour_mw"] = round(second[name]) if name in second else ""
            line[f"{label}_closer_to"] = _closer(ours, first.get(name), second.get(name))
        evidence.append(line)
        time.sleep(SECONDS_BETWEEN_REQUESTS)
    return evidence


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    log.info("wrote %s", path)


def write_evidence(warehouse: Path) -> None:
    """Write the two comparisons in reports/."""
    with connect(warehouse) as con:
        cursor = con.execute(_EXCHANGES)
        names = [column[0] for column in cursor.description]
        exchanges = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        october = con.execute(_OCTOBER_HOURS).fetchall()
    _write(PROJECT_DIR / "reports" / "clock_change_exchanges.csv", exchanges)
    _write(PROJECT_DIR / "reports" / "clock_change_hour.csv", _october_evidence(october))
