"""Reading the timestamp of a log line.

The timestamp stands in the word that the ``timestamp`` rule in
filtering_rules.yaml names, the first word in the log files at hand, and is
written in ISO 8601 with a date and a time of day, such as
``2026-01-01T08:15:02.123456+0000``. The time zone in the timestamp is used;
a timestamp without one is read as UTC. Every timestamp is turned into UTC.

A log line whose timestamp is missing or cannot be read is found by the
static rule ``invalid_timestamp``.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from logiosa.rules import TimestampRule

_TIME_SEPARATOR = "T"


@dataclass(frozen=True, slots=True)
class Timestamp:
    """The timestamp of one log line.

    Attributes:
        word: The word where the timestamp belongs, or None when the log
            line has fewer words.
        time: The timestamp in UTC, or None when it is missing or cannot be
            read.
    """

    word: str | None
    time: datetime | None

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

    def read(self, text: str) -> Timestamp:
        """Read the timestamp of one log line.

        Args:
            text: The log line without its line ending.

        Returns:
            The word where the timestamp belongs and the timestamp in UTC.
        """
        words = text.split(maxsplit=self._word)
        if len(words) < self._word:
            return Timestamp(None, None)
        word = words[self._word - 1]
        return Timestamp(word, _parse(word))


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
