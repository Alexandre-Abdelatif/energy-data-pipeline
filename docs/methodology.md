# Methodology

## Data

| Dataset on the ODRE portal | Content | Use |
|---|---|---|
| `eco2mix-national-tr` | Real-time data, every 15 minutes, since the last consolidation | Pipeline |
| `eco2mix-national-cons-def` | Consolidated, then definitive data since 2012, every 30 minutes | Pipeline |
| `equilibre-national-mensuel-prod-conso-brute` | Monthly balance published by RTE | Check |
| `pic-annuel-conso-brute` | Highest consumption of each year, published by RTE | Check |

The API is free and needs no key. It allows 50,000 requests a month for the real-time dataset. The
full load since 2012 needs about 350 requests, a daily run needs 5.

Exchanges are positive when France imports. "Import" always means the net physical exchange with all
the neighbours together: France can import from one country and export more to another.

## Versions of a day

RTE publishes a day several times: real-time, consolidated, definitive. The raw layer keeps every
version. A fingerprint (SHA-256) of the rows decides whether a version is new.

To find corrections, the pipeline asks the API to add up 14 columns for each day and compares the
result with its own rows. A correction that leaves the 14 sums unchanged would be missed. The other
option, downloading the last two years every day, was rejected: 24 requests instead of one, for data
that almost never changes.

The model `int_current_versions` chooses the best nature first (definitive, then consolidated, then
real-time), then the last version. The incremental model `fct_half_hourly` rebuilds a day when its
best version is not the one in the table. The usual rule, "load what is after the last date",
would never see a correction of an old day. The table `fct_day_versions` shows the size of each
correction.

## Half-hours

Consolidated data has one value per half-hour, real-time data has two quarters. Real-time quarters
are averaged so that all the days compare. Energy is power multiplied by half an hour.

## Clock changes

The source publishes the same 96 labels every day, from 00:00 to 23:45. Two days a year this is
wrong, and the error is visible in the data:

- **March, 23 hours.** The rows labelled 02:00 to 02:45 describe an hour that does not exist. They
  repeat the values of 03:00 and 01:30, and their UTC timestamp is that of 03:00. Rule: a row is
  kept only if its label agrees with its own timestamp.
- **October, 25 hours.** The hour from 02:00 to 03:00 happens twice and is published once, with the
  timestamp of the second passage. Which one is it? Energy-Charts publishes both hours in UTC. The
  nuclear output published by RTE is closer to the first passage in 7 years out of the 8 where
  both hours are available, and in all of them since 2017. For consumption it is 5 years out of 6
  ([clock_change_hour.csv](../reports/clock_change_hour.csv)). Rule: the row is moved back by one hour.
- The second passage is then missing. It is filled with a straight line between its two neighbours
  and marked `interpolated`. The monthly figures of RTE support this. In October 2024 the published
  rows are 17.0 GWh short on exports, which is one hour of that night, and the gap is 0.0 GWh with
  the interpolated hour.

Over the six clock changes since 2024, the total gap with RTE goes from 55 to 18 GWh. The correction
improves four of the six months and slightly worsens March 2025 (2.4 to 3.5 GWh) and October 2026
(2.8 to 7.4 GWh). Before 2024 the two datasets differ too much for this comparison to say anything
([clock_change_exchanges.csv](../reports/clock_change_exchanges.csv)).

If the source publishes 92 or 100 rows one day, the same rules leave correct rows untouched.

## Checks of the totals

The monthly balance and the yearly peak are separate datasets, but RTE is the source of both. They
prove that the pipeline neither loses nor counts twice, not that the measures are exact.

- **Exchanges.** Before 2021, eco2mix shows on average 63 GWh a month more net exports than the monthly
  balance. From January 2021 the average gap falls to 5 GWh, from one month to the next. A change
  of perimeter fits this better than a calculation error. My guess is the cable that feeds Corsica
  from Italy, since eco2mix excludes Corsica. I found no RTE document that confirms it. The test
  accepts 110 GWh before 2021 and 40 GWh after.
- **Consumption.** Lower than the RTE balance by up to 1.2%, for the same likely reason. The limit
  is 1.5%.
- **Physics.** In each half-hour, consumption must equal production plus imports minus pumping. The
  largest gap is 566 MW in consolidated data, and the limit is 1,000 MW. Real-time data has a limit
  of 5,000 MW, with a warning above 1,000 MW: the wind output of 19 November 2026 drops for a few
  half-hours while consumption does not move.

## Analysis

**Remaining demand** is consumption minus nuclear, wind and solar. It is what hydro, gas, oil, coal and
imports must cover. Hydro is not subtracted because dams are used on purpose at tight moments:
including it would hide the tension the indicator must show.

The bands of 5 GW and the limit of 15 GW for a "tight" system are round numbers, set in
`dbt_project.yml`. They were not adjusted to improve the result.

The three periods were chosen after looking at the data by year: 2022 and 2023 are the years of low
nuclear output. Differences between periods are descriptions, not tests.

I also tried a rule to announce a tight day the day before, with the RTE consumption forecast and the
nuclear output of two days earlier. With the threshold set on 2012-2019, it found 6 of the 16 winter
days with 6 hours or more of imports from January 2024 to October 2026, with 14 false alarms. It is too weak to recommend
and is not in the code.

## Choices and rejected alternatives

| Choice | Alternative | Reason |
|---|---|---|
| DuckDB | PostgreSQL | One file, no server, fast enough: 525,000 raw rows, a full build in seconds |
| All versions kept in raw | Overwrite the day | Corrections can be measured and a wrong one can be traced |
| Values kept as text in raw | Convert on arrival | The source mixes numbers, text and "ND" for missing values. dbt converts, and stops on anything else |
| Raw loads in Python | dbt reading the API | Retries, checks and the search for corrections are easier to test in Python |
| DAG that calls commands | Logic inside the DAG | The same steps run without Airflow, and dbt and Airflow keep separate environments |
| Backfill by month with a command | One Airflow run per day since 2012 | About 350 requests instead of more than 5,000 runs |
| A failed check stops the run | Correct them silently | A wrong total must be seen by someone |

**Moving to a cloud warehouse.** The dbt project would need another adapter and a few date
functions rewritten, and `warehouse.py` would write to that warehouse. Tasks could then run in
parallel, because the limit of one writer comes from DuckDB. None of this has been done here.

## Limits

- One half-hour is missing at the source (1 January 2026, 00:00). It stays empty.
- Battery storage appears only in the real-time dataset and is not used.
- The checks compare RTE with RTE. Only the October check uses another publisher, and its French data also
  comes from RTE through ENTSO-E.
- The number of tight days is small (12 since 2024). One cold winter would change it.
