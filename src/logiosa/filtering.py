"""Deciding which log entries are shown.

A log entry is its first log line and any continuation lines. Its effective
log level and its timestamp are read from its first log line, and only the
first log line is checked for a missing log level, an invalid log level
and an invalid timestamp. The keyword lists, the log request and embedded
log levels are searched in every log line of the log entry, and every log
line is checked for signs of an interrupted log line. Below, "log line"
stands for the whole log entry where that is what is decided.

A log line is shown when any of these holds:

- the ``must_show`` list matches it (a critical finding);
- a static rule finds it: it has no accepted effective log level, it holds
  an embedded log level, its timestamp is missing or cannot be read, it
  was interrupted, or it has more log lines than the limit of
  ``long_log_entry`` (a static finding, or a critical finding when the
  rule's ``critical`` flag is set);
- the ``show_log_levels`` list selects its effective log level;
- the ``show`` list matches it and the ``ignore`` list does not (a finding).

Nothing else hides a log line, so critical findings and static findings are
always shown (D-015). When the ``ignore`` list matches a log line that is
shown anyway, the decision keeps the ``ignore`` keywords as conflicts.

Keywords match anywhere in the log entry except in a found effective log
level, such as ``[INFO]``; a broken effective log level is searched like the
rest of the log line. Each keyword list decides letter case with
``case_sensitive`` and matching part of a word with ``match_part_of_words``;
without it a keyword matches whole words only.

An all rule matches a log entry only when every part matches somewhere in
it, in any order; any form of a part counts. Its match names the rule as
in the fields of lo ui, such as ``all: timeout, slot 4``, and holds every
place a part matches, so each place counts as a match.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from logiosa.entries import SEPARATOR
from logiosa.io import LogLine
from logiosa.levels import LogLevelFinder, LogLevels
from logiosa.rules import FilteringRules, KeywordList, all_rule_label
from logiosa.timestamps import Timestamp, TimestampReader

_WORD_CHARACTER = re.compile(r"\w")

Span = tuple[int, int]
"""Start and end positions of a piece of the text of a log entry.

