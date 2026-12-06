"""Finding the log level of a log line.

The effective log level is the log line's own log level: the value in square
brackets directly after the first ``": "`` on the log line, such as
``[ERROR]``. Only a value in ``accepted_log_levels`` is an effective log level,
with the same letter case. Any other value there, or no brackets there at
all, means the log line has no log level, which a static rule finds. When
the brackets are missing or not closed, the effective log level is broken,
and the text from the first ``": "`` up to the next space is taken as the
broken effective log level. A log line without ``": "`` takes its
effective log level from the first brackets on it that hold an accepted
value, so ``quillon[7] [INFO]`` has INFO.

Another static rule finds every log line that holds a value from
``accepted_log_levels`` as a whole word, in any letter case, anywhere except
in the brackets where the effective log level belongs. ``Error`` and ``eRRoR``
count; ``errors``, ``warning`` and ``error_code`` do not. What stands in
those brackets, or in a broken effective log level, never counts as an
embedded log level, also when it is not an accepted value, such as
``[error]``.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from logiosa.rules import EffectiveLevelRule


@dataclass(frozen=True, slots=True)
class LogLevels:
    """What the log level rules found on one log line.

    Attributes:
        effective_level: The log line's own log level, or None when the log
            line has no log level.
        value: What stands in the brackets where the effective log level
            belongs, such as ``NOTICE``, or None when there are no brackets
            there. Equal to ``effective_level`` when that is found.
        level_span: Where the effective log level stands on the log line,
            brackets included, as start and end positions, or None.
        embedded_log_levels: Every log level found elsewhere on the log line,
            as written there, such as ``error`` or ``wARN``.
    """

    effective_level: str | None
    value: str | None
    level_span: tuple[int, int] | None
    embedded_log_levels: tuple[str, ...]

    @property
    def has_no_log_level(self) -> bool:
        """True when the static rule for log lines without a log level applies."""
        return self.effective_level is None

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
        self._rule = rule
        alternatives = "|".join(map(re.escape, sorted(self._accepted)))
        self._bracketed = re.compile(
            f"{re.escape(rule.opening)}({alternatives}){re.escape(rule.closing)}"
        )
        self._second = re.compile(rf"\b(?:{alternatives})\b", re.IGNORECASE)

    def find(self, text: str) -> LogLevels:
        """Find the log levels of one log line.

        Args:
            text: The log line without its line ending.

        Returns:
            The effective log level, the value where it belongs, and every embedded
            log level.
        """
        value, span = self._value_and_span(text)
        if span is None:
            return LogLevels(None, None, None, self._embedded(text))
        start, end = span
        embedded = self._embedded(text[:start]) + self._embedded(text[end:])
        if value is None or value not in self._accepted:
            return LogLevels(None, value, None, embedded)
        return LogLevels(value, value, span, embedded)

    def _value_and_span(self, text: str) -> tuple[str | None, tuple[int, int] | None]:
        """Find where the effective log level belongs and what stands there.

        Returns the value in the brackets after the first ``after`` text and
        the position of the brackets. When the brackets are missing or not
        closed, the effective log level is broken: the value is None and the
        position covers the text up to the next space, so that text never
        counts as an embedded log level. Without the ``after`` text, the
        first brackets that hold an accepted value are used; without those,
        both are None.
        """
        rule = self._rule
        position = text.find(rule.after)
        if position < 0:
            match = self._bracketed.search(text)
            if match is None:
                return None, None
            return match.group(1), match.span()
        start = position + len(rule.after)
        closing = text.find(rule.closing, start + len(rule.opening))
        if not text.startswith(rule.opening, start) or closing < 0:
            space = text.find(" ", start)
            return None, (start, len(text) if space < 0 else space)
        end = closing + len(rule.closing)
        return text[start + len(rule.opening) : closing], (start, end)

    def _embedded(self, text: str) -> tuple[str, ...]:
        return tuple(match.group() for match in self._second.finditer(text))
