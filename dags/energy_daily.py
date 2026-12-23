"""Airflow DAG: every morning, load the day before and update the tables.

The DAG only decides when and in which order the steps run. Each step is a command of the
energy_pipeline package, called in the virtual environment of the project, so that dbt and Airflow
never have to agree on the versions of the libraries they share.

Environment variables:
- ENERGY_PYTHON: path of that Python.
- ENERGY_DAG_START: date of the first run. A run asked for an earlier date ends in success without
  doing anything, because Airflow creates no task before the start date. Load the days before it
  with the backfill command, which needs one request per month instead of one run per day.
- ENERGY_WAREHOUSE and ENERGY_SAMPLE_DIR: read by the package, see config.py.
"""

import os
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, CronTriggerTimetable

PROJECT_DIR = Path(__file__).resolve().parents[1]
PYTHON = os.environ.get("ENERGY_PYTHON", "python")
START = os.environ.get("ENERGY_DAG_START", "2026-12-01")

# The run of the 15th, at 06:00, loads the 14th. Using the date of the run and not today's date is
# what makes catch-up and backfill possible.
DAY = "{{ logical_date.in_timezone('Europe/Paris').subtract(days=1).to_date_string() }}"


def step(task_id: str, arguments: str, **options) -> BashOperator:
    """Return a task that runs one command of the package."""
    return BashOperator(
        task_id=task_id,
        bash_command=f'"{PYTHON}" -m energy_pipeline {arguments}',
        cwd=str(PROJECT_DIR),
        **options,
    )


with DAG(
    dag_id="energy_daily",
    description="Load, correct, model and test the French electricity data",
    schedule=CronTriggerTimetable("0 6 * * *", timezone="Europe/Paris"),
    start_date=pendulum.parse(START, tz="Europe/Paris"),
    catchup=True,  # days missed while Airflow was stopped are loaded when it starts again
    max_active_runs=1,  # DuckDB accepts one writer at a time
    default_args={
        "retries": 3,
        "retry_delay": timedelta(minutes=10),
        "retry_exponential_backoff": True,
        "execution_timeout": timedelta(minutes=30),
    },
    tags=["energy"],
    doc_md=__doc__,
) as dag:
    load_day = step("load_day", f"load-day --date {DAY}")
    refresh_corrections = step("refresh_corrections", "refresh")
    load_reference = step("load_reference", "reference")
    build_and_test = step("build_and_test", "build", retries=0)  # a failed data test stays failed
    check_freshness = step("check_freshness", "freshness", retries=0)

    # One after the other: they all write to the same DuckDB file.
    load_day >> refresh_corrections >> load_reference >> build_and_test >> check_freshness
