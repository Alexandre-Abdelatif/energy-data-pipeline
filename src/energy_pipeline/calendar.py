"""Days in French local time. A day lasts 23, 24 or 25 hours."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def day_start_utc(day: date) -> datetime:
    """Return midnight in Paris as a UTC time."""
    return datetime.combine(day, time(), PARIS).astimezone(UTC)


def day_hours(day: date) -> int:
    """Return the length of the day: 23 in March, 25 in October, 24 otherwise."""
    length = day_start_utc(day + timedelta(days=1)) - day_start_utc(day)
    return int(length.total_seconds() // 3600)


def days_between(start: date, end: date) -> Iterator[date]:
    """Yield every day from start to end, both included."""
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


def split_range(start: date, end: date, chunk_days: int) -> Iterator[tuple[date, date]]:
    """Cut a range of days into pieces of at most chunk_days days."""
    while start <= end:
        stop = min(start + timedelta(days=chunk_days - 1), end)
        yield start, stop
        start = stop + timedelta(days=1)


def group_days(days: list[date]) -> Iterator[tuple[date, date]]:
    """Group days into ranges of consecutive days."""
    first = previous = None
    for day in sorted(days):
        if first is None:
            first = day
        elif day - previous > timedelta(days=1):
            yield first, previous
            first = day
        previous = day
    if first is not None:
        yield first, previous