The text of a log entry is its log lines joined by ``SEPARATOR``, so for a
log entry of one log line it is a position on that log line.
"""


@dataclass(frozen=True, slots=True)
class Match:
    """One list or static rule that matched a log line, and the value.

    Attributes:
        source: The name of the list or static rule as written in
            filtering_rules.yaml, such as ``must_show``, ``show_log_levels``
            or ``invalid_log_level``.
        value: The keyword or log level that matched, or what stands where
            the effective log level belongs, or the word where the timestamp
            belongs, or the sign of an interrupted log line, such as
            ``second timestamp``. None for ``missing_log_level`` when
            nothing stands there, and for ``invalid_timestamp`` when the log
            line has no such word.
        spans: Where in the text of the log entry the value stands, for
            colouring the HTML report. Empty when the match has nothing to colour, such
            as ``missing_log_level`` or ``broken bytes``. Not compared.
    """

    source: str
    value: str | None
    spans: tuple[Span, ...] = field(default=(), compare=False)

    @property
    def count(self) -> int:
        """How many matches this is: one for each place it stands.

        The same keyword three times in a log entry is three matches. A
        match with nothing to colour, such as ``missing_log_level`` or
        ``broken bytes``, is one match.
        """
        return max(1, len(self.spans))


@dataclass(frozen=True, slots=True)
class Decision:
    """Whether a log line is shown, and why.

    Attributes:
        shown: True when the log line is shown.
        critical: True when the log line is a critical finding: the
            ``must_show`` list matches it, or a static rule whose
            ``critical`` flag is set finds it.
        matches: Every list and static rule that matched the log line,
            except the ``ignore`` list, in the order ``must_show``,
            ``show``, ``show_log_levels``, static rules.
        ignored: Every ``ignore`` keyword that matched the log line.
        levels: The effective log level and embedded log levels found.
        timestamp: The timestamp of the log line.
        log_request: True when the ``end_of_file_keywords`` list in
            log_format.yaml matches the log entry.
    """

    shown: bool
    critical: bool
    matches: tuple[Match, ...]
    ignored: tuple[Match, ...]
    levels: LogLevels
    timestamp: Timestamp
    log_request: bool = False

    @property
    def match_count(self) -> int:
        """How many matches the log entry holds, ``ignore`` not counted."""
        return sum(match.count for match in self.matches)

    @property
    def conflicts(self) -> tuple[Match, ...]:
        """The ``ignore`` keywords that would have hidden a shown log line."""
        return self.ignored if self.shown else ()


class LogLineFilter:
    """Decides for each log line whether it is shown.

    Every pattern is built once, when the filter is made.
    """

    def __init__(self, rules: FilteringRules) -> None:
        """Build the filter.

        Args:
            rules: The filter lists and settings from filtering_rules.yaml.
        """
        self._finder = LogLevelFinder(rules.accepted_log_levels, rules.effective_level)
        self._timestamps = TimestampReader(rules.timestamp)
        self._must_show = _KeywordMatcher(rules.must_show)
        self._show = _KeywordMatcher(rules.show)
        self._ignore = _KeywordMatcher(rules.ignore)
        self._log_request = _KeywordMatcher(rules.end_of_file_keywords)
        self._show_log_levels = frozenset(rules.show_log_levels)
        self._critical = rules.critical
        self._max_entry_lines = rules.max_entry_lines

    def decide(
        self, text: str, *, broken_bytes: bool = False, line_ending: bool = True
    ) -> Decision:
        """Decide whether a log entry of one log line is shown.

        Args:
            text: The log line without its line ending.
            broken_bytes: True when the log line held bytes that are not
                valid UTF-8, or NUL bytes.
            line_ending: False when the log line is the last of its file and
                has no line ending.

        Returns:
            Whether the log line is shown, whether it is a critical finding,
            and every list and static rule that matched it.
        """
        line = LogLine(text, "", 1, broken_bytes=broken_bytes, line_ending=line_ending)
        return self.decide_entry((line,))

    def decide_entry(self, lines: Sequence[LogLine]) -> Decision:
        """Decide whether a log entry is shown.

        Args:
            lines: The log lines of the log entry: its first log line and
                any continuation lines. Never empty.

        Returns:
            Whether the log entry is shown, whether it is a critical
            finding, and every list and static rule that matched it. Every
            position is in the log lines joined by ``SEPARATOR``.
        """
        text = lines[0].text
        levels = self._finder.find(text)
        timestamp = self._timestamps.read(text)
        if levels.level_span is None:
            parts: list[tuple[int, str]] = [(0, text)]
        else:
            start, end = levels.level_span
            parts = [(0, text[:start]), (end, text[end:])]
        second_spans = list(_spans(timestamp.second_span))
        embedded_values = list(levels.embedded_log_levels)
        embedded_spans = list(levels.embedded_spans)
        offset = len(text) + len(SEPARATOR)
        for line in lines[1:]:
            parts.append((offset, line.text))
            values, spans = self._finder.find_embedded(line.text)
            embedded_values += values
            embedded_spans += [(offset + a, offset + b) for a, b in spans]
            if timestamp.word is not None and timestamp.time is not None:
                found = self._timestamps.find_same_form(timestamp.word, line.text)
                if found is not None:
                    second_spans.append((offset + found[0], offset + found[1]))
            offset += len(line.text) + len(SEPARATOR)
        if len(lines) > 1:
            levels = replace(
                levels,
                embedded_log_levels=tuple(embedded_values),
                embedded_spans=tuple(embedded_spans),
            )
        broken_bytes = any(line.broken_bytes for line in lines)
        line_ending = lines[-1].line_ending

        must_show = self._must_show.matches(parts)
        show = self._show.matches(parts)
        ignore = self._ignore.matches(parts)
        selected = levels.effective_level in self._show_log_levels

        matches = [Match("must_show", *found) for found in must_show]
        matches += [Match("show", *found) for found in show]
        if selected:
            matches.append(
                Match(
                    "show_log_levels", levels.effective_level, _spans(levels.level_span)
                )
            )
        critical = bool(must_show)
        if levels.has_missing_log_level:
            matches.append(Match("missing_log_level", None))
            critical = critical or self._critical.missing_log_level
        if levels.has_invalid_log_level:
            matches.append(
                Match("invalid_log_level", levels.value, _spans(levels.value_span))
            )
            critical = critical or self._critical.invalid_log_level
        if levels.has_embedded_log_level:
            embedded: dict[str, list[Span]] = {}
            for value, span in zip(
                levels.embedded_log_levels, levels.embedded_spans, strict=True
            ):
                embedded.setdefault(value, []).append(span)
            matches += [
                Match("embedded_log_level", value, tuple(spans))
                for value, spans in embedded.items()
            ]
            critical = critical or self._critical.embedded_log_level
        if timestamp.is_invalid:
            matches.append(
                Match("invalid_timestamp", timestamp.word, _spans(timestamp.span))
            )
            critical = critical or self._critical.invalid_timestamp
        signs = [
            Match("interrupted_log_line", sign, spans)
            for sign, found, spans in (
                ("second timestamp", bool(second_spans), tuple(second_spans)),
                ("broken bytes", broken_bytes, ()),
                ("no line ending", not line_ending, ()),
            )
            if found
        ]
        if signs:
            matches += signs
            critical = critical or self._critical.interrupted_log_line
        long_entry = len(lines) > self._max_entry_lines
        if long_entry:
            matches.append(
                Match(
                    "long_log_entry",
                    f"{len(lines)} log lines, more than {self._max_entry_lines}",
                )
            )
            critical = critical or self._critical.long_log_entry

        static = (
            levels.has_no_log_level
            or levels.has_embedded_log_level
            or timestamp.is_invalid
            or bool(signs)
            or long_entry
        )
        shown = critical or static or selected or (bool(show) and not ignore)
        return Decision(
            shown=shown,
            critical=critical,
            matches=tuple(matches),
            ignored=tuple(Match("ignore", *found) for found in ignore),
            levels=levels,
            timestamp=timestamp,
            log_request=bool(
                self._log_request.matches(tuple((0, line.text) for line in lines))
            ),
        )

    def lacking_end(self, decision: Decision, missing: str) -> Decision:
        """Add the static rule ``missing_end_of_file`` to a decision.

        Args:
            decision: The decision for the last log entry of a log file
                that lacks its end.
            missing: What the log file lacks, for the report.

        Returns:
            The decision, shown, with the match added, and critical when the
            rule's ``critical`` flag is set.
        """
        return replace(
            decision,
            shown=True,
            critical=decision.critical or self._critical.missing_end_of_file,
            matches=(*decision.matches, Match("missing_end_of_file", missing)),
        )


class _KeywordMatcher:
    """Finds which keywords and all rules of one keyword list match a log line.

    A quick check rejects most log lines first: for a case-sensitive list,
    whether the keyword text occurs at all; otherwise one combined pattern
    of the plain keywords and every form of the all rules in any letter
    case. Both find every log line the exact check finds, and more, so the
    quick check never loses a match. Only then is each keyword checked
    exactly, so that every matching keyword is reported.
    """

    def __init__(self, keyword_list: KeywordList) -> None:
        self._case_sensitive = keyword_list.case_sensitive
        flags = 0 if self._case_sensitive else re.IGNORECASE
        part = keyword_list.match_part_of_words
        forms = [form for rule in keyword_list.all_rules for f in rule for form in f]
        self._compiled = {
            keyword: re.compile(_pattern(keyword, part), flags)
            for keyword in dict.fromkeys((*keyword_list.keywords, *forms))
        }
        self._keywords = tuple(dict.fromkeys(keyword_list.keywords))
        self._all_rules = tuple(
            (all_rule_label(rule), rule) for rule in keyword_list.all_rules
        )
        self._any = (
            re.compile("|".join(re.escape(k) for k in self._compiled), flags)
            if self._compiled
            else None
        )

    def matches(
        self, parts: Sequence[tuple[int, str]]
    ) -> tuple[tuple[str, tuple[Span, ...]], ...]:
        """Return every keyword and all rule that matches a log line, and where.

        Args:
            parts: The parts of the log line to search, each with the
                position on the log line where it starts.

        Returns:
            Each matching keyword, then each matching all rule by its name,
            with every position where it, or a part of it, stands on the
            log line.
        """
        if not self._case_sensitive:
            found = self._any
            if found is None or not any(found.search(part) for _, part in parts):
                return ()
        cache: dict[str, tuple[Span, ...]] = {}

        def spans(keyword: str) -> tuple[Span, ...]:
            if keyword not in cache:
                pattern = self._compiled[keyword]
                cache[keyword] = tuple(
                    (offset + match.start(), offset + match.end())
                    for offset, part in parts
                    if not self._case_sensitive or keyword in part
                    for match in pattern.finditer(part)
                )
            return cache[keyword]

        result = [(keyword, spans(keyword)) for keyword in self._keywords]
        result = [(keyword, found) for keyword, found in result if found]
        for label, rule in self._all_rules:
            per_part = [
                tuple(span for form in forms for span in spans(form)) for forms in rule
            ]
            if all(per_part):
                places = sorted({span for found in per_part for span in found})
                result.append((label, tuple(places)))
        return tuple(result)


def _spans(span: Span | None) -> tuple[Span, ...]:
    """Turn one optional position into a tuple of positions."""
    return () if span is None else (span,)


def _pattern(keyword: str, part_of_words: bool) -> str:
    """Build the pattern for one keyword.

    For whole words, the keyword must not have a letter, digit or underscore
    directly before or after it. That check is made only at an end of the
    keyword that is itself a letter, digit or underscore, so a keyword such
    as ``[x]`` still matches in ``a[x]b``.
    """
    escaped = re.escape(keyword)
    if part_of_words:
        return escaped
    before = r"(?<!\w)" if _WORD_CHARACTER.match(keyword[0]) else ""
    after = r"(?!\w)" if _WORD_CHARACTER.match(keyword[-1]) else ""
    return f"{before}{escaped}{after}"
