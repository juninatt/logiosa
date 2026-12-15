"""Writing the result of a run as plain text.

The order is fixed:
incomplete input, warnings from filtering_rules.yaml, skipped files, the
four groups of shown log entries, and a summary. Every group is written,
also when it is empty, so an empty group is never mistaken for a missing
one. A log entry is written with its file and line numbers and its first
log line, then each continuation line after ``    | ``, so the log's own
lines are told apart from the lines ``matched:``, ``matches:`` and
``conflict:``. Each group and the summary state the flagged log entries,
the log entries with at least one match, and their matches, each place a
keyword, a static rule or ``show_log_levels`` matches. A log entry counts
once, in the first group it belongs to, with all its matches. With a time
period, the summary always states how many critical findings, static
findings and other log entries lay outside it.

With an HTML report, the terminal shows only what must be seen at once:
incomplete input, warnings, the summary and where the report was written.
"""

from collections.abc import Iterator, Sequence
from pathlib import Path

from logiosa.filtering import Match
from logiosa.scan import Group, OutsidePeriod, ScanResult, ShownLogEntry

CONTINUATION = "    | "
"""What stands before each continuation line of a log entry."""


def render(result: ScanResult, warnings: Sequence[str]) -> Iterator[str]:
    """Yield the lines of the report.

    Args:
        result: What the run found.
        warnings: The warnings from reading filtering_rules.yaml.

    Yields:
        One line of text at a time, without line endings.
    """
    yield from _incomplete_and_warnings(result, warnings)
    if result.skipped:
        yield f"Skipped files ({len(result.skipped)})"
        for skipped in result.skipped:
            yield f"  {skipped.path} is the same as {skipped.same_as}"
        yield ""
    for group in Group:
        shown = result.groups[group]
        yield f"{group.value} ({_group_counts(shown)})"
        if not shown:
            yield "  none"
        for item in shown:
            yield from _log_entry(item)
        yield ""
    yield from summary(result)


def render_brief(
    result: ScanResult, warnings: Sequence[str], report: Path
) -> Iterator[str]:
    """Yield the lines written in the terminal when an HTML report is written.

    Args:
        result: What the run found.
        warnings: The warnings from reading filtering_rules.yaml.
        report: The HTML report written.

    Yields:
        One line of text at a time, without line endings.
    """
    yield from _incomplete_and_warnings(result, warnings)
    yield from summary(result)
    yield f"Report written to {report}"


def summary(result: ScanResult) -> Iterator[str]:
    """Yield the summary, and the count outside the time period if one is given.

    Args:
        result: What the run found.

    Yields:
        One line of text at a time, without line endings.
    """
    yield _summary(result)
    if result.outside is not None:
        yield _outside(result.outside)


def _incomplete_and_warnings(
    result: ScanResult, warnings: Sequence[str]
) -> Iterator[str]:
    if result.incomplete:
        yield f"Incomplete input ({len(result.incomplete)})"
        for incomplete in result.incomplete:
            yield f"  {incomplete.source}:{incomplete.line_no}  {incomplete.reason}"
        yield ""
    if warnings:
        yield f"Warnings ({len(warnings)})"
        for warning in warnings:
            yield f"  {warning}"
        yield ""


def _log_entry(item: ShownLogEntry) -> Iterator[str]:
    entry, decision = item.entry, item.decision
    yield f"  {entry.place}  {entry.first.text}"
    for line in entry.lines[1:]:
        yield f"{CONTINUATION}{line.text}"
    yield f"    matched: {_matches(decision.matches)}"
    yield f"    matches: {decision.match_count}"
    if decision.conflicts:
        yield f"    conflict: {_matches(decision.conflicts)}"


def _matches(matches: Sequence[Match]) -> str:
    return ", ".join(_match(match) for match in matches)


def _match(match: Match) -> str:
    text = match.source if match.value is None else f"{match.source} {match.value}"
    return text if match.count == 1 else f"{text} ({match.count})"


def _group_counts(shown: Sequence[ShownLogEntry]) -> str:
    """State the flagged log entries of a group and all their matches."""
    matches = sum(item.decision.match_count for item in shown)
    return f"{_count(len(shown), 'flagged log entry')}, {_count(matches, 'match')}"


def _summary(result: ScanResult) -> str:
    counts = [
        f"{group.value}: {_group_counts(result.groups[group])}" for group in Group
    ]
    if result.incomplete:
        counts.insert(
            0, _count(len(result.incomplete), "file") + " with incomplete input"
        )
    return (
        f"Read {_count(result.log_lines_read, 'log line')} in "
        f"{_count(result.log_entries_read, 'log entry')} from "
        f"{_count(len(result.files), 'file')}: {'; '.join(counts)}."
    )


def _outside(outside: OutsidePeriod) -> str:
    counts = [
        _count(outside.critical_findings, "critical finding"),
        _count(outside.static_findings, "static finding"),
        _count(outside.other_log_entries, "other log entry"),
    ]
    return f"Outside the time period {outside.period.text}: {', '.join(counts)}."


def _count(number: int, noun: str) -> str:
    if number == 1:
        return f"{number} {noun}"
    if noun.endswith("entry"):
        plural = f"{noun[:-1]}ies"
    elif noun.endswith("ch"):
        plural = f"{noun}es"
    else:
        plural = f"{noun}s"
    return f"{number} {plural}"
