"""Finding the log level of a log line.

The effective log level is the log line's own log level: the value in square
brackets directly after the first ``": "`` on the log line, such as
``[ERROR]``. Only a value in ``accepted_log_levels`` is an effective log level,
with the same letter case. A log line without ``": "`` takes its effective
log level from the first brackets on it that hold an accepted value, so
``quillon[7] [INFO]`` has INFO.

Without an effective log level, one of two static rules finds the log line.
The invalid log level rule finds an attempt at a log level where the
effective log level belongs:

- any value in the brackets after the first ``": "``, such as ``[NOTICE]``
  or ``[error]``;
- without brackets there, the word directly after the first ``": "`` when it
  starts with an opening bracket (``[INFO``), is an accepted value in any
  letter case (``INFO``, ``error``), or is made only of upper case letters
  (``NOTICE``);
- on a log line without ``": "``, the first brackets that hold only
  letters, such as ``[NOTICE]``; brackets such as ``[7]`` are skipped.

The missing log level rule finds every other log line without an effective
log level: empty brackets, an ordinary word such as ``quillon: ready``, or
nothing that looks like a log level at all.

Another static rule finds every log line that holds a value from
``accepted_log_levels`` as a whole word, in any letter case, anywhere except
in the brackets where the effective log level belongs. ``Error`` and ``eRRoR``
count; ``errors``, ``warning`` and ``error_code`` do not. What stands in
those brackets, or in an invalid log level, never counts as an embedded log
level, such as ``[error]`` or ``error`` directly after the first ``": "``.
"""

import re
import string
from collections.abc import Iterable
from dataclasses import dataclass

from logiosa.rules import EffectiveLevelRule


@dataclass(frozen=True, slots=True)
class LogLevels:
    """What the log level rules found on one log line.

    Attributes:
        effective_level: The log line's own log level, or None when the log
            line has no log level.
        value: What stands where the effective log level belongs: the
            value in the brackets, such as ``NOTICE``, or a word without
            brackets that is an attempt at a log level, such as ``INFO`` or
            ``[INFO``. None or empty when nothing there looks like a log
            level. Equal to ``effective_level`` when that is found.
        level_span: Where the effective log level stands on the log line,
            brackets included, as start and end positions, or None.
        embedded_log_levels: Every log level found elsewhere on the log line,
            as written there, such as ``error`` or ``wARN``.
        value_span: Where ``value`` stands on the log line, or None.
        embedded_spans: Where each of ``embedded_log_levels`` stands on the
            log line, in the same order.
    """

    effective_level: str | None
    value: str | None
    level_span: tuple[int, int] | None
    embedded_log_levels: tuple[str, ...]
    value_span: tuple[int, int] | None = None
    embedded_spans: tuple[tuple[int, int], ...] = ()

    @property
    def has_no_log_level(self) -> bool:
        """True when the log line has no effective log level."""
        return self.effective_level is None

    @property
    def has_missing_log_level(self) -> bool:
        """True when the static rule for a missing log level applies.

        Nothing that looks like a log level stands where the effective log
        level belongs: the brackets are empty, an ordinary word follows the
        first ``": "``, or the log line has no ``": "`` and no brackets with
        an accepted value or only letters.
        """
        return self.effective_level is None and not self.value

    @property
    def has_invalid_log_level(self) -> bool:
        """True when the static rule for an invalid log level applies.

        An attempt at a log level stands where the effective log level
        belongs, but not an accepted value in closed brackets: such as
        ``[NOTICE]``, ``[error]``, ``INFO`` or ``NOTICE`` without brackets,
        or ``[INFO`` not closed.
        """
        return self.effective_level is None and bool(self.value)

    @property
    def has_embedded_log_level(self) -> bool:
        """True when the static rule for an embedded log level applies."""
        return bool(self.embedded_log_levels)


