# Energy data pipeline

[![tests](https://github.com/Alexandre-Abdelatif/energy-data-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/Alexandre-Abdelatif/energy-data-pipeline/actions/workflows/tests.yml)

**Question.** France exports a lot of electricity. When does it still import, why, and what should a
company that buys its electricity watch?

This project is built to load, day by day, the data that RTE, the French grid operator, publishes under the name
eco2mix: consumption, production by source and exchanges with the neighbours, every 15 or 30 minutes.
Python loads it into a DuckDB file, dbt cleans, models and tests it, and an Airflow DAG describes
the daily run. The figures below cover 1 January 2012 to 22 December 2026.

## Answer

**Imports are now rare.** Since January 2024, France was a net importer during 493 hours, 1.9% of the
time. In 2022 it was 66% of the time, the year when nuclear output fell to 32 GW on average, against
41 to 43 GW since 2024.

![Hours with net imports and nuclear output by year](docs/imports_by_year.png)

**The main driver is the demand left after nuclear, wind and solar**, called remaining demand here.
Since 2024, France imported 0.2% of the time when it was below 5 GW, 40% between 20 and 25 GW, and
80% between 25 and 30 GW. It does not explain everything: in 2022 France imported more than usual at
the same level. With the rates of 2012-2021, the remaining demand of 2022 would have given 22% of
hours with imports, not 66%.

![Share of hours with net imports by remaining demand](docs/imports_by_remaining_demand.png)

**There are two kinds of imports.** From November to March (335 hours since 2024), remaining
demand is above 15 GW in two hours out of three. From April to October (158 hours), 90% of them fall between 10:00 and 18:00
and 79% on a weekend, when consumption is low and remaining demand is only 7 GW on average. These do not
show a lack of power. Cheap solar power from neighbours is a likely reason, but there are no prices
in this data to prove it.

![Share of hours with net imports by month and hour](docs/import_calendar.png)

**Recommendation for an electricity buyer**

1. Watch remaining demand, not consumption alone. Below 15 GW, imports are rare. Above 20 GW,
   prepare. Above 25 GW, expect them.
2. Size the winter protection in days, not in months. Since 2024, only 12 days had 6 hours or more
   of imports with a remaining demand above 15 GW. All were in December or January, with at most 6 in
   one winter. An agreement to reduce consumption on a few days fits better than a protection for
   the whole season.
3. Do not pay for protection against the midday imports of spring and summer.
4. Review this if nuclear output falls. With the output of 2022, points 1 and 2 no longer hold.

## How it works

```
ODRE API --> Python --> raw --> staging --> intermediate --> marts --> reports and charts
             checks     every    types and   best version     dbt tests
             retries    version  real hours  of each day      at each step
```

- **Loading** ([ingest.py](src/energy_pipeline/ingest.py)). By day or by range of days, with retries
  and a check of the columns, types and number of rows. A day is stored only if its content is new,
  so loading twice changes nothing.
- **Late corrections.** Real-time data is replaced by consolidated data after one or two months, then
  by definitive data the next year. Each run asks the API for the daily totals of the whole period,
  in one request, and downloads only the days that changed. Old versions are kept, the best one is
  used, and dbt rebuilds only the days concerned.
- **Days of 23 and 25 hours** ([stg_eco2mix.sql](dbt/models/staging/stg_eco2mix.sql)). The source
  publishes 96 quarters of an hour every day, even when the clock changes. In March it repeats values
  for an hour that never existed. In October it leaves out one hour and gives the wrong time to
  another. The pipeline removes the first, moves the second and fills the missing hour with a
  straight line, marked as interpolated.
- **Models** ([dbt/models](dbt/models)). 13 dbt models, one of them incremental, 51 data tests,
  freshness of the source, and a description of every
  column of the models.
- **Schedule** ([dags/energy_daily.py](dags/energy_daily.py)). The Airflow DAG runs every day at
  06:00 with retries and catch-up. It only calls the commands listed below.

## Is it right?

| Check against other figures published by RTE | Result |
|---|---|
| Net exchanges of each month, 2024 to October 2026 (34 months) | Median gap of 1.4 GWh, largest 21 GWh, for about 7,700 GWh a month |
| Highest consumption of each year, 2012 to 2025 | Same day 14 times out of 14, level within 0.4 GW |
| Consumption of each month, 2012 to October 2026 | 0 to 1.2% lower, eco2mix does not include Corsica |
| Exchanges of October 2024, which has the 25-hour day | Gap of 0.0 GWh, against 17 GWh when the published rows are simply added up |

The monthly exchanges agree less well before 2024: up to 35 GWh from 2021, and about 63 GWh before
2021, probably because of Corsica. Details are in the [methodology](docs/methodology.md). These
comparisons are dbt tests, so a larger gap stops the run.

The tests also found a real error: on 19 November 2026, production and consumption differ by up to
1.6 GW in the real-time data. Such rows are listed as a warning until RTE consolidates the month.

## Run it

Python 3.12, no account and no key needed. On Windows, use `.venv\Scripts\activate`.

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -e .
python -m energy_pipeline run --start 2012-01-01     # everything, about 10 minutes
pytest
```

Use a later `--start` for a shorter run. The steps also exist one by one:

| Command | Step |
|---|---|
| `backfill --start 2025-01-01 --end 2025-12-31` | Load a range of days |
| `load-day --date 2026-12-22` | Load one day and the three days before it |
| `refresh` | Download the days that RTE corrected |
| `reference` | Load the RTE totals used as a check |
| `build` | Build the dbt models and run the data tests |
| `freshness` | Fail if the last data is more than three days old |
| `report` | Write [reports/](reports) and the charts |
| `check-clock-changes` | Compare the clock-change days with two other sources |

Airflow does not run on Windows. The second job of the
[workflow](.github/workflows/tests.yml) installs it on Ubuntu, checks the DAG and executes it
three times on the small files of [data/sample](data/sample): a day of 25 hours, the same day again,
and a period where real-time data follows consolidated data.

## Limits and next steps

- Imports are not a shortage and not a price. Adding day-ahead prices is the most useful next step.
- The recommendation describes the past. It is not a forecast, and 2022 shows that the thresholds
  move.
- The replacement of real-time data by consolidated data is tested with invented days. RTE did not
  publish a new consolidation while I was building the project.
- The missing hour of October is an estimate, for two half-hours a year.
- One DuckDB file means one writer at a time. The [methodology](docs/methodology.md) says what would
  change with a cloud warehouse.

Source: RTE, eco2mix, through the [ODRE portal](https://odre.opendatasoft.com),
Licence Ouverte 2.0 (Etalab). One check uses Energy-Charts (Fraunhofer ISE), CC BY 4.0. The code is
under the MIT licence.

## Résumé en français

Ce projet est conçu pour charger, jour après jour, les données électriques de RTE (eco2mix) dans une base DuckDB.
dbt les nettoie, les modélise et les teste ; un DAG Airflow décrit l'exécution quotidienne.
Les corrections tardives de RTE et les jours de 23 et 25 heures sont traités et testés.
Depuis 2024, la France n'importe que 1,9 % du temps, contre 66 % en 2022.
Un acheteur doit surveiller la demande restante après nucléaire, éolien et solaire, surtout en hiver.
