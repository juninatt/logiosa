from datetime import time

import pytest

from logiosa.period import PeriodError, TimePeriod, time_period


def _period(start: str | None, end: str | None) -> TimePeriod:
    period = time_period(start, end)
    assert period is not None
    return period


def test_no_options_mean_no_time_period() -> None:
    assert time_period(None, None) is None


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("09:30", time(9, 30), time(9, 30, 59, 999999)),
        ("09:30:15", time(9, 30, 15), time(9, 30, 15, 999999)),
        ("09:30:15.250000", time(9, 30, 15, 250000), time(9, 30, 15, 250000)),
        ("09:30:15.25", time(9, 30, 15, 250000), time(9, 30, 15, 259999)),
    ],
    ids=["minutes", "seconds", "microseconds", "part of a second"],
)
def test_to_covers_the_whole_of_the_last_unit_written(
    text: str, start: time, end: time
) -> None:
    assert _period(text, None).start == start
    assert _period(None, text).end == end


@pytest.mark.parametrize(
    ("moment", "inside"),
    [
        (time(7, 59, 59, 999999), False),
        (time(8, 0), True),
        (time(9, 30, 40), True),
        (time(9, 30, 59, 999999), True),
        (time(9, 31), False),
    ],
)
def test_both_ends_are_included(moment: time, inside: bool) -> None:
    assert _period("08:00", "09:30").contains(moment) is inside


def test_to_with_seconds_stops_at_that_second() -> None:
    period = _period("08:00", "09:30:30")

    assert not period.contains(time(9, 30, 40))
    assert period.contains(time(9, 30, 30, 500000))


def test_from_alone_reaches_to_the_end_of_the_day() -> None:
    period = _period("08:00", None)

    assert period.contains(time(23, 59, 59, 999999))
    assert not period.contains(time(7, 59))


def test_to_alone_starts_at_the_beginning_of_the_day() -> None:
    period = _period(None, "09:30")

    assert period.contains(time(0, 0))
    assert not period.contains(time(9, 31))


def test_the_period_is_described_as_written() -> None:
    assert _period("08:00", "09:30").text == "--from 08:00 --to 09:30"
    assert _period(None, "09:30").text == "--to 09:30"


@pytest.mark.parametrize(
    ("start", "end", "problem"),
    [
        ("8.00", None, "--from 8.00: is not a clock time"),
        ("8:00", None, "--from 8:00: is not a clock time"),
        (None, "09:30:15.1234567", "--to 09:30:15.1234567: is not a clock time"),
        ("2026-01-01T08:00", None, "is not a clock time"),
        ("25:00", None, "--from 25:00: there is no such time of day"),
        (None, "09:60", "--to 09:60: there is no such time of day"),
        (None, "09:30:60", "there is no such time of day"),
    ],
)
def test_clock_time_that_cannot_be_read_stops_with_an_example(
    start: str | None, end: str | None, problem: str
) -> None:
    with pytest.raises(PeriodError, match=problem) as caught:
        time_period(start, end)

    assert "write it as 08:00, 08:00:30 or 08:00:30.250000" in str(caught.value)


def test_from_later_than_to_stops() -> None:
    with pytest.raises(PeriodError, match="--from 10:00 is later than --to 09:00"):
        time_period("10:00", "09:00")


def test_from_inside_the_minute_of_to_is_allowed() -> None:
    period = _period("09:30:30", "09:30")

    assert period.contains(time(9, 30, 45))