class LogLevelFinder:
    """Finds the effective log level and any embedded log level on log lines.

    The search pattern is built once, so each log line costs one pass.
    """

    def __init__(
        self, accepted_log_levels: Iterable[str], rule: EffectiveLevelRule
    ) -> None:
        """Build the finder.

        Args:
            accepted_log_levels: The values that count as effective log levels.
            rule: Where the effective log level stands on a log line.
        """
        self._accepted = frozenset(accepted_log_levels)
        self._accepted_any_case = frozenset(level.lower() for level in self._accepted)
        self._rule = rule
        alternatives = "|".join(map(re.escape, sorted(self._accepted)))
        opening, closing = re.escape(rule.opening), re.escape(rule.closing)
        self._bracketed = re.compile(f"{opening}({alternatives}){closing}")
        self._bracketed_letters = re.compile(rf"{opening}([^\W\d_]+){closing}")
        self._second = re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE)

    def find(self, text: str) -> LogLevels:
        """Find the log levels of one log line.

        Args:
            text: The log line without its line ending.

        Returns:
            The effective log level, the value where it belongs, and every embedded
            log level.
        """
        value, span, closed = self._value_and_span(text)
        if span is None:
            values, spans = self._embedded(text, 0, len(text))
            return LogLevels(None, None, None, values, embedded_spans=spans)
        start, end = span
        before, before_spans = self._embedded(text, 0, start)
        after, after_spans = self._embedded(text, end, len(text))
        values, spans = before + after, before_spans + after_spans
        if not closed or value not in self._accepted:
            return LogLevels(None, value, None, values, span, spans)
        return LogLevels(value, value, span, values, span, spans)

    def find_embedded(
        self, text: str
    ) -> tuple[tuple[str, ...], tuple[tuple[int, int], ...]]:
        """Find the embedded log levels on a continuation line of a log entry.

        A continuation line has no place where the effective log level
        belongs, so every value from ``accepted_log_levels`` on it, as a
        whole word in any letter case, is an embedded log level.

        Args:
            text: The continuation line without its line ending.

        Returns:
            Every embedded log level as written, and where each stands on
            the log line.
        """
        return self._embedded(text, 0, len(text))

    def _value_and_span(
        self, text: str
    ) -> tuple[str | None, tuple[int, int] | None, bool]:
        """Find where the effective log level belongs and what stands there.

        Returns the value, the position it covers on the log line, and True
        when the value stood in closed brackets. A value that is not
        accepted is an invalid log level; an empty value, or None, is a
        missing log level. The position is left out from the search for
        embedded log levels.
        """
        rule = self._rule
        position = text.find(rule.after)
        if position < 0:
            match = self._bracketed.search(text) or self._bracketed_letters.search(text)
            if match is None:
                return None, None, False
            return match.group(1), match.span(), True
        start = position + len(rule.after)
        closing = text.find(rule.closing, start + len(rule.opening))
        if text.startswith(rule.opening, start) and closing >= 0:
            end = closing + len(rule.closing)
            return text[start + len(rule.opening) : closing], (start, end), True
        space = text.find(" ", start)
        end = len(text) if space < 0 else space
        word = text[start:end]
        if self._is_attempt(word):
            return word, (start, end), False
        return None, None, False

    def _is_attempt(self, word: str) -> bool:
        """Tell whether a word without brackets is an attempt at a log level.

        Punctuation at the end of the word, such as the colon in ``ERROR:``,
        is not counted.
        """
        core = word.rstrip(string.punctuation)
        return (
            word.startswith(self._rule.opening)
            or core.lower() in self._accepted_any_case
            or (core.isalpha() and core.isupper())
        )

    def _embedded(
        self, text: str, start: int, end: int
    ) -> tuple[tuple[str, ...], tuple[tuple[int, int], ...]]:
        """Find the embedded log levels between two positions, and where."""
        found = list(self._second.finditer(text[start:end]))
        return (
            tuple(match.group() for match in found),
            tuple((start + match.start(), start + match.end()) for match in found),
        )
