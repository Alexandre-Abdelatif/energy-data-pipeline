"""The contract with the source: what a valid eco2mix answer looks like."""

import logging
import re
from collections import Counter
from datetime import datetime

log = logging.getLogger(__name__)

KEY_COLUMNS = ("perimetre", "nature", "date", "heure", "date_heure")

# Columns published in both datasets and used by the models.
MAIN_COLUMNS = (
    "consommation",
    "prevision_j1",
    "prevision_j",
    "fioul",
    "charbon",
    "gaz",
    "nucleaire",
    "eolien",
    "solaire",
    "hydraulique",
    "pompage",
    "bioenergies",
    "ech_physiques",
    "taux_co2",
    "ech_comm_angleterre",
    "ech_comm_espagne",
    "ech_comm_italie",
    "ech_comm_suisse",
    "ech_comm_allemagne_belgique",
)

# Kept in the raw layer, not used by the models. Some exist in the real-time dataset only.
OTHER_COLUMNS = (
    "fioul_tac",
    "fioul_cogen",
    "fioul_autres",
    "gaz_tac",
    "gaz_cogen",
    "gaz_ccg",
    "gaz_autres",
    "hydraulique_fil_eau_eclusee",
    "hydraulique_lacs",
    "hydraulique_step_turbinage",
    "bioenergies_dechets",
    "bioenergies_biomasse",
    "bioenergies_biogaz",
    "eolien_terrestre",
    "eolien_offshore",
    "stockage_batterie",
    "destockage_batterie",
)

NUMERIC_COLUMNS = MAIN_COLUMNS + OTHER_COLUMNS
ALL_COLUMNS = KEY_COLUMNS + NUMERIC_COLUMNS

# Columns added up to compare a stored day with the same day at the source. The API stores some
# of the trade columns as text and cannot add them up.
TOTAL_COLUMNS = tuple(name for name in MAIN_COLUMNS if not name.startswith("ech_comm"))

NATURES = ("Données temps réel", "Données consolidées", "Données définitives")
MISSING = (None, "ND")  # "ND" means "non disponible" in some text columns
QUARTER = re.compile(r"([01]\d|2[0-3]):(00|15|30|45)")
NUMBER = re.compile(r"-?\d+(\.\d+)?")

# The source publishes 96 rows a day, even when the clock changes. 92 and 100 are what it should
# publish on these two days: they are accepted in case the source is corrected one day.
ROWS_PER_DAY = (92, 96, 100)


class SchemaError(ValueError):
    """The source no longer respects the contract. Nothing of the request is stored."""


def _row_problem(row: dict) -> str | None:
    """Return the first problem of a row, or None."""
    if row["perimetre"] != "France":
        return f"unexpected perimeter {row['perimetre']!r}"
    if row["nature"] not in NATURES:
        return f"unknown nature {row['nature']!r}"
    if not QUARTER.fullmatch(row["heure"] or ""):
        return f"unreadable time {row['heure']!r}"
    try:
        if datetime.fromisoformat(row["date_heure"]).utcoffset() is None:
            return f"timestamp without offset {row['date_heure']!r}"
    except (TypeError, ValueError):
        return f"unreadable timestamp {row['date_heure']!r}"
    for name in NUMERIC_COLUMNS:
        value = row.get(name)
        if value not in MISSING and not NUMBER.fullmatch(str(value)):
            return f"{name} is not a number: {value!r}"
    return None


def validate(rows: list[dict]) -> None:
    """Check columns, types, duplicates and rows per day. Raise SchemaError on any problem."""
    if not rows:
        return
    names = set().union(*rows)
    missing = [name for name in KEY_COLUMNS + MAIN_COLUMNS if any(name not in r for r in rows)]
    if missing:
        raise SchemaError(f"missing columns: {', '.join(missing)}")
    if unknown := sorted(names - set(ALL_COLUMNS)):
        log.warning("new columns at the source, ignored: %s", ", ".join(unknown))

    problems = [
        f"{row['date']} {row['heure']}: {problem}" for row in rows if (problem := _row_problem(row))
    ]
    keys = Counter((row["date"], row["heure"], row["date_heure"]) for row in rows)
    problems += [f"{key[0]} {key[1]}: published {n} times" for key, n in keys.items() if n > 1]
    days = Counter(row["date"] for row in rows)
    problems += [
        f"{day}: {n} rows, expected one of {ROWS_PER_DAY}"
        for day, n in days.items()
        if n not in ROWS_PER_DAY
    ]
    if problems:
        shown = "; ".join(problems[:5])
        raise SchemaError(f"{len(problems)} problem(s) in the answer. First ones: {shown}")
