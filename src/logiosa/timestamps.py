"""Reading the timestamp of a log line.

The timestamp stands in the word that the ``timestamp`` rule in
log_format.yaml names, the first word in the log files at hand, and is
written in ISO 8601 with a date and a time of day, such as
``2026-01-01T08:15:02.123456+0000``. The time zone in the timestamp is used;
a timestamp without one is read as UTC. Every timestamp is turned into UTC.

A log line whose timestamp is missing or cannot be read is found by the
static rule ``invalid_timestamp``. A log line that holds a second timestamp
of the same form after its own was cut off, and the next log line was
written on after it; the static rule ``interrupted_log_line`` finds it. The
same holds for a continuation line of a log entry that holds a timestamp of
the form of its first log line anywhere.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice

from logiosa.rules import TimestampRule

_TIME_SEPARATOR = "T"
_WORD = re.compile(r"\S+")
_DIGITS = re.compile(r"(\d+)")
_ANY_DIGIT_AS_ZERO = str.maketrans("123456789", "000000000")


@dataclass(frozen=True, slots=True)
class Timestamp:
    """The timestamp of one log line.

    Attributes:
        word: The word where the timestamp belongs, or None when the log
            line has fewer words.
        time: The timestamp in UTC, or None when it is missing or cannot be
            read.
        span: Where ``word`` stands on the log line, or None.
        second_span: Where a timestamp of the same form stands later on the
            log line, or None.
    """

    word: str | None
    time: datetime | None
    span: tuple[int, int] | None = None
    second_span: tuple[int, int] | None = None

    @property
    def second_timestamp(self) -> bool:
        """True when a timestamp of the same form stands later on the log line."""
        return self.second_span is not None

    @property
    def is_invalid(self) -> bool:
        """True when the timestamp is missing or cannot be read."""
        return self.time is None


class TimestampReader:
    """Reads the timestamp of each log line by the ``timestamp`` rule."""

    def __init__(self, rule: TimestampRule) -> None:
        """Build the reader.

        Args:
            rule: Where the timestamp stands on a log line.
        """
        self._word = rule.word
        self._forms: dict[str, tuple[re.Pattern[str], int]] = {}

    def read(self, text: str) -> Timestamp:
        """Read the timestamp of one log line.

        Args:
            text: The log line without its line ending.

        Returns:
            The word where the timestamp belongs, the timestamp in UTC, and
            whether a second timestamp of the same form follows it.
        """
        found = next(islice(_WORD.finditer(text), self._word - 1, None), None)
        if found is None:
            return Timestamp(None, None)
        word = found.group()
        time = _parse(word)
        if time is None:
            return Timestamp(word, None, found.span())
        pattern, year = self._form(word)
        second = pattern.search(text, found.end())
        second_span = None if second is None else (second.start() - year, second.end())
        return Timestamp(word, time, found.span(), second_span)

    def find_same_form(self, word: str, text: str) -> tuple[int, int] | None:
        """Find a timestamp written in the same form as ``word`` on a log line.

        Used for the continuation lines of a log entry: a timestamp of the
        same form as the one on the first log line, anywhere on a
        continuation line, means the next log entry was written on into it.

        Args:
            word: The readable timestamp of the first log line.
            text: The continuation line without its line ending.

        Returns:
            Where the first such timestamp stands, or None.
        """
        pattern, year = self._form(word)
        found = pattern.search(text)
        return None if found is None else (found.start() - year, found.end())

    def _form(self, word: str) -> tuple[re.Pattern[str], int]:
        """Return a pattern for timestamps written in the same form as ``word``.

        Every run of digits may hold other digits of the same count; every
        other character must be the same, so ``2026-01-01T08:00:01+0000``
        has the form ``dddd-dd-ddTdd:dd:dd+dddd``.

        A readable timestamp starts with the digits of the year followed by
        a separator. The pattern starts at that separator and looks back for
        the digits before it, so the search can skip quickly to it. The
        number of those digits is returned with the pattern, to find where
        a match really starts.
        """
        form = word.translate(_ANY_DIGIT_AS_ZERO)
        found = self._forms.get(form)
        if found is None:
            parts = [part for part in _DIGITS.split(word) if part]
            digits, separator, *rest = [
                rf"\d{{{len(part)}}}" if part.isdigit() else re.escape(part)
                for part in parts
            ]
            start = rf"{separator}(?<=(?<!\d){digits}{separator})"
            pattern = re.compile(rf"{start}{''.join(rest)}(?!\d)")
            found = (pattern, len(parts[0]))
            self._forms[form] = found
        return found


def _parse(word: str) -> datetime | None:
    """Read an ISO 8601 timestamp with a time of day, in UTC."""
    if _TIME_SEPARATOR not in word:
        return None
    try:
        time = datetime.fromisoformat(word)
    except ValueError:
        return None
    if time.tzinfo is None:
        return time.replace(tzinfo=UTC)
    return time.astimezone(UTC)
