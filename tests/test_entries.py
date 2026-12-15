"""Log entries that span several log lines, such as a stack trace.

A log entry begins with a log line that matches ``entry_start`` in
log_format.yaml; every other log line belongs to the log entry before it.
The test log files in ``tests/fixtures/entries`` are invented and have the
same form as the log files the tool is made for: a timestamp with
microseconds, a device name, a process and an effective log level.

The tests were written before the behaviour was built. Each one that
needs behaviour not built yet is marked as an expected failure; the mark is
removed when the behaviour is built and the test passes.
"""

import re
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.entries import EntryJoiner, LogEntry
from logiosa.io import IncompleteInput, LogLine
from logiosa.rules import EntryStartRule

FIXTURES = Path(__file__).parent / "fixtures" / "entries"

NOT_BUILT = pytest.mark.xfail(
    reason="log entries over several log lines are not built yet", strict=True
)

HEADER = "2026-01-01T08:00:01.000000+0000 LANTERN-K7-000123 quillon: [INFO] job"
END = "2026-01-01T23:58:00.000000+0000 LANTERN-K7-000123 quillon: [INFO] logs fetched"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Return a folder with copies of the invented rule files and log files."""
    for path in FIXTURES.iterdir():
        shutil.copy(path, tmp_path / path.name)
    return tmp_path


def _scan(folder: Path, *args: str) -> str:
    """Run ``lo scan`` in the folder and return what the terminal shows."""
    result = CliRunner().invoke(
        app, ["scan", *args, "--rules", str(folder / "filtering_rules.yaml")]
    )
    assert result.exit_code == 0, result.output
    return result.output


def _entry(output: str, place: str) -> list[str]:
    """Return the lines the terminal shows for the log entry at ``place``.

    The block starts at the line that names the place, such as
    ``stack_traces.txt:2-5``, and ends before the next log entry, group or
    blank line.
    """
    lines = output.splitlines()
    starts = [i for i, line in enumerate(lines) if f"{place}  " in line]
    assert len(starts) == 1, f"{place} is shown {len(starts)} times:\n{output}"
    block = [lines[starts[0]]]
    for line in lines[starts[0] + 1 :]:
        if not line.strip() or re.match(r"^ {0,2}\S", line):
            break
        block.append(line)
    return block


def _write(folder: Path, name: str, text: str | bytes) -> Path:
    path = folder / name
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8", newline="")
    return path


# Joining log lines into log entries


def _lines(*texts: str) -> list[LogLine]:
    return [LogLine(text, "a.log", n) for n, text in enumerate(texts, start=1)]


def test_a_log_line_that_matches_entry_start_begins_a_log_entry() -> None:
    joiner = EntryJoiner(EntryStartRule(r"\d{4}-"))

    entries = list(joiner.join(_lines("2026-a", "  b", "  c", "2026-d")))

    assert [e.place for e in entries if isinstance(e, LogEntry)] == [
        "a.log:1-3",
        "a.log:4",
    ]
    first = entries[0]
    assert isinstance(first, LogEntry)
    assert first.text == "2026-a\n  b\n  c"


def test_entry_start_is_matched_at_the_start_of_the_log_line() -> None:
    joiner = EntryJoiner(EntryStartRule("2026"))

    entries = list(joiner.join(_lines("2026 a", "retry at 2026 b")))

    assert len(entries) == 1


def test_without_entry_start_every_log_line_is_a_log_entry() -> None:
    entries = list(EntryJoiner(None).join(_lines("a", "  b")))

    assert [e.place for e in entries if isinstance(e, LogEntry)] == [
        "a.log:1",
        "a.log:2",
    ]


def test_incomplete_input_comes_after_the_log_entry_before_it() -> None:
    incomplete = IncompleteInput("a.log", 2, "the gzip data ends early")
    items: list[LogLine | IncompleteInput] = [*_lines("2026-a", "  b"), incomplete]

    joined = list(EntryJoiner(EntryStartRule(r"\d{4}-")).join(items))

    assert len(joined) == 2
    assert isinstance(joined[0], LogEntry)
    assert joined[0].place == "a.log:1-2"
    assert joined[1] is incomplete


# Where a log entry begins and ends


def test_stack_trace_is_one_log_entry_shown_with_all_its_log_lines(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    block = _entry(output, "stack_traces.txt:2-5")
    assert "[ERROR] spool failed" in block[0]
    assert any("at quillon.Spool.rotate(Spool.java:42)" in line for line in block)
    assert any("Caused by: quillon.SlotStalled" in line for line in block)
    for line_no in (3, 4, 5):
        assert f"stack_traces.txt:{line_no}  " not in output


def test_summary_states_log_lines_and_log_entries(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "Read 14 log lines in 7 log entries from 1 file" in output


def test_continuation_lines_are_not_checked_for_log_level_or_timestamp(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "invalid_timestamp" not in output
    assert "missing_log_level" not in output


def test_log_lines_before_the_first_log_entry_form_one_of_their_own(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "cut_first_line.txt"))

    block = _entry(output, "cut_first_line.txt:1")
    assert "overheated, retrying spool" in block[0]
    assert any("invalid_timestamp" in line for line in block)
    assert "Read 4 log lines in 3 log entries from 1 file" in output


# Matching in the whole log entry


def test_keyword_in_a_continuation_line_lifts_the_log_entry(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    findings = output[output.index("Findings (") :]
    block = _entry(findings, "stack_traces.txt:2-5")
    assert any("show timeout" in line for line in block)


@NOT_BUILT
def test_every_occurrence_of_a_keyword_is_counted_as_a_match(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    block = _entry(output, "stack_traces.txt:6-8")
    assert any("must_show overheated" in line for line in block)
    # Three times overheated, and the effective log level WARN.
    assert any("matches: 4" in line for line in block)


@NOT_BUILT
def test_embedded_log_level_is_found_in_continuation_lines(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    block = _entry(output, "stack_traces.txt:12-13")
    assert any("embedded_log_level ERROR" in line for line in block)
    assert any("embedded_log_level error" in line for line in block)
    assert any("matches: 2" in line for line in block)


def test_show_log_levels_selects_by_the_first_log_line(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    selected = output[output.index("Selected by show_log_levels") :]
    block = _entry(selected, "stack_traces.txt:9-10")
    assert any("sensor 4 drifting" in line for line in block)


def test_ignore_on_the_first_log_line_hides_a_log_entry_without_other_matches(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "stack_traces.txt:11" not in output


# The time period


def test_log_entry_outside_the_time_period_is_left_out_whole(folder: Path) -> None:
    output = _scan(folder, str(folder / "period.txt"), "--to", "08:59:58")

    assert "Caused by" not in output
    assert "at quillon.Spool.rotate" not in output


def test_log_entry_inside_the_time_period_is_read_whole(folder: Path) -> None:
    output = _scan(folder, str(folder / "period.txt"), "--from", "08:59:59")

    block = _entry(output, "period.txt:2-4")
    assert any("Caused by: quillon.SlotStalled" in line for line in block)


# Damaged log lines and the end of the log file


def test_last_log_line_without_line_ending_is_found_in_its_log_entry(
    folder: Path,
) -> None:
    text = f"{HEADER} started\n    step 1\n{END}\n    step 2"
    path = _write(folder, "no_line_ending.txt", text.encode())

    output = _scan(folder, str(path))

    block = _entry(output, "no_line_ending.txt:3-4")
    assert any("interrupted_log_line" in line for line in block)


def test_end_of_log_keyword_in_a_continuation_line_counts(folder: Path) -> None:
    # The last log entry begins at 13:40, long before 23:55, so only the
    # keyword on its last continuation line shows that the log file is whole.
    output = _scan(folder, str(folder / "end_in_trace.txt"))

    assert "missing_end_of_file" not in output


def test_missing_end_of_file_is_found_on_the_last_log_entry(folder: Path) -> None:
    # The log request at 13:10 came long before the last log entry at 13:40.
    output = _scan(folder, str(folder / "missing_end.txt"))

    block = _entry(output, "missing_end.txt:31-61")
    assert any("missing_end_of_file" in line for line in block)


def test_interrupted_continuation_line_deep_in_a_log_entry_is_found(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "missing_end.txt"))

    block = _entry(output, "missing_end.txt:31-61")
    assert any("interrupted_log_line" in line for line in block)
    assert "missing_end.txt:44  " not in output


# A log entry that is too long (long_entries.txt)
#
# Line 2-201 is a log entry of exactly 200 log lines, line 202-402 one of
# 201 log lines whose first log line ignore matches, and line 404-853 one
# of 450 log lines with overheated on its last log line.


def test_log_entry_of_exactly_the_limit_is_not_flagged(folder: Path) -> None:
    output = _scan(folder, str(folder / "long_entries.txt"))

    block = _entry(output, "long_entries.txt:2-201")
    assert not any("long_log_entry" in line for line in block)
    assert any("show timeout" in line for line in block)


@NOT_BUILT
def test_log_entry_one_log_line_over_the_limit_is_a_critical_finding(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "long_entries.txt"))

    critical = output[: output.index("Static findings")]
    block = _entry(critical, "long_entries.txt:202-402")
    assert any("long_log_entry" in line for line in block)
    assert any("conflict: ignore heartbeat" in line for line in block)


@NOT_BUILT
def test_keyword_on_the_last_of_450_log_lines_is_found(folder: Path) -> None:
    output = _scan(folder, str(folder / "long_entries.txt"))

    block = _entry(output, "long_entries.txt:404-853")
    assert any("must_show overheated" in line for line in block)
    assert any("long_log_entry" in line for line in block)
    assert any("coil overheated" in line for line in block)


def test_long_log_entries_are_counted_as_log_entries(folder: Path) -> None:
    output = _scan(folder, str(folder / "long_entries.txt"))

    assert "Read 854 log lines in 6 log entries from 1 file" in output


def _long_log_entry_rule(folder: Path, setting: str) -> None:
    """Set the static rule long_log_entry in filtering_rules.yaml."""
    rules = folder / "filtering_rules.yaml"
    lines = [
        line
        for line in rules.read_text(encoding="utf-8").splitlines()
        if "long_log_entry" not in line
    ]
    lines.append(f"  long_log_entry: {setting}")
    rules.write_text("\n".join(lines) + "\n", encoding="utf-8")


@NOT_BUILT
def test_limit_is_read_from_filtering_rules_yaml(folder: Path) -> None:
    _long_log_entry_rule(folder, "{critical: true, max_lines: 450}")

    output = _scan(folder, str(folder / "long_entries.txt"))

    block = _entry(output, "long_entries.txt:404-853")
    assert any("must_show overheated" in line for line in block)
    assert not any("long_log_entry" in line for line in block)


@NOT_BUILT
def test_missing_limit_means_200(folder: Path) -> None:
    _long_log_entry_rule(folder, "{critical: true}")

    output = _scan(folder, str(folder / "long_entries.txt"))

    at_limit = _entry(output, "long_entries.txt:2-201")
    over_limit = _entry(output, "long_entries.txt:202-402")
    assert not any("long_log_entry" in line for line in at_limit)
    assert any("long_log_entry" in line for line in over_limit)


# A log format changed mid-file (format_change.txt)
#
# Line 1-101 are 101 log entries; from line 102 the timestamp has moved to
# the end of the log line, so line 101-401 become one log entry of 301 log
# lines.


@NOT_BUILT
def test_changed_log_format_mid_file_is_found_as_a_long_log_entry(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "format_change.txt"))

    critical = output[: output.index("Static findings")]
    block = _entry(critical, "format_change.txt:101-401")
    assert any("long_log_entry" in line for line in block)
    assert any("must_show overheated" in line for line in block)
    assert "Read 402 log lines in 102 log entries from 1 file" in output


# Many log entries (many_entries.txt)
#
# 120 log entries, 30 seconds apart from 08:00:00, and the log request at
# 09:00:00. Every tenth, from job 000, is an ERROR stack trace with timeout
# twice; every tenth, from job 005, is WARN; the rest are INFO.


@NOT_BUILT
def test_flagged_log_entries_and_matches_are_counted(folder: Path) -> None:
    output = _scan(folder, str(folder / "many_entries.txt"))

    assert "Read 289 log lines in 121 log entries from 1 file" in output
    assert "Findings: 12 flagged log entries, 24 matches" in output
    assert "Selected by show_log_levels: 12 flagged log entries, 12 matches" in output


@NOT_BUILT
def test_time_period_reads_whole_log_entries_among_many(folder: Path) -> None:
    # 08:15:00 to 08:29:59 holds job 030 to job 059.
    output = _scan(
        folder, str(folder / "many_entries.txt"), "--from", "08:15", "--to", "08:29"
    )

    assert "Findings: 3 flagged log entries, 6 matches" in output
    assert "Selected by show_log_levels: 3 flagged log entries, 3 matches" in output
    assert "job 029" not in output
    assert "job 060" not in output
    block = _entry(output, "many_entries.txt:121-125")
    assert any("Caused by: quillon.SlotStalled" in line for line in block)


# The HTML report


def test_html_report_shows_every_log_line_of_a_log_entry(folder: Path) -> None:
    report = folder / "report.html"
    _scan(folder, str(folder / "stack_traces.txt"), "--html", str(report))

    page = report.read_text(encoding="utf-8")
    assert "stack_traces.txt:2-5" in page
    assert "at quillon.Main.run(Main.java:7)" in page
    assert "Caused by: quillon.SlotStalled" in page
