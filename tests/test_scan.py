import gzip
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.io import LogLine
from logiosa.rules import load_filtering_rules
from logiosa.scan import scan_files

runner = CliRunner()

RULES = """\
must_show:
  case_sensitive: true
  keywords: [TimeOut]
show:
  keywords: [timeout]
ignore:
  case_sensitive: true
  keywords: [bramble]
accepted_log_levels: [DEBUG, INFO, WARN, ERROR]
show_log_levels: [WARN]
static_rules:
  missing_log_level: {critical: true}
  invalid_log_level: {critical: true}
  embedded_log_level: {critical: false}
  invalid_timestamp: {critical: true}
  interrupted_log_line: {critical: true}
  missing_end_of_file: {critical: true}
  long_log_entry: {critical: true}
"""

LOG_FORMAT = """\
effective_level:
  after: ": "
  brackets: "[]"
timestamp:
  word: 1
# Every log line is a log entry of its own.
entry_start:
  pattern: '^'

# Recognises the log request. Change only if the log format changes.
end_of_file_keywords:
  case_sensitive: true
  keywords: [fetched]
"""

LOG = """\
2026-01-01T08:00:01 quillon: [INFO] ready
2026-01-01T08:00:02 quillon: [INFO] TimeOut in bramble
2026-01-01T08:00:03 quillon: [INFO] retry after error
2026-01-01T08:00:04 quillon: [DEBUG] timeout
2026-01-01T08:00:05 quillon: [WARN] disk at 91 %
2026-01-01T08:00:06 quillon: [NOTICE] ready
2026-01-01T08:00:07 quillon: [DEBUG] timeout in bramble
2026-01-01T08:00:08 quillon: [INFO] logs fetched
"""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "filtering_rules.yaml").write_text(RULES, encoding="utf-8")
    (tmp_path / "log_format.yaml").write_text(LOG_FORMAT, encoding="utf-8")
    (tmp_path / "a.log").write_text(LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _scan(*args: str) -> list[str]:
    result = runner.invoke(app, ["scan", *args])
    assert result.exit_code == 0, result.output
    return result.output.splitlines()


def test_writes_the_groups_in_order_with_matches_and_conflicts(folder: Path) -> None:
    lines = _scan("a.log")

    assert lines == [
        "Warnings (1)",
        "  show: case_sensitive is missing; the list is case-sensitive",
        "",
        "Critical findings (2 flagged log entries, 2 matches)",
        "  a.log:2  2026-01-01T08:00:02 quillon: [INFO] TimeOut in bramble",
        "    matched: must_show TimeOut",
        "    matches: 1",
        "    conflict: ignore bramble",
        "  a.log:6  2026-01-01T08:00:06 quillon: [NOTICE] ready",
        "    matched: invalid_log_level NOTICE",
        "    matches: 1",
        "",
        "Static findings (1 flagged log entry, 1 match)",
        "  a.log:3  2026-01-01T08:00:03 quillon: [INFO] retry after error",
        "    matched: embedded_log_level error",
        "    matches: 1",
        "",
        "Findings (1 flagged log entry, 1 match)",
        "  a.log:4  2026-01-01T08:00:04 quillon: [DEBUG] timeout",
        "    matched: show timeout",
        "    matches: 1",
        "",
        "Selected by show_log_levels (1 flagged log entry, 1 match)",
        "  a.log:5  2026-01-01T08:00:05 quillon: [WARN] disk at 91 %",
        "    matched: show_log_levels WARN",
        "    matches: 1",
        "",
        "Read 8 log lines in 8 log entries from 1 file: "
        "Critical findings: 2 flagged log entries, 2 matches; "
        "Static findings: 1 flagged log entry, 1 match; "
        "Findings: 1 flagged log entry, 1 match; "
        "Selected by show_log_levels: 1 flagged log entry, 1 match.",
    ]


def test_empty_groups_are_written_as_none(folder: Path) -> None:
    (folder / "a.log").write_text(
        "2026-01-01T23:59:01 quillon: [INFO] ready\n", encoding="utf-8"
    )

    lines = _scan("a.log")

    assert lines[3:5] == [
        "Critical findings (0 flagged log entries, 0 matches)",
        "  none",
    ]


def test_incomplete_input_comes_before_everything_else(folder: Path) -> None:
    data = gzip.compress(LOG.encode("utf-8"))
    (folder / "b.log.gz").write_bytes(data[: len(data) // 2])

    lines = _scan("a.log", "b.log.gz")

    assert lines[0] == "Incomplete input (1)"
    assert lines[1].startswith("  b.log.gz:")
    assert lines[3] == "Warnings (1)"
    assert lines[-1].startswith("Read ")
    assert "1 file with incomplete input" in lines[-1]


def test_skipped_files_are_listed_after_the_warnings(folder: Path) -> None:
    (folder / "copy.log").write_text(LOG, encoding="utf-8")

    lines = _scan("a.log", "copy.log")

    assert lines[3:5] == ["Skipped files (1)", "  copy.log is the same as a.log"]


def test_rules_option_names_another_file(
    folder: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    other = tmp_path_factory.mktemp("other")
    rules = other / "my_rules.yaml"
    rules.write_text(
        RULES.replace("show_log_levels: [WARN]", "show_log_levels: []"),
        encoding="utf-8",
    )
    (other / "log_format.yaml").write_text(LOG_FORMAT, encoding="utf-8")
    (folder / "filtering_rules.yaml").unlink()
    (folder / "log_format.yaml").unlink()

    lines = _scan("a.log", "--rules", str(rules))

    assert "Selected by show_log_levels (0 flagged log entries, 0 matches)" in lines
    assert (other / "static_rules.yaml").is_file()


def test_missing_log_format_file_stops_and_says_where_it_looked(
    folder: Path,
) -> None:
    (folder / "log_format.yaml").unlink()

    result = runner.invoke(app, ["scan", "a.log"])

    assert result.exit_code == 2
    assert str(folder / "log_format.yaml") in result.output
    assert "cannot be read" in result.output


def test_missing_rules_file_stops_and_says_where_it_looked(folder: Path) -> None:
    (folder / "filtering_rules.yaml").unlink()

    result = runner.invoke(app, ["scan", "a.log"])

    assert result.exit_code == 2
    assert str(folder / "filtering_rules.yaml") in result.output
    assert "cannot be read" in result.output


def test_mistake_in_the_rules_file_stops(folder: Path) -> None:
    (folder / "filtering_rules.yaml").write_text(
        RULES.replace("ignore:", "ignroe:"), encoding="utf-8"
    )

    result = runner.invoke(app, ["scan", "a.log"])

    assert result.exit_code == 2
    assert "ignroe: unknown name" in result.output


def test_missing_input_stops(folder: Path) -> None:
    result = runner.invoke(app, ["scan", "nothing.log"])

    assert result.exit_code == 2
    assert "nothing.log" in result.output


def test_writes_static_rules_yaml_next_to_filtering_rules(folder: Path) -> None:
    _scan("a.log")

    text = (folder / "static_rules.yaml").read_text(encoding="utf-8")
    summary = yaml.safe_load(text)["static_rules"]

    assert text.startswith("# Written by logiosa on every run.")
    assert "Changing this file has no effect." in text.splitlines()[0]
    assert list(summary) == [
        "missing_log_level",
        "invalid_log_level",
        "embedded_log_level",
        "invalid_timestamp",
        "interrupted_log_line",
        "missing_end_of_file",
        "long_log_entry",
        "incomplete_input",
    ]
    assert summary["embedded_log_level"]["critical"] is False
    assert summary["incomplete_input"]["shown"] == "always, before everything else"


def test_static_rules_yaml_is_rewritten_on_every_run(folder: Path) -> None:
    (folder / "static_rules.yaml").write_text("changed by hand\n", encoding="utf-8")

    _scan("a.log")

    assert "changed by hand" not in (folder / "static_rules.yaml").read_text(
        encoding="utf-8"
    )


def test_static_rules_yaml_that_cannot_be_written_gives_a_warning(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> Path:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("logiosa.static_rules.write_static_rules", refuse)

    lines = _scan("a.log")

    assert "  static_rules.yaml could not be written: Permission denied" in lines


def test_file_that_fails_while_read_is_incomplete_input(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_after_one(path: Path, source: str) -> Iterator[LogLine]:
        yield LogLine("2026-01-01T08:00:01 quillon: [WARN] ready", source, 1)
        raise OSError(5, "Input/output error")

    monkeypatch.setattr("logiosa.scan.read_log_lines", fail_after_one)

    lines = _scan("a.log")

    assert lines[:2] == [
        "Incomplete input (1)",
        "  a.log:1  the file could not be read: Input/output error; log lines "
        "after line 1 could not be read",
    ]


# The time period


def test_time_period_reads_only_the_log_lines_inside_it(folder: Path) -> None:
    lines = _scan("a.log", "--from", "08:00:03", "--to", "08:00:05")

    shown = [line for line in lines if line.startswith("  a.log:")]
    assert [line.split()[0] for line in shown] == ["a.log:3", "a.log:4", "a.log:5"]
    assert lines[-2:] == [
        "Read 8 log lines in 8 log entries from 1 file: "
        "Critical findings: 0 flagged log entries, 0 matches; "
        "Static findings: 1 flagged log entry, 1 match; "
        "Findings: 1 flagged log entry, 1 match; "
        "Selected by show_log_levels: 1 flagged log entry, 1 match.",
        "Outside the time period --from 08:00:03 --to 08:00:05: 2 critical "
        "findings, 0 static findings, 3 other log entries.",
    ]


def test_without_a_time_period_nothing_is_outside(folder: Path) -> None:
    lines = _scan("a.log")

    assert not any(line.startswith("Outside the time period") for line in lines)


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (["--from", "8.00"], "--from 8.00: is not a clock time; write it as 08:00"),
        (["--to", "25:00"], "--to 25:00: there is no such time of day"),
        (["--from", "10:00", "--to", "09:00"], "--from 10:00 is later than --to"),
    ],
)
def test_time_period_that_cannot_be_used_stops(
    folder: Path, args: list[str], problem: str
) -> None:
    result = runner.invoke(app, ["scan", "a.log", *args])

    assert result.exit_code == 2
    assert problem in result.output


# A log file that lacks its end


def test_log_file_that_lacks_its_end_is_found_on_its_last_log_line(
    folder: Path,
) -> None:
    (folder / "a.log").write_text(
        LOG.replace("logs fetched", "ready"), encoding="utf-8"
    )

    lines = _scan("a.log")

    last = lines.index("  a.log:8  2026-01-01T08:00:08 quillon: [INFO] ready")
    assert lines[last + 1] == (
        "    matched: missing_end_of_file no log request and before 23:55"
    )
    assert (
        lines.index("Critical findings (3 flagged log entries, 3 matches)")
        < last
        < lines.index("Static findings (1 flagged log entry, 1 match)")
    )


def test_log_file_that_lacks_its_end_is_shown_whatever_the_time_period(
    folder: Path,
) -> None:
    (folder / "a.log").write_text(
        LOG.replace("logs fetched", "ready"), encoding="utf-8"
    )

    lines = _scan("a.log", "--to", "08:00:01")

    assert "  a.log:8  2026-01-01T08:00:08 quillon: [INFO] ready" in lines
    assert lines[-1].endswith(
        ": 2 critical findings, 1 static finding, 3 other log entries."
    )


def test_progress_is_reported_and_copies_are_shown_by_their_names(
    folder: Path,
) -> None:
    copy = folder / "copy-17"
    copy.write_bytes((folder / "a.log").read_bytes() * 1500)
    rules = load_filtering_rules(folder / "filtering_rules.yaml").rules
    seen: list[int] = []

    result = scan_files([copy], rules, names={copy: "a.log"}, progress=seen.append)

    assert seen == [10_000, 12_000]
    assert result.files == [Path("a.log")]
    assert {item.entry.source for item in result.shown} == {"a.log"}
