"""Log entries that span several log lines, such as a stack trace.

A log entry begins with a log line that matches ``entry_start`` in
log_format.yaml; every other log line belongs to the log entry before it.
The test log files in ``tests/fixtures/entries`` are invented and have the
same form as the log files the tool is made for: a timestamp with
microseconds, a device name, a process and an effective log level.

These tests describe the proposed behaviour before it is built. Each one
that needs log entries is marked as an expected failure; the mark is
removed when the behaviour is built and the test passes.
"""

import re
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logiosa.cli import app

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


# Where a log entry begins and ends


@NOT_BUILT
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


@NOT_BUILT
def test_summary_states_log_lines_and_log_entries(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "Read 14 log lines in 7 log entries from 1 file" in output


@NOT_BUILT
def test_continuation_lines_are_not_checked_for_log_level_or_timestamp(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "invalid_timestamp" not in output
    assert "missing_log_level" not in output


@NOT_BUILT
def test_log_lines_before_the_first_log_entry_form_one_of_their_own(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "cut_first_line.txt"))

    block = _entry(output, "cut_first_line.txt:1")
    assert "overheated, retrying spool" in block[0]
    assert any("invalid_timestamp" in line for line in block)
    assert "Read 4 log lines in 3 log entries from 1 file" in output


# Matching in the whole log entry


@NOT_BUILT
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


@NOT_BUILT
def test_show_log_levels_selects_by_the_first_log_line(folder: Path) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    selected = output[output.index("Selected by show_log_levels") :]
    block = _entry(selected, "stack_traces.txt:9-10")
    assert any("sensor 4 drifting" in line for line in block)


@NOT_BUILT
def test_ignore_on_the_first_log_line_hides_a_log_entry_without_other_matches(
    folder: Path,
) -> None:
    output = _scan(folder, str(folder / "stack_traces.txt"))

    assert "stack_traces.txt:11" not in output


# The time period


@NOT_BUILT
def test_log_entry_outside_the_time_period_is_left_out_whole(folder: Path) -> None:
    output = _scan(folder, str(folder / "period.txt"), "--to", "08:59:58")

    assert "Caused by" not in output
    assert "at quillon.Spool.rotate" not in output


@NOT_BUILT
def test_log_entry_inside_the_time_period_is_read_whole(folder: Path) -> None:
    output = _scan(folder, str(folder / "period.txt"), "--from", "08:59:59")

    block = _entry(output, "period.txt:2-4")
    assert any("Caused by: quillon.SlotStalled" in line for line in block)


# Damaged log lines and the end of the log file


@NOT_BUILT
def test_last_log_line_without_line_ending_is_found_in_its_log_entry(
    folder: Path,
) -> None:
    text = f"{HEADER} started\n    step 1\n{END}\n    step 2"
    path = _write(folder, "no_line_ending.txt", text.encode())

    output = _scan(folder, str(path))

    block = _entry(output, "no_line_ending.txt:3-4")
    assert any("interrupted_log_line" in line for line in block)


@NOT_BUILT
def test_end_of_log_keyword_in_a_continuation_line_counts(folder: Path) -> None:
    late = END.replace("logs fetched", "upload done")
    path = _write(folder, "end.txt", f"{HEADER} started\n{late}\n    logs fetched\n")

    output = _scan(folder, str(path))

    assert "missing_end_of_file" not in output


# A log entry that is too long


def _long_entry(continuation_lines: int) -> str:
    lines = [f"{HEADER} dump"]
    lines += [f"    frame {n}" for n in range(continuation_lines)]
    return "\n".join([*lines, END]) + "\n"


@NOT_BUILT
def test_log_entry_longer_than_the_limit_is_a_critical_finding(folder: Path) -> None:
    path = _write(folder, "long.txt", _long_entry(200))

    output = _scan(folder, str(path))

    critical = output[: output.index("Static findings")]
    block = _entry(critical, "long.txt:1-201")
    assert any("long_log_entry" in line for line in block)


@NOT_BUILT
def test_log_entry_at_the_limit_is_not_flagged(folder: Path) -> None:
    path = _write(folder, "long.txt", _long_entry(199))

    output = _scan(folder, str(path))

    assert "long_log_entry" not in output


@NOT_BUILT
def test_changed_log_format_mid_file_is_found_as_a_long_log_entry(
    folder: Path,
) -> None:
    lines = [f"{HEADER} ready"]
    lines += [
        f"quillon INFO ready 2026-01-01T09:{n // 60:02}:{n % 60:02}" for n in range(250)
    ]
    path = _write(folder, "changed.txt", "\n".join([*lines, END]) + "\n")

    output = _scan(folder, str(path))

    block = _entry(output, "changed.txt:1-251")
    assert any("long_log_entry" in line for line in block)


# The HTML report


@NOT_BUILT
def test_html_report_shows_every_log_line_of_a_log_entry(folder: Path) -> None:
    report = folder / "report.html"
    _scan(folder, str(folder / "stack_traces.txt"), "--html", str(report))

    page = report.read_text(encoding="utf-8")
    assert "stack_traces.txt:2-5" in page
    assert "at quillon.Main.run(Main.java:7)" in page
    assert "Caused by: quillon.SlotStalled" in page
