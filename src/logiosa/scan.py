"""Running the filter over the input and sorting the shown log entries.

The log lines of each file are joined into log entries by the
``entry_start`` rule. Every log entry is read once and decided at once;
only the shown log entries are kept, each in the first group it belongs
to, and all of them in the order read, for the HTML report.
Incomplete input is kept apart, because it is written before everything
else. A log entry outside the time period is not kept, only counted, so the
report can say how many critical findings and static findings lay outside
it. Whether a log entry lies outside is decided by the timestamp of its
first log line, so a log entry is read whole or not at all. A log entry
without a readable timestamp is never outside.

The last log entry of each file is decided only when the file has been
read, because a log file that lacks its end is found on its last log entry.
That finding belongs to the file, not to a time of day, so it is shown
whatever the time period.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from logiosa.end_of_file import MISSING, EndOfFile
from logiosa.entries import EntryJoiner, LogEntry
from logiosa.filtering import Decision, LogLineFilter
from logiosa.io import (
    IncompleteInput,
    LogLine,
    SkippedDuplicate,
    read_log_lines,
    resolve_inputs,
    skip_duplicates,
)
from logiosa.period import TimePeriod
from logiosa.rules import FilteringRules

PROGRESS_STEP = 10_000
"""How many log lines are read between two progress reports."""

STATIC_RULE_SOURCES = frozenset(
    {
        "missing_log_level",
        "invalid_log_level",
        "embedded_log_level",
        "invalid_timestamp",
        "interrupted_log_line",
        "missing_end_of_file",
        "long_log_entry",
    }
)


class Group(Enum):
    """The groups the shown log entries are written in, in this order."""

    CRITICAL_FINDINGS = "Critical findings"
    STATIC_FINDINGS = "Static findings"
    FINDINGS = "Findings"
    SHOW_LOG_LEVELS = "Selected by show_log_levels"


@dataclass(frozen=True, slots=True)
class ShownLogEntry:
    """A log entry that is shown, with the reasons.

    Attributes:
        entry: The log entry as read, with its file and line numbers.
        decision: Why it is shown, and any conflict with ``ignore``.
    """

    entry: LogEntry
    decision: Decision


@dataclass(slots=True)
class OutsidePeriod:
    """How many log entries lay outside the time period.

    Attributes:
        period: The time period, as the user wrote it.
        critical_findings: Critical findings outside it.
        static_findings: Static findings outside it.
        other_log_entries: Every other log entry outside it.
    """

    period: TimePeriod
    critical_findings: int = 0
    static_findings: int = 0
    other_log_entries: int = 0


@dataclass(slots=True)
class ScanResult:
    """Everything one run found.

    Attributes:
        incomplete: Every file that could not be read to the end.
        skipped: Every file skipped because another file has the same bytes.
        groups: The shown log entries of each group, in the order read.
        shown: Every shown log entry once, in the order read.
        log_lines_read: How many log lines were read.
        log_entries_read: How many log entries the log lines were joined
            into.
        files: The files read, in the order read.
        outside: How many log entries lay outside the time period, or None
            when no time period was given.
    """

    incomplete: list[IncompleteInput] = field(default_factory=list)
    skipped: list[SkippedDuplicate] = field(default_factory=list)
    groups: dict[Group, list[ShownLogEntry]] = field(
        default_factory=lambda: {group: [] for group in Group}
    )
    shown: list[ShownLogEntry] = field(default_factory=list)
    log_lines_read: int = 0
    log_entries_read: int = 0
    files: list[Path] = field(default_factory=list)
    outside: OutsidePeriod | None = None


def scan(
    specs: Iterable[str], rules: FilteringRules, period: TimePeriod | None = None
) -> ScanResult:
    """Read the input and decide every log entry.

    Args:
        specs: Log files, directories and wildcard patterns.
        rules: The filter lists and settings from filtering_rules.yaml.
        period: The time period, or None to read every log line.

    Returns:
        The incomplete input, the skipped files and the shown log entries
        in their groups.

    Raises:
        InputError: If a path does not exist or a pattern matches no file.
    """
    return scan_files(resolve_inputs(specs), rules, period)


def scan_files(
    files: Sequence[Path],
    rules: FilteringRules,
    period: TimePeriod | None = None,
    *,
    names: Mapping[Path, str] | None = None,
    progress: Callable[[int], None] | None = None,
) -> ScanResult:
    """Read a list of files and decide every log entry.

    Args:
        files: The files to read, in order.
        rules: The filter lists and settings from filtering_rules.yaml.
        period: The time period, or None to read every log line.
        names: The name shown for each file, when it is a copy whose own
            path means nothing to the user; the path when left out.
        progress: Called with the number of log lines read so far, every
            ``PROGRESS_STEP`` log lines and once at the end.

    Returns:
        The incomplete input, the skipped files and the shown log entries
        in their groups.
    """
    shown = dict(names or {})

    def name(path: Path) -> str:
        return shown.get(path, str(path))

    paths, skipped = skip_duplicates(files)
    result = ScanResult(
        skipped=[
            SkippedDuplicate(Path(name(s.path)), Path(name(s.same_as))) for s in skipped
        ],
        files=[Path(name(path)) for path in paths],
    )
    if period is not None:
        result.outside = OutsidePeriod(period)
    log_line_filter = LogLineFilter(rules)
    joiner = EntryJoiner(rules.entry_start)
    for path in paths:
        end = EndOfFile()
        held: ShownLogEntry | None = None
        for item in joiner.join(_read(path, name(path))):
            if isinstance(item, IncompleteInput):
                result.incomplete.append(item)
                continue
            before = result.log_lines_read
            result.log_lines_read += len(item.lines)
            result.log_entries_read += 1
            steps = result.log_lines_read // PROGRESS_STEP
            if progress is not None and steps > before // PROGRESS_STEP:
                progress(steps * PROGRESS_STEP)
            decision = log_line_filter.decide_entry(item.lines)
            end.see(decision.timestamp.time, log_request=decision.log_request)
            if held is not None:
                _keep(result, held)
            held = ShownLogEntry(item, decision)
        if held is not None:
            if end.lacks_end():
                decision = log_line_filter.lacking_end(held.decision, MISSING)
                held = ShownLogEntry(held.entry, decision)
            _keep(result, held)
    if progress is not None:
        progress(result.log_lines_read)
    return result


def _keep(result: ScanResult, item: ShownLogEntry) -> None:
    """Put a decided log entry in its group, or count it outside the period."""
    decision = item.decision
    lacks_end = any(m.source == "missing_end_of_file" for m in decision.matches)
    outside = result.outside
    if outside is not None and not lacks_end and _is_outside(decision, outside.period):
        _count_outside(outside, decision)
    elif decision.shown:
        result.groups[group_of(decision)].append(item)
        result.shown.append(item)


def group_of(decision: Decision) -> Group:
    """Return the first group a shown log entry belongs to.

    Args:
        decision: The decision for a shown log entry.

    Returns:
        Critical findings first, then static findings, then findings, then
        log entries that only ``show_log_levels`` selected.
    """
    sources = {match.source for match in decision.matches}
    if decision.critical:
        return Group.CRITICAL_FINDINGS
    if sources & STATIC_RULE_SOURCES:
        return Group.STATIC_FINDINGS
    if "show" in sources and not decision.ignored:
        return Group.FINDINGS
    return Group.SHOW_LOG_LEVELS


def _is_outside(decision: Decision, period: TimePeriod) -> bool:
    """Tell whether a log entry has a readable timestamp outside the period."""
    moment = decision.timestamp.time
    return moment is not None and not period.contains(moment.time())


def _count_outside(outside: OutsidePeriod, decision: Decision) -> None:
    """Count a log entry outside the time period by what it would have been."""
    group = group_of(decision) if decision.shown else None
    if group is Group.CRITICAL_FINDINGS:
        outside.critical_findings += 1
    elif group is Group.STATIC_FINDINGS:
        outside.static_findings += 1
    else:
        outside.other_log_entries += 1


def _read(path: Path, name: str) -> Iterable[LogLine | IncompleteInput]:
    """Read one file; a file that cannot be read is incomplete input."""
    last = 0
    try:
        for item in read_log_lines(path, name):
            if isinstance(item, LogLine):
                last = item.line_no
            yield item
    except OSError as error:
        yield IncompleteInput(
            name,
            last,
            f"the file could not be read: {error.strerror}; log lines after "
            f"line {last} could not be read",
        )
