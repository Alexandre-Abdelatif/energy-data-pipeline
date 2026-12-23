from datetime import date

import pytest
from conftest import make_day

from energy_pipeline.schema import SchemaError, validate

DAY = date(2025, 1, 15)


@pytest.mark.parametrize("day", [DAY, date(2025, 3, 30), date(2025, 10, 26)])
def test_a_normal_answer_is_accepted(day):
    validate(make_day(day))


@pytest.mark.parametrize("value", ["1234", "-12", "ND", None])
def test_numbers_published_as_text_and_missing_values_are_accepted(value):
    rows = make_day(DAY)
    rows[0]["gaz_cogen"] = value
    validate(rows)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("consommation", "n/a", "not a number"),
        ("nature", "Autre", "unknown nature"),
        ("perimetre", "Bretagne", "perimeter"),
        ("heure", "24:00", "unreadable time"),
        ("date_heure", "2025-01-15T00:00:00", "without offset"),
    ],
)
def test_a_wrong_value_is_refused(column, value, message):
    rows = make_day(DAY)
    rows[0][column] = value
    with pytest.raises(SchemaError, match=message):
        validate(rows)


def test_a_missing_column_is_refused():
    rows = make_day(DAY)
    for row in rows:
        del row["nucleaire"]
    with pytest.raises(SchemaError, match="missing columns: nucleaire"):
        validate(rows)


def test_an_incomplete_day_is_refused():
    with pytest.raises(SchemaError, match="95 rows"):
        validate(make_day(DAY)[:-1])


def test_a_duplicated_quarter_is_refused():
    rows = make_day(DAY)
    rows[1] = rows[0]
    with pytest.raises(SchemaError, match="published 2 times"):
        validate(rows)


def test_a_new_column_is_reported_but_accepted(caplog):
    rows = make_day(DAY)
    rows[0]["hydrogene"] = 1
    validate(rows)
    assert "hydrogene" in caplog.text
