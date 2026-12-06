"""The time period given with ``--from`` and ``--to``.

Both are clock times in UTC, written as ``08:00``, ``08:00:30`` or
``08:00:30.250000``, and are compared with the time of day in the timestamp
of each log line. Every log file covers a single day, so no date is needed.

Both ends are included. ``--to`` covers the whole of the last unit written:
``--to 09:30`` includes up to 09:30:59.999999. Either option may be given
alone. A time period cannot cross midnight, so a ``--from`` later than
``--to`` is refused.

The time period decides which log lines are read, as when the user chooses
which log files to scan. It is the only exception to the rule that critical
findings and static findings are always shown (D-015, D-017).
"""

import re
from dataclasses import dataclass
from datetime import time

_CLOCK_TIME = re.compile(r"(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,6}))?)?")
_FORMS = "08:00, 08:00:30 or 08:00:30.250000"
_DIGITS_OF_MICROSECONDS = 6


class PeriodError(Exception):
    """Raised when ``--from`` or ``--to`` cannot be used."""


@dataclass(frozen=True, slots=True)
class TimePeriod:
    """The time of day a log line must have to be read.

    Attributes:
        start: The first time of day included, or None for the start of
            the day.
        end: The last time of day included, or None for the end of the day.
        text: The time period as the user wrote it, for the report, such as
            ``--from 08:00 --to 09:30``.
    """

    start: time | None
    end: time | None
    text: str

    def contains(self, time_of_day: time) -> bool:
        """Tell whether a time of day is inside the time period.

        Args:
            time_of_day: The time of day of a timestamp, in UTC.

        Returns:
            True when the time of day is at or after the start and at or
            before the end.
        """
        if self.start is not None and time_of_day < self.start:
            return False
        return self.end is None or time_of_day <= self.end


def time_period(start: str | None, end: str | None) -> TimePeriod | None:
    """Read the time period from ``--from`` and ``--to``.

    Args:
        start: What follows ``--from``, or None when it is left out.
        end: What follows ``--to``, or None when it is left out.

    Returns:
        The time period, or None when both are left out.

    Raises:
        PeriodError: If a clock time cannot be read, or ``--from`` is later
            than ``--to``.
    """
    if start is None and end is None:
        return None
    first = None if start is None else _clock_time("--from", start, last=False)
    last = None if end is None else _clock_time("--to", end, last=True)
    if first is not None and last is not None and first > last:
        raise PeriodError(
            f"--from {start} is later than --to {end}; a time period cannot "
            "cross midnight, because every log file covers a single day"
        )
    parts = [] if start is None else [f"--from {start}"]
    parts += [] if end is None else [f"--to {end}"]
    return TimePeriod(first, last, " ".join(parts))


def _clock_time(option: str, text: str, *, last: bool) -> time:
    """Read one clock time; with ``last``, the end of the last unit written."""
    match = _CLOCK_TIME.fullmatch(text)
    if match is None:
        raise PeriodError(f"{option} {text}: is not a clock time; write it as {_FORMS}")
    hours, minutes, seconds, fraction = match.groups()
    if int(hours) > 23 or int(minutes) > 59 or int(seconds or 0) > 59:
        raise PeriodError(
            f"{option} {text}: there is no such time of day; write it as {_FORMS}"
        )
    padding = "9" if last else "0"
    if seconds is None:
        seconds = "59" if last else "00"
    if fraction is None:
        fraction = ""
    microseconds = fraction.ljust(_DIGITS_OF_MICROSECONDS, padding)
    return time(int(hours), int(minutes), int(seconds), int(microseconds))
