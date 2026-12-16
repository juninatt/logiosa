"""Critical findings and static findings are always shown (D-015).

Every mechanism that selects or hides log lines gets a case here.
"""

import gzip
import io
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.filtering import LogLineFilter
from logiosa.html_report import ReportHeader, render_html
from logiosa.levels import LogLevelFinder
from logiosa.rules import (
    CriticalFlags,
    EffectiveLevelRule,
    FilteringRules,
    KeywordList,
    RulesError,
    TimestampRule,
    load_filtering_rules,
)
from logiosa.scan import ScanResult
from logiosa.ui import UiServer

_NOW = datetime(2026, 1, 1, tzinfo=UTC)

RULES = """\
must_show:
  case_sensitive: true
  keywords: [overheated]
show:
  case_sensitive: true
  keywords: []
ignore:
  case_sensitive: true
  keywords: []
accepted_log_levels: [DEBUG, INFO, WARN, ERROR]
show_log_levels: []
static_rules:
  missing_log_level: {critical: true}
  invalid_log_level: {critical: true}
  embedded_log_level: {critical: true}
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


def _write_rules(folder: Path, text: str, name: str = "filtering_rules.yaml") -> Path:
    """Write the filter lists, and log_format.yaml next to them."""
    (folder / "log_format.yaml").write_text(LOG_FORMAT, encoding="utf-8")
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


# Reading filtering_rules.yaml


@pytest.mark.parametrize(
    "broken",
    [
        RULES.replace("must_show:", "must_shwo:"),
        RULES.replace("must_show:", "Must_Show:"),
        RULES[RULES.index("show:\n") :],
    ],
    ids=["misspelled", "wrong letter case", "missing"],
)
def test_must_show_list_cannot_disappear_quietly(tmp_path: Path, broken: str) -> None:
    path = _write_rules(tmp_path, broken)

    with pytest.raises(RulesError, match="must_show: is missing"):
        load_filtering_rules(path)


@pytest.mark.parametrize(
    ("broken", "problem"),
    [
        (
            RULES.replace(
                "invalid_log_level: {critical: true}", "invalid_log_level: {}"
            ),
            None,
        ),
        (
            RULES.replace("invalid_log_level: {critical: true}", ""),
            None,
        ),
        (
            RULES.replace("{critical: true}", "{critcal: false}", 1),
            "critcal: unknown name",
        ),
        (
            RULES.replace("invalid_log_level:", "invalid_log_levle:"),
            "invalid_log_levle: unknown name",
        ),
    ],
    ids=["flag missing", "rule missing", "flag misspelled", "rule misspelled"],
)
def test_static_rule_cannot_become_less_critical_quietly(
    tmp_path: Path, broken: str, problem: str | None
) -> None:
    path = _write_rules(tmp_path, broken)

    if problem is None:
        loaded = load_filtering_rules(path)
        assert loaded.rules.critical.invalid_log_level is True
        assert any(
            "invalid_log_level: critical is missing" in w for w in loaded.warnings
        )
    else:
        with pytest.raises(RulesError, match=problem):
            load_filtering_rules(path)


# Finding the log level


_FINDER = LogLevelFinder(
    ("DEBUG", "INFO", "WARN", "ERROR"), EffectiveLevelRule(": ", "[", "]")
)


@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01 quillon: [NOTICE] bramble",
        "2026-01-01T08:00:01 quillon: [error] bramble",
        "2026-01-01T08:00:01 quillon: [ INFO] bramble",
        "2026-01-01T08:00:01 quillon: bramble [INFO]",
        "2026-01-01T08:00:01 quillon:[Info] bramble",
        "2026-01-01T08:00:01 quillon: [INFO bramble",
        "bramble",
        "",
    ],
)
def test_log_line_without_a_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_no_log_level


@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01 quillon: [INFO] ERROR",
        "2026-01-01T08:00:01 quillon: [INFO] eRRoR",
        "2026-01-01T08:00:01 quillon: [INFO] (Warn)",
        "2026-01-01T08:00:01 quillon: [DEBUG] [INFO]",
        "2026-01-01T08:00:01 debug-quillon: [INFO] bramble",
        "2026-01-01T08:00:01 quillon: [NOTICE] warn",
    ],
)
def test_embedded_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_embedded_log_level


@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01 quillon: INFO bramble",
        "2026-01-01T08:00:01 quillon: [INFO bramble",
        "2026-01-01T08:00:01 quillon: ERROR",
    ],
)
def test_broken_effective_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_no_log_level


# Deciding what is shown


_QUIET = CriticalFlags(
    missing_log_level=False,
    invalid_log_level=False,
    embedded_log_level=False,
    invalid_timestamp=False,
    interrupted_log_line=False,
    missing_end_of_file=False,
    long_log_entry=False,
)


def _filter(ignore: KeywordList) -> LogLineFilter:
    """A filter that hides as much as the filter lists allow."""
    return LogLineFilter(
        FilteringRules(
            must_show=KeywordList("must_show", ("TimeOut",), case_sensitive=True),
            show=KeywordList("show", (), case_sensitive=True),
            ignore=ignore,
            accepted_log_levels=("DEBUG", "INFO", "WARN", "ERROR"),
            show_log_levels=(),
            critical=_QUIET,
            effective_level=EffectiveLevelRule(": ", "[", "]"),
            timestamp=TimestampRule(1),
            end_of_file_keywords=KeywordList(
                "end_of_file_keywords", ("fetched",), case_sensitive=True
            ),
        )
    )


_IGNORE_ALL = [
    KeywordList("ignore", ("quillon",), case_sensitive=True),
    KeywordList("ignore", ("QUILLON",), case_sensitive=False),
    KeywordList("ignore", ("quil",), case_sensitive=True, match_part_of_words=True),
    # An all rule whose parts stand on every log line below.
    KeywordList(
        "ignore",
        (),
        case_sensitive=True,
        match_part_of_words=True,
        all_rules=((("quillon",), ("quil",)),),
    ),
]
_IGNORE_IDS = ["exact", "any case", "part", "all rule"]


@pytest.mark.parametrize("ignore", _IGNORE_ALL, ids=_IGNORE_IDS)
@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01 quillon: [INFO] TimeOut",
        "2026-01-01T08:00:01 quillon: TimeOut bramble",
        "2026-01-01T08:00:01 quillon [INFO] TimeOut",
    ],
    ids=["after the effective log level", "broken effective log level", "no :"],
)
def test_ignore_cannot_hide_a_critical_finding(ignore: KeywordList, text: str) -> None:
    decision = _filter(ignore).decide(text)

    assert decision.shown
    assert decision.critical
    assert decision.conflicts


@pytest.mark.parametrize("ignore", _IGNORE_ALL, ids=_IGNORE_IDS)
@pytest.mark.parametrize(
    "text",
    [
        "2026-01-01T08:00:01 quillon: [] bramble",
        "2026-01-01T08:00:01 quillon bramble",
        "2026-01-01T08:00:01 quillon: [NOTICE] bramble",
        "2026-01-01T08:00:01 quillon: INFO bramble",
        "2026-01-01T08:00:01 quillon: NOTICE bramble",
        "2026-01-01T08:00:01 quillon: ERROR: bramble",
        "2026-01-01T08:00:01 quillon: bramble",
        "2026-01-01T08:00:01 quillon [NOTICE] bramble",
        "2026-01-01T08:00:01 quillon: [INFO] bramble error",
        "quillon: [INFO] bramble",
        "2026-01-01T25:00:00 quillon: [INFO] bramble",
    ],
    ids=[
        "empty brackets",
        "nothing",
        "not accepted",
        "no brackets",
        "upper case word",
        "level with colon",
        "ordinary word",
        "no separator",
        "embedded",
        "no timestamp",
        "timestamp that cannot be read",
    ],
)
def test_ignore_cannot_hide_a_static_finding_without_the_critical_flag(
    ignore: KeywordList, text: str
) -> None:
    decision = _filter(ignore).decide(text)

    assert decision.shown
    assert not decision.critical
    assert decision.conflicts


@pytest.mark.parametrize("ignore", _IGNORE_ALL, ids=_IGNORE_IDS)
@pytest.mark.parametrize(
    ("text", "broken_bytes", "line_ending"),
    [
        (
            "2026-01-01T08:00:01 quillon: [INFO] bram2026-01-01T08:00:02 quillon:",
            False,
            True,
        ),
        ("2026-01-01T08:00:01 quillon: [INFO] bram�", True, True),
        ("2026-01-01T08:00:01 quillon: [INFO] bram", False, False),
    ],
    ids=["second timestamp", "broken bytes", "no line ending"],
)
def test_ignore_cannot_hide_an_interrupted_log_line(
    ignore: KeywordList, text: str, broken_bytes: bool, line_ending: bool
) -> None:
    decision = _filter(ignore).decide(
        text, broken_bytes=broken_bytes, line_ending=line_ending
    )

    assert decision.shown
    assert not decision.critical
    assert decision.conflicts


# Writing the result


_HIDDEN_BY_IGNORE = [
    "2026-01-01T08:00:01 quillon: [INFO] overheated",
    "2026-01-01T08:00:02 quillon: [NOTICE] bramble",
    "2026-01-01T08:00:03 quillon: bramble",
    "2026-01-01T08:00:04 quillon: [INFO] bramble error",
    "quillon: [INFO] bramble",
    "2026-01-01T25:00:00 quillon: [INFO] bramble",
    "2026-01-01T08:00:07 quillon: [INFO] bramble",
    "2026-01-01T08:00:08 quillon: [INFO] logs fetched",
]


def _opens_folded_with_headings(page: str) -> str:
    """Check that every group opens folded and shows what it holds.

    Every group is folded when the report opens (user, 2026-12-16), and a
    folded group lists each of its headings with its counts, so a critical
    finding or a static finding is always seen as a heading. Incomplete
    input and warnings stand before the groups, where nothing can fold them.

    Returns:
        The page, to search for the log entries in it.
    """
    folds = re.findall(r"<details\b[^>]*>", page)
    assert folds
    assert not any(re.search(r"\sopen[\s>]", tag) for tag in folds), folds
    for group in page.split('<details class="group ')[1:]:
        group = group[: group.index("</details>")]
        summary = group[: group.index("</summary>")]
        for heading in re.findall(r"<h3>(.*?)</h3>", group):
            assert f"<li>{heading}</li>" in summary, heading
    first_group = page.index('class="group ')
    for heading in ("<h2>Incomplete input", "<h2>Warnings"):
        if heading in page:
            assert page.index(heading) < first_group
    return page


def _write_input_that_ignore_hides(folder: Path) -> None:
    """Write rules that hide all they can, and log files a.log, b.log.gz, c.log."""
    hide_everything = RULES.replace(
        "ignore:\n  case_sensitive: true\n  keywords: []",
        "ignore:\n  case_sensitive: false\n  match_part_of_words: true\n"
        "  keywords: [quil, t]",
    ).replace("{critical: true}", "{critical: false}")
    assert "keywords: [quil, t]" in hide_everything
    _write_rules(folder, hide_everything)
    text = "\n".join(_HIDDEN_BY_IGNORE) + "\n"
    (folder / "a.log").write_text(text, encoding="utf-8")
    data = gzip.compress(b"2026-01-01T08:00:09 quillon: [INFO] bramble\n" * 50)
    (folder / "b.log.gz").write_bytes(data[: len(data) // 2])
    (folder / "c.log").write_bytes(
        b"2026-01-01T08:00:01 quillon: [INFO] bram2026-01-01T08:00:02 quillon:\n"
        b"2026-01-01T08:00:03 quillon: [INFO] bram\xff\n"
        b"2026-01-01T08:00:04 quillon: [INFO] bramble\n"
        b"2026-01-01T08:00:05 quillon: [INFO] bram"
    )


def test_lo_scan_writes_every_critical_and_static_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_input_that_ignore_hides(tmp_path)
    lines = _HIDDEN_BY_IGNORE
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["scan", "a.log", "b.log.gz", "c.log"])

    assert result.exit_code == 0, result.output
    output = result.output.splitlines()
    assert output[0] == "Incomplete input (1)"
    for number, line in enumerate(lines[:-2], start=1):
        assert f"  a.log:{number}  {line}" in output
    assert f"  a.log:7  {lines[-2]}" not in output
    assert f"  a.log:8  {lines[-1]}" not in output
    shown = {line.split()[0] for line in output if line.startswith("  c.log:")}
    assert shown == {"c.log:1", "c.log:2", "c.log:4"}


def test_html_report_holds_every_critical_and_static_finding_unfolded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_input_that_ignore_hides(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        app, ["scan", "a.log", "b.log.gz", "c.log", "--html", "report.html"]
    )

    assert result.exit_code == 0, result.output
    assert result.output.startswith("Incomplete input (1)")
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    unfolded = _opens_folded_with_headings(page)
    assert "<h2>Incomplete input (1)</h2>" in unfolded
    for number in range(1, 7):
        assert f'a.log:{number}"' in unfolded
    for number in (1, 2, 4):
        assert f'c.log:{number}"' in unfolded
    assert 'a.log:7"' not in page
    assert 'a.log:8"' not in page


def test_lo_ui_report_holds_every_critical_and_static_finding(
    tmp_path: Path,
) -> None:
    _write_input_that_ignore_hides(tmp_path)
    ui = UiServer(tmp_path / "filtering_rules.yaml")
    try:
        for name in ("a.log", "b.log.gz", "c.log"):
            content = (tmp_path / name).read_bytes()
            ui.workspace.add(name, io.BytesIO(content), len(content))
        ui.workspace.analyse()
        assert ui.workspace.wait()
        state = ui.workspace.state()
        page = ui.workspace.report()
    finally:
        ui.close()

    assert page is not None
    assert len(state["incomplete"]) == 1  # type: ignore[arg-type]
    unfolded = _opens_folded_with_headings(page)
    assert "<h2>Incomplete input (1)</h2>" in unfolded
    for number in range(1, 7):
        assert f'a.log:{number}"' in unfolded
    for number in (1, 2, 4):
        assert f'c.log:{number}"' in unfolded


def test_lo_ui_time_period_never_hides_a_log_line_without_a_readable_timestamp(
    tmp_path: Path,
) -> None:
    _write_input_that_ignore_hides(tmp_path)
    ui = UiServer(tmp_path / "filtering_rules.yaml")
    try:
        content = (tmp_path / "a.log").read_bytes()
        ui.workspace.add("a.log", io.BytesIO(content), len(content))
        assert ui.workspace.set_period("23:59:59.999999", "")
        ui.workspace.analyse()
        assert ui.workspace.wait()
        summary = ui.workspace.state()["summary"]
        page = ui.workspace.report()
    finally:
        ui.close()

    assert page is not None
    unfolded = _opens_folded_with_headings(page)
    assert 'a.log:5"' in unfolded
    assert 'a.log:6"' in unfolded
    assert summary == [
        "Read 8 log lines in 8 log entries from 1 file: "
        "Critical findings: 0 flagged log entries, 0 matches; "
        "Static findings: 2 flagged log entries, 2 matches; "
        "Findings: 0 flagged log entries, 0 matches; "
        "Selected by show_log_levels: 0 flagged log entries, 0 matches.",
        "Outside the time period --from 23:59:59.999999: 1 critical finding, "
        "3 static findings, 2 other log entries.",
    ]


def test_html_report_style_never_hides_a_log_line() -> None:
    page = render_html(ScanResult(), ["a warning"], _QUIET, ReportHeader(_NOW, ()))
    style = page[page.index("<style>") : page.index("</style>")]

    hiding = [rule for rule in style.splitlines() if "display: none" in rule]
    assert hiding == [
        ".folded { display: none; font-weight: normal; font-size: 0.95rem; "
        "color: var(--muted); }",
        # The list of headings in a folded group's heading, never a log line.
        ".folded-headings { display: none; margin: 0.4rem 0 0 1.4rem; padding: 0;",
        "  display: none; padding: 0 8px; font-size: 0.8rem; font-style: italic;",
        ".entry.collapsed .line.plain { display: none; }",
    ]
    assert style[style.index(hiding[2]) - len(".hidden-note {\n") :].startswith(
        ".hidden-note {"
    )
    assert "visibility" not in style
    assert page.index("<h2>Warnings (1)</h2>") < page.index("<h2>Critical findings")


# The time period, the only exception: log lines outside it are counted


def _scan_period(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lines: list[str], *period: str
) -> list[str]:
    _write_rules(tmp_path, RULES)
    (tmp_path / "a.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["scan", "a.log", *period])
    assert result.exit_code == 0, result.output
    return result.output.splitlines()


@pytest.mark.parametrize(
    "period",
    [
        ("--from", "08:00"),
        ("--to", "07:00"),
        ("--from", "23:59:59.999999"),
        ("--to", "00:00:00.000000"),
    ],
)
@pytest.mark.parametrize(
    "line",
    ["quillon: [INFO] overheated", "2026-01-01T25:00:00 quillon: [INFO] bramble"],
    ids=["no timestamp", "timestamp that cannot be read"],
)
def test_log_line_without_a_readable_timestamp_is_never_outside_the_period(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, period: tuple[str, str], line: str
) -> None:
    output = _scan_period(tmp_path, monkeypatch, [line], *period)

    assert f"  a.log:1  {line}" in output
    assert output[-1].endswith(
        ": 0 critical findings, 0 static findings, 0 other log entries."
    )


def test_critical_and_static_findings_outside_the_period_are_always_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [
        "2026-01-01T07:00:00 quillon: [INFO] overheated",
        "2026-01-01T07:00:01 quillon: [NOTICE] bramble",
        "2026-01-01T07:00:02 quillon: [INFO] bramble",
        "2026-01-01T07:00:03 quillon: [INFO] logs fetched",
    ]
    critical = RULES.replace(
        "invalid_log_level: {critical: true}", "invalid_log_level: {critical: false}"
    )
    _write_rules(tmp_path, critical, "rules.yaml")

    output = _scan_period(
        tmp_path, monkeypatch, lines, "--from", "08:00", "--rules", "rules.yaml"
    )

    assert output[-1] == (
        "Outside the time period --from 08:00: 1 critical finding, "
        "1 static finding, 2 other log entries."
    )


@pytest.mark.parametrize("period", [(), ("--to", "08:00:01")], ids=["none", "--to"])
def test_neither_ignore_nor_the_time_period_hides_a_log_file_that_lacks_its_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, period: tuple[str, ...]
) -> None:
    hide_everything = RULES.replace(
        "ignore:\n  case_sensitive: true\n  keywords: []",
        "ignore:\n  case_sensitive: false\n  match_part_of_words: true\n"
        "  keywords: [quil, t]",
    ).replace("{critical: true}", "{critical: false}")
    _write_rules(tmp_path, hide_everything)
    lines = [
        "2026-01-01T08:00:01 quillon: [INFO] bramble",
        "2026-01-01T08:00:02 quillon: [INFO] bramble",
    ]
    (tmp_path / "a.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["scan", "a.log", *period])

    assert result.exit_code == 0, result.output
    output = result.output.splitlines()
    assert f"  a.log:2  {lines[1]}" in output
    assert "Static findings (1 flagged log entry, 1 match)" in output


# Log entries over several log lines: the whole log entry is always shown


_ENTRY_FIXTURES = Path(__file__).parent / "fixtures" / "entries"


def _scan_entries(tmp_path: Path, log_file: str, *args: str) -> str:
    """Run ``lo scan`` on one invented log file over several log lines."""
    for path in _ENTRY_FIXTURES.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    result = CliRunner().invoke(
        app,
        [
            "scan",
            str(tmp_path / log_file),
            *args,
            "--rules",
            str(tmp_path / "filtering_rules.yaml"),
        ],
    )
    assert result.exit_code == 0, result.output
    return result.output


def test_must_show_in_a_continuation_line_shows_the_entry_that_ignore_matches(
    tmp_path: Path,
) -> None:
    output = _scan_entries(tmp_path, "ignored_first_line.txt")

    critical = output[: output.index("Static findings")]
    assert "ignored_first_line.txt:1-2  " in critical
    assert "sensor 2 overheated" in critical
    assert "conflict: ignore heartbeat" in critical


def test_embedded_log_level_in_a_continuation_line_is_shown_despite_ignore(
    tmp_path: Path,
) -> None:
    output = _scan_entries(tmp_path, "ignored_first_line.txt")

    static = output[output.index("Static findings") : output.index("Findings (")]
    assert "ignored_first_line.txt:3-4  " in static
    assert "retried, error cleared" in static


def test_log_lines_before_the_first_entry_are_always_shown(tmp_path: Path) -> None:
    output = _scan_entries(tmp_path, "cut_first_line.txt")

    critical = output[: output.index("Static findings")]
    assert "cut_first_line.txt:1  overheated, retrying spool" in critical


def test_long_log_entry_is_shown_although_ignore_matches_its_first_line(
    tmp_path: Path,
) -> None:
    # Line 202-402 of long_entries.txt: 201 log lines, heartbeat on the first.
    output = _scan_entries(tmp_path, "long_entries.txt")

    critical = output[: output.index("Static findings")]
    assert "long_entries.txt:202-402  " in critical
    assert "conflict: ignore heartbeat" in critical


def test_must_show_after_a_changed_log_format_is_shown(tmp_path: Path) -> None:
    # Line 352 of format_change.txt holds overheated after the change.
    output = _scan_entries(tmp_path, "format_change.txt")

    critical = output[: output.index("Static findings")]
    assert "format_change.txt:101-401  " in critical
    assert "sensor overheated" in critical


def test_missing_end_of_file_and_interrupted_line_in_a_long_last_entry(
    tmp_path: Path,
) -> None:
    output = _scan_entries(tmp_path, "missing_end.txt")

    critical = output[: output.index("Static findings")]
    assert "missing_end.txt:31-61  " in critical
    assert "missing_end_of_file" in critical
    assert "interrupted_log_line" in critical


def test_critical_match_in_an_entry_outside_the_time_period_is_counted(
    tmp_path: Path,
) -> None:
    output = _scan_entries(tmp_path, "period.txt", "--to", "08:59:58")

    assert "sensor overheated" not in output
    outside = next(line for line in output.splitlines() if "Outside" in line)
    assert "1 critical finding" in outside


@pytest.mark.parametrize(
    "log_file", ["stack_traces.txt", "ignored_first_line.txt", "missing_end.txt"]
)
def test_collapsing_a_log_entry_never_hides_a_log_line_with_a_match(
    tmp_path: Path, log_file: str
) -> None:
    # Only a continuation line marked "plain" is hidden when the user
    # collapses its log entry; one with a match never is, and no log entry
    # is collapsed when the report opens.
    report = tmp_path / "report.html"
    _scan_entries(tmp_path, log_file, "--html", str(report))
    page = report.read_text(encoding="utf-8")
    body = page[page.index("<body>") :]

    plain = [
        line.split("</div>")[0] for line in body.split('<div class="line plain" ')[1:]
    ]
    assert all("<mark" not in line for line in plain)
    assert "collapsed" not in body[: body.index("<script>")]


def test_damaged_continuation_line_stays_shown_when_collapsed(tmp_path: Path) -> None:
    header = "2026-01-01T08:00:01.000000+0000 LANTERN-K7-000123 quillon: [INFO]"
    (tmp_path / "damaged.txt").write_bytes(
        f"{header} dump\n    frame 1\n    frame \xff2\n    frame 3".encode("latin-1")
    )
    report = tmp_path / "report.html"
    _scan_entries(tmp_path, "damaged.txt", "--html", str(report))
    page = report.read_text(encoding="utf-8")

    assert '<div class="line plain" data-line="2">    frame 1</div>' in page
    assert '<div class="line" data-line="3">    frame \ufffd2</div>' in page
    assert '<div class="line" data-line="4">    frame 3</div>' in page


# Dynamic mode: nothing stops being a critical finding or a static finding
# without confirmation


_DYNAMIC_FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("case_sensitive", True, "must_show: case_sensitive false → true"),
        ("match_part_of_words", False, "must_show: match_part_of_words true → false"),
        ("must_show", "TimeOut", "must_show: overheated is removed"),
        ("critical", "missing_log_level", "missing_log_level: critical true → false"),
        ("max_lines", 201, "long_log_entry: max_lines 200 → 201"),
        ("static_max_lines", 201, "long_log_entry: max_lines 200 → 201"),
    ],
)
def test_lo_ui_never_saves_a_less_critical_rule_without_confirmation(
    tmp_path: Path, field: str, value: object, expected: str
) -> None:
    for path in _DYNAMIC_FIXTURES.iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    rules_path = tmp_path / "filtering_rules.yaml"
    if field in ("case_sensitive", "match_part_of_words"):
        # The file holds the opposite, so the change finds fewer log lines.
        text = rules_path.read_text(encoding="utf-8")
        setting = f"  {field}: {str(value).lower()}\n"
        opposite = f"  {field}: {str(not value).lower()}\n"
        rules_path.write_text(text.replace(setting, opposite, 1), encoding="utf-8")
    if field == "static_max_lines":
        # long_log_entry presents its log entries as static findings.
        text = rules_path.read_text(encoding="utf-8")
        critical = "long_log_entry: {critical: true}"
        static = "long_log_entry: {critical: false}"
        rules_path.write_text(text.replace(critical, static), encoding="utf-8")
    before = rules_path.read_bytes()
    ui = UiServer(rules_path)
    try:
        workspace = ui.workspace
        form = workspace.rules_form()
        if field in ("case_sensitive", "match_part_of_words"):
            form["must_show"][field] = value
        elif field == "must_show":
            form["must_show"]["keywords"] = f'{value}\n"retry, giving up"'
        elif field == "critical":
            form["critical"][value] = False
        else:
            form["max_lines"] = value
        answer = workspace.save_rules(form)
    finally:
        ui.close()

    assert answer["saved"] is False
    assert expected in answer["confirm"]
    assert rules_path.read_bytes() == before
