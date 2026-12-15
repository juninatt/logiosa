"""Joining log lines into log entries.

A log entry is one message written by the logging program. Most are one log
line; a stack trace is one log entry over several log lines. The
``entry_start`` rule in log_format.yaml holds a regular expression that
matches the start of the first log line of a log entry, such as the
timestamp. Every log line it does not match is a continuation line of the
log entry before it. Log lines before the first match in a file form a log
entry of their own, so nothing is lost when a file begins in the middle of
a log entry. Without the rule every log line is a log entry of its own.

Each file is joined on its own: a log entry never spans two files.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from logiosa.io import IncompleteInput, LogLine
from logiosa.rules import EntryStartRule

SEPARATOR = "\n"
"""What stands between two log lines in the text of a log entry."""


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One log entry: its first log line and every continuation line.

    Attributes:
        lines: The log lines of the log entry, in the order of the file,
            all from the same file. Never empty.
    """

    lines: tuple[LogLine, ...]

    @property
    def first(self) -> LogLine:
        """The first log line of the log entry."""
        return self.lines[0]

    @property
    def source(self) -> str:
        """The file the log entry was read from, as shown to the user."""
        return self.lines[0].source

    @property
    def line_no(self) -> int:
        """The line number of the first log line."""
        return self.lines[0].line_no

    @property
    def last_line_no(self) -> int:
        """The line number of the last log line."""
        return self.lines[-1].line_no

    @property
    def text(self) -> str:
        """Every log line of the log entry, joined by ``SEPARATOR``."""
        return SEPARATOR.join(line.text for line in self.lines)

    @property
    def place(self) -> str:
        """The file and line numbers, such as ``a.log:8`` or ``a.log:8-11``."""
        if len(self.lines) == 1:
            return f"{self.source}:{self.line_no}"
        return f"{self.source}:{self.line_no}-{self.last_line_no}"


class EntryJoiner:
    """Joins the log lines of each file into log entries.

    The pattern is built once, when the joiner is made.
    """

    def __init__(self, rule: EntryStartRule | None) -> None:
        """Build the joiner.

        Args:
            rule: Where a log entry begins, or None when every log line is a
                log entry of its own.
        """
        self._start = None if rule is None else re.compile(rule.pattern)

    def join(
        self, items: Iterable[LogLine | IncompleteInput]
    ) -> Iterator[LogEntry | IncompleteInput]:
        """Join the log lines of one file into log entries.

        Args:
            items: The log lines of one file in order, and any incomplete
                input.

        Yields:
            Each log entry once its last log line has been read, and the
            incomplete input after the log entry before it.
        """
        start = self._start
        held: list[LogLine] = []
        for item in items:
            if isinstance(item, IncompleteInput):
                if held:
                    yield LogEntry(tuple(held))
                    held = []
                yield item
                continue
            if held and (start is None or start.match(item.text)):
                yield LogEntry(tuple(held))
                held = []
            held.append(item)
        if held:
            yield LogEntry(tuple(held))
