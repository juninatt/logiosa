"""Writing the result of a run as plain text.

The order is fixed:
incomplete input, warnings from filtering_rules.yaml, skipped files, the
four groups of shown log lines, and a summary. Every group is written, also
when it is empty, so an empty group is never mistaken for a missing one.
"""

from collections.abc import Iterator, Sequence

from logiosa.filtering import Match
from logiosa.scan import Group, ScanResult, ShownLogLine


def render(result: ScanResult, warnings: Sequence[str]) -> Iterator[str]:
    """Yield the lines of the report.

    Args:
        result: What the run found.
        warnings: The warnings from reading filtering_rules.yaml.

    Yields:
        One line of text at a time, without line endings.
    """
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
    if result.skipped:
        yield f"Skipped files ({len(result.skipped)})"
        for skipped in result.skipped:
            yield f"  {skipped.path} is the same as {skipped.same_as}"
        yield ""
    for group in Group:
        shown = result.groups[group]
        yield f"{group.value} ({len(shown)})"
        if not shown:
            yield "  none"
        for item in shown:
            yield from _log_line(item)
        yield ""
    yield _summary(result)


def _log_line(item: ShownLogLine) -> Iterator[str]:
    line, decision = item.line, item.decision
    yield f"  {line.source}:{line.line_no}  {line.text}"
    yield f"    matched: {_matches(decision.matches)}"
    if decision.conflicts:
        yield f"    conflict: {_matches(decision.conflicts)}"


def _matches(matches: Sequence[Match]) -> str:
    return ", ".join(
        match.source if match.value is None else f"{match.source} {match.value}"
        for match in matches
    )


def _summary(result: ScanResult) -> str:
    counts = [
        _count(len(result.groups[Group.CRITICAL_FINDINGS]), "critical finding"),
        _count(len(result.groups[Group.STATIC_FINDINGS]), "static finding"),
        _count(len(result.groups[Group.FINDINGS]), "finding"),
        f"{len(result.groups[Group.SHOW_LOG_LEVELS])} selected by show_log_levels",
    ]
    if result.incomplete:
        counts.insert(
            0, _count(len(result.incomplete), "file") + " with incomplete input"
        )
    return (
        f"Read {_count(result.log_lines_read, 'log line')} from "
        f"{_count(result.files_read, 'file')}: {', '.join(counts)}."
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
