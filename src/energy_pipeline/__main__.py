"""Command line. Each command is one step, `run` does them all."""

import argparse
import logging
import sys
from datetime import date, datetime, timedelta

import duckdb
from requests import RequestException

from energy_pipeline import ingest, warehouse
from energy_pipeline.calendar import PARIS
from energy_pipeline.config import Config, ConfigError, load_config
from energy_pipeline.schema import SchemaError
from energy_pipeline.source import SourceError, make_source
from energy_pipeline.transform import DbtError, run_dbt

log = logging.getLogger("energy_pipeline")

EXPECTED_ERRORS = (
    ConfigError,
    DbtError,
    SchemaError,
    SourceError,
    ingest.MissingDaysError,
    ValueError,
    RequestException,
    duckdb.IOException,  # warehouse open in another program, or not a DuckDB file
)


def yesterday() -> date:
    """Return the last complete day in France."""
    return datetime.now(PARIS).date() - timedelta(days=1)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="energy_pipeline", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, text: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=text, description=text)

    day = add("load-day", "load one day and the few days before it")
    day.add_argument("--date", type=date.fromisoformat, default=yesterday())
    for name, text in (
        ("backfill", "load a range of days"),
        ("run", "do every step: load, correct, build, test, report"),
    ):
        command = add(name, text)
        command.add_argument("--start", type=date.fromisoformat, required=True)
        command.add_argument("--end", type=date.fromisoformat, default=yesterday())
    add("refresh", "reload the days that RTE corrected since they were loaded")
    add("reference", "load the totals published by RTE, used as a check")
    add("build", "build the dbt models and run the data tests")
    add("freshness", "check that the last data is recent")
    add("report", "write the tables and charts of the report")
    add("check-clock-changes", "compare the clock-change days with two other sources")
    return parser


def _run(args: argparse.Namespace, config: Config) -> None:
    whole = args.command == "run"
    if whole or args.command in ("load-day", "backfill", "refresh", "reference"):
        source = make_source(config)
        with warehouse.connect(config.warehouse) as con:
            if args.command == "load-day":
                ingest.load_day(con, source, config, args.date)
            if whole or args.command == "backfill":
                ingest.load_range(con, source, config, args.start, args.end)
            if whole or args.command == "refresh":
                ingest.refresh_corrections(con, source, config)
            if whole or args.command == "reference":
                ingest.load_reference(con, source, config)
    if whole or args.command == "build":
        run_dbt(config.warehouse, "build")
    if args.command == "freshness":
        if config.sample_dir is not None:
            log.info("freshness is not checked on the sample files, which are old on purpose")
        else:
            run_dbt(config.warehouse, "source", "freshness")
    if whole or args.command == "report":
        from energy_pipeline.report import write_report

        write_report(config.warehouse)
    if args.command == "check-clock-changes":
        from energy_pipeline.clock_changes import write_evidence

        write_evidence(config.warehouse)


def main() -> int:
    """Run the command and return an exit code: 0 if it worked, 1 otherwise."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parser().parse_args()
    try:
        _run(args, load_config())
    except EXPECTED_ERRORS as error:
        log.error("%s: %s", type(error).__name__, error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
