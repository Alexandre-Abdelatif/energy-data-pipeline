from datetime import UTC, date, datetime

import pytest

from energy_pipeline.calendar import day_hours, day_start_utc, group_days, split_range


@pytest.mark.parametrize(
    ("day", "hours"),
    [
        (date(2025, 3, 30), 23),
        (date(2025, 10, 26), 25),
        (date(2025, 10, 25), 24),
        (date(2024, 2, 29), 24),
    ],
)
def test_length_of_the_day(day, hours):
    assert day_hours(day) == hours


def test_midnight_in_paris_is_one_hour_from_utc_in_winter_and_two_in_summer():
    assert day_start_utc(date(2025, 1, 15)) == datetime(2025, 1, 14, 23, tzinfo=UTC)
    assert day_start_utc(date(2025, 7, 15)) == datetime(2025, 7, 14, 22, tzinfo=UTC)


def test_a_range_is_cut_without_gap_or_overlap():
    pieces = list(split_range(date(2025, 1, 1), date(2025, 1, 10), 4))
    assert pieces == [
        (date(2025, 1, 1), date(2025, 1, 4)),
        (date(2025, 1, 5), date(2025, 1, 8)),
        (date(2025, 1, 9), date(2025, 1, 10)),
    ]


def test_consecutive_days_are_grouped():
    days = [date(2025, 1, 5), date(2025, 1, 1), date(2025, 1, 2)]
    assert list(group_days(days)) == [
        (date(2025, 1, 1), date(2025, 1, 2)),
        (date(2025, 1, 5), date(2025, 1, 5)),
    ]
    assert list(group_days([])) == []
