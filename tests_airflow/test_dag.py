"""Checks of the DAG itself. Run with the Python where Airflow is installed, see README."""

from pathlib import Path

import pendulum
import pytest
from airflow.dag_processing.dagbag import DagBag
from jinja2 import Template

DAGS = Path(__file__).resolve().parents[1] / "dags"


@pytest.fixture(scope="module")
def dag():
    bag = DagBag(dag_folder=str(DAGS))
    assert bag.import_errors == {}
    return bag.dags["energy_daily"]


def test_steps_run_one_after_the_other(dag):
    order = ["load_day", "refresh_corrections", "load_reference", "build_and_test"]
    order.append("check_freshness")
    assert [task.task_id for task in dag.topological_sort()] == order
    for before, after in zip(order, order[1:], strict=False):
        assert dag.get_task(before).downstream_task_ids == {after}


def test_catchup_and_a_single_writer(dag):
    assert dag.catchup is True
    assert dag.max_active_runs == 1


@pytest.mark.parametrize(
    ("run", "loaded"),
    [
        ("2026-12-15T05:00:00Z", "2026-12-14"),  # 06:00 in Paris in winter
        ("2026-07-15T04:00:00Z", "2026-07-14"),  # 06:00 in Paris in summer
        ("2025-10-27T05:00:00Z", "2025-10-26"),  # the day after the day of 25 hours
        ("2025-03-31T04:00:00Z", "2025-03-30"),  # the day after the day of 23 hours
        ("2026-01-01T05:00:00Z", "2025-12-31"),
    ],
)
def test_a_run_loads_the_day_before(dag, run, loaded):
    command = Template(dag.get_task("load_day").bash_command)
    assert command.render(logical_date=pendulum.parse(run)).endswith(f"load-day --date {loaded}")
