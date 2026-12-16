import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.html_report import ReportHeader, render_html
from logiosa.rules import CriticalFlags
from logiosa.scan import ScanResult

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
end_of_file_keywords:
  case_sensitive: true
  keywords: [fetched]
"""

SCRIPT_LINE = "2026-01-01T08:00:08 quillon: [WARN] timeout <script>x()</script> error"

LOG = f"""\
2026-01-01T08:00:01 quillon: [INFO] ready
2026-01-01T08:00:02 quillon: [INFO] TimeOut in bramble
2026-01-01T08:00:03 quillon: [INFO] retry after error
2026-01-01T08:00:04 quillon: [DEBUG] timeout
2026-01-01T08:00:05 quillon: [WARN] disk at 91 %
2026-01-01T08:00:06 quillon: [NOTICE] ready
2026-01-01T08:00:07 quillon: [DEBUG] timeout in bramble
{SCRIPT_LINE}
2026-01-01T08:00:09 quillon: [DEBUG] TimeOut, timeout in bramble
2026-01-01T08:00:10 quillon: [INFO] logs fetched
"""

SUMMARY = (
    "Read 10 log lines in 10 log entries from 1 file: "
    "Critical findings: 3 flagged log entries, 4 matches; "
    "Static findings: 2 flagged log entries, 4 matches; "
    "Findings: 1 flagged log entry, 1 match; "
    "Selected by show_log_levels: 1 flagged log entry, 1 match."
)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "filtering_rules.yaml").write_text(RULES, encoding="utf-8")
    (tmp_path / "log_format.yaml").write_text(LOG_FORMAT, encoding="utf-8")
    (tmp_path / "a.log").write_text(LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _report(folder: Path, *args: str) -> str:
    result = runner.invoke(
        app, ["scan", str(folder / "a.log"), "--html", "report.html", *args]
    )
    assert result.exit_code == 0, result.output
    return (folder / "report.html").read_text(encoding="utf-8")


def _section(page: str, title: str) -> str:
    """Return the part of the report from one group heading to the next."""
    start = page.index(f"<h2>{title}")
    ends = [page.find(f"<h2>{name}", start + 1) for name in _GROUP_TITLES]
    return page[start : min([end for end in ends if end > 0] + [len(page)])]


_GROUP_TITLES = (
    "Critical findings",
    "Static findings",
    "Findings",
    "Selected by show_log_levels",
    "Summary",
)


# The file


def test_report_is_one_file_that_fetches_nothing(folder: Path) -> None:
    page = _report(folder)

    assert page.startswith("<!DOCTYPE html>")
    assert "http" not in page
    assert "<link" not in page
    assert " src=" not in page


def test_log_line_text_is_never_read_as_html(folder: Path) -> None:
    page = _report(folder)

    assert "&lt;script&gt;x()&lt;/script&gt;" in page
    assert "<script>x()" not in page


def test_existing_report_is_replaced(folder: Path) -> None:
    (folder / "report.html").write_text("old", encoding="utf-8")

    assert _report(folder).startswith("<!DOCTYPE html>")


# The content, in the order of the terminal output


def test_report_holds_the_sections_in_the_order_of_the_terminal(folder: Path) -> None:
    page = _report(folder)

    titles = [
        "<h1>Logiosa report</h1>",
        "<h2>Warnings (1)</h2>",
        '<h2>Critical findings <span class="count">3</span>'
        '<span class="matches">4 matches</span>',
        '<h2>Static findings <span class="count">2</span>'
        '<span class="matches">4 matches</span>',
        '<h2>Findings <span class="count">2</span>'
        '<span class="matches">4 matches</span>',
        '<h2>Selected by show_log_levels <span class="count">2</span>'
        '<span class="matches">4 matches</span>',
        "<h2>Summary</h2>",
    ]
    positions = [page.index(title) for title in titles]
    assert positions == sorted(positions)
    assert f"<p>{SUMMARY}</p>" in page


def test_incomplete_input_and_skipped_files_come_before_the_groups(
    folder: Path,
) -> None:
    (folder / "b.log").write_bytes((folder / "a.log").read_bytes())
    (folder / "c.log.gz").write_bytes(b"\x1f\x8b\x08\x00broken")
    result = runner.invoke(
        app, ["scan", "a.log", "b.log", "c.log.gz", "--html", "report.html"]
    )
    assert result.exit_code == 0, result.output
    page = (folder / "report.html").read_text(encoding="utf-8")

    titles = [
        "<h2>Incomplete input (1)</h2>",
        "<h2>Warnings (1)</h2>",
        "<h2>Skipped files (1)</h2>",
        "<h2>Critical findings",
    ]
    positions = [page.index(title) for title in titles]
    assert positions == sorted(positions)


def test_empty_group_is_written_as_none() -> None:
    page = render_html(ScanResult(), [], _flags(), ReportHeader(datetime.now(UTC), ()))

    assert page.count('<p class="none">none</p>') == 4


# Headings and colours


def test_log_line_stands_under_every_heading_it_matches_across_groups(
    folder: Path,
) -> None:
    page = _report(folder)
    shown = SCRIPT_LINE.split("<")[0]

    assert "embedded_log_level: error (2 log entries, 2 matches)" in _section(
        page, "Static findings"
    )
    assert "show: timeout (2 log entries, 2 matches)" in _section(page, "Findings")
    assert "show_log_levels: WARN (2 log entries, 2 matches)" in _section(
        page, "Selected by show_log_levels"
    )
    entry = 'a.log:8"><span class="fold"></span><div class="entry-lines">'
    assert page.count(f'{entry}<div class="line" data-line="8">{shown[:20]}') == 3


def test_show_keyword_that_ignore_cancels_gets_no_heading(folder: Path) -> None:
    page = _report(folder)

    assert "must_show: TimeOut (2 log entries, 2 matches)" in _section(
        page, "Critical findings"
    )
    assert 'a.log:9"' in _section(page, "Critical findings")
    assert 'a.log:9"' not in _section(page, "Findings")


def test_what_matched_is_coloured_and_ignore_is_struck_through(folder: Path) -> None:
    page = _report(folder)

    assert '<mark class="must-show" title="must_show: TimeOut">TimeOut</mark>' in page
    assert '<mark class="ignore" title="ignore: bramble">bramble</mark>' in page
    assert '<mark class="static" title="invalid_log_level: NOTICE">[NOTICE]</mark>' in (
        page
    )


def test_summary_says_each_log_entry_is_counted_once(folder: Path) -> None:
    page = _report(folder)

    assert "counts each log entry once" in _section(page, "Summary")


# The header


def test_header_names_the_run_the_log_files_and_the_rule_files(folder: Path) -> None:
    page = _report(folder)

    assert "UTC, logiosa " in page
    assert "<dt>Log files</dt><dd>a.log</dd>" in page
    assert str(folder / "filtering_rules.yaml") in page
    assert str(folder / "log_format.yaml") in page
    assert "<dt>Time period</dt>" not in page


def test_header_names_the_time_period_only_when_given(folder: Path) -> None:
    page = _report(folder, "--from", "08:00")

    assert "<dt>Time period</dt><dd>--from 08:00</dd>" in page


def _run_line(page: str) -> str:
    header = page[page.index('<details id="run">') :]
    return header[: header.index("</summary>")]


def test_header_shows_one_line_and_folds_the_details(folder: Path) -> None:
    page = _report(folder)
    line = _run_line(page)

    assert '<details id="run"><summary>' in page
    assert re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC · a\.log · whole day", line)
    assert "<dt>" not in line
    assert "filtering_rules.yaml" not in line
    details = page[page.index("</summary>", page.index('<details id="run">')) :]
    details = details[: details.index("</details>")]
    assert "UTC, logiosa " in details
    assert str(folder / "filtering_rules.yaml") in details
    assert '<p class="legend">Colours:' in details


def test_header_line_names_the_time_period(folder: Path) -> None:
    page = _report(folder, "--from", "08:00", "--to", "09:30")

    assert " · a.log · --from 08:00 --to 09:30<" in _run_line(page)


# The terminal


def test_terminal_shows_only_warnings_summary_and_where_the_report_is(
    folder: Path,
) -> None:
    result = runner.invoke(app, ["scan", "a.log", "--html", "report.html"])

    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "Warnings (1)",
        "  show: case_sensitive is missing; the list is case-sensitive",
        "",
        SUMMARY,
        f"Report written to {folder / 'report.html'}",
    ]


def test_terminal_shows_the_count_outside_the_time_period(folder: Path) -> None:
    result = runner.invoke(
        app, ["scan", "a.log", "--to", "08:00:05", "--html", "report.html"]
    )

    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[-2].startswith("Outside the time period --to")


def test_report_that_cannot_be_written_stops_with_its_full_path(folder: Path) -> None:
    target = folder / "missing" / "report.html"

    result = runner.invoke(app, ["scan", "a.log", "--html", str(target)])

    assert result.exit_code == 2
    assert f"the report could not be written to {target}" in result.output


def _flags() -> CriticalFlags:
    return CriticalFlags(
        missing_log_level=True,
        invalid_log_level=True,
        embedded_log_level=True,
        invalid_timestamp=True,
        interrupted_log_line=True,
        missing_end_of_file=True,
        long_log_entry=True,
    )


def test_every_group_can_be_folded_and_opens_folded(folder: Path) -> None:
    page = _report(folder)

    for css in ("critical", "static", "findings", "show-log-levels"):
        assert f'<details class="group {css}">' in page
    assert '<details class="group critical" open' not in page
    assert '<section class="group' not in page
    assert page.count("— hidden, click to show") == 4


def test_each_group_has_the_colour_of_its_matches(folder: Path) -> None:
    page = _report(folder)

    assert '<details class="group critical">' in page
    assert '<details class="group static">' in page
    assert '<details class="group findings">' in page
    assert '<details class="group show-log-levels">' in page
    assert '<div class="bar"><h1>Logiosa report</h1></div>' in page


# Line numbers of the log file, and the file name where the file changes


def test_each_log_line_shows_its_line_number_in_the_log_file(folder: Path) -> None:
    page = _report(folder)

    assert '<div class="line" data-line="2">2026-01-01T08:00:02 ' in page
    assert '<div class="line" data-line="9">2026-01-01T08:00:09 ' in page
    assert "match-count" not in page


def test_continuation_lines_show_their_own_line_numbers(folder: Path) -> None:
    (folder / "log_format.yaml").write_text(
        LOG_FORMAT.replace("pattern: '^'", "pattern: '\\d{4}-'"), encoding="utf-8"
    )
    (folder / "a.log").write_text(
        "2026-01-01T08:00:01 quillon: [INFO] ready\n"
        "2026-01-01T08:00:02 quillon: [INFO] TimeOut on slot 4\n"
        "    at quillon.Spool.rotate(Spool.java:42)\n"
        "    at quillon.Spool.run(Spool.java:7)\n"
        "2026-01-01T08:00:10 quillon: [INFO] logs fetched\n",
        encoding="utf-8",
    )

    page = _report(folder)

    assert '<div class="line" data-line="2">2026-01-01T08:00:02 ' in page
    assert '<div class="line plain" data-line="3">    at quillon.Spool.rotate' in page
    assert '<div class="line plain" data-line="4">    at quillon.Spool.run' in page


def test_file_name_stands_where_the_log_file_changes(folder: Path) -> None:
    (folder / "b.log").write_text(
        "2026-01-02T07:00:01 quillon: [INFO] TimeOut on slot 1\n"
        "2026-01-02T07:00:02 quillon: [INFO] TimeOut on slot 2\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["scan", "a.log", "b.log", "--html", "report.html"])
    assert result.exit_code == 0, result.output
    page = (folder / "report.html").read_text(encoding="utf-8")
    critical = _section(page, "Critical findings")
    heading = critical[critical.index("<h3>must_show: TimeOut") + 4 :]
    heading = heading[: heading.find("<h3>") if "<h3>" in heading else None]

    parts = heading.split('<div class="file-name">')[1:]

    assert [part.split("</div>")[0] for part in parts] == ["a.log", "b.log"]
    assert 'a.log:2"' in parts[0] and 'a.log:9"' in parts[0]
    assert 'b.log:1"' in parts[1] and 'b.log:2"' in parts[1]
    assert "a.log:" not in parts[1]


# A folded group lists its headings with their counts


def _summary(page: str, title: str) -> str:
    section = _section(page, title)
    return section[: section.index("</summary>")]


def test_folded_group_lists_every_heading_with_its_counts(folder: Path) -> None:
    page = _report(folder)
    summary = _summary(page, "Critical findings")

    items = [
        part.split("</li>")[0]
        for part in summary.split('<ul class="folded-headings">')[1].split("<li>")[1:]
    ]

    headings = [
        part.split("</h3>")[0]
        for part in _section(page, "Critical findings").split("<h3>")[1:]
    ]
    assert items == headings
    assert "must_show: TimeOut (2 log entries, 2 matches)" in items


def test_folded_list_is_shown_only_when_the_group_is_folded(folder: Path) -> None:
    page = _report(folder)

    assert ".folded-headings { display: none;" in page
    assert "details:not([open]) .folded-headings { display: block; }" in page


def test_group_without_log_entries_has_no_folded_list(folder: Path) -> None:
    page = _report(folder, "--from", "09:00")

    assert '<ul class="folded-headings">' not in _summary(page, "Findings")


def test_line_number_stands_left_in_its_column_with_a_gap(folder: Path) -> None:
    page = _report(folder)
    rule = page[page.index(".line::before {") :]
    rule = rule[: rule.index("}")]

    assert "text-align: left;" in rule
    assert "margin-right: 2ch;" in rule


def test_report_tells_lo_ui_which_groups_are_open(folder: Path) -> None:
    page = _report(folder)
    script = page[page.rindex("<script>") :]

    assert 'addEventListener("toggle"' in script
    assert "window.parent.postMessage({ logiosaOpenGroups:" in script
    assert "event.source !== window.parent" in script
