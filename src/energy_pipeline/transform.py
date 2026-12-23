"""Run dbt from Python, on the same warehouse as the ingestion."""

import os
from pathlib import Path

from energy_pipeline.config import DBT_DIR


class DbtError(RuntimeError):
    """A model could not be built or a data test failed."""


def run_dbt(warehouse: Path, *command: str) -> None:
    """Run a dbt command, for example run_dbt(path, "build"). Raise DbtError if it fails."""
    from dbt.cli.main import dbtRunner  # slow to import, and only some commands need it

    os.environ["ENERGY_WAREHOUSE"] = str(warehouse)  # read by dbt/profiles.yml
    folders = ["--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    result = dbtRunner().invoke([*command, *folders])
    if result.exception:
        raise DbtError(f"dbt {' '.join(command)}: {result.exception}")
    if not result.success:
        failed = [node.node.name for node in result.result if node.status in ("error", "fail")]
        raise DbtError(f"dbt {' '.join(command)} failed: {', '.join(failed) or 'see the log'}")
