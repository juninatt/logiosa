"""The all rule: every part must match somewhere in one log entry."""

import dataclasses
import shutil
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from logiosa.cli import app
from logiosa.filtering import Decision, LogLineFilter, Match
from logiosa.io import LogLine
from logiosa.rules import (
    CriticalFlags,
    EffectiveLevelRule,
    FilteringRules,
    KeywordList,
    RulesError,
    TimestampRule,
    all_rule_label,
    load_filtering_rules,
)
from logiosa.rules_form import (
    RulesForm,
    less_critical,
    parse_keywords,
    read_form,
    write_form,
)

FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"

# Reading the all rule from filtering_rules.yaml

RULES_TEXT = """\
must_show:
  case_sensitive: true
  keywords:
    - TimeOut
    - all: [[failed, FAILED], "slot 4"]
show:
  case_sensitive: false
  keywords:
    - all: [timeout, retry]
ignore:
  case_sensitive: true
  keywords:
    - all: [heartbeat, ok]
accepted_log_levels: [DEBUG, INFO, WARN, ERROR]
show_log_levels: []
static_rules:
  missing_log_level: {critical: true}
  invalid_log_level: {critical: true}
  embedded_log_level: {critical: false}
  invalid_timestamp: {critical: true}
  interrupted_log_line: {critical: true}
  missing_end_of_file: {critical: true}
  long_log_entry: {critical: true}
"""

FORMAT_TEXT = """\
effective_level:
  after: ": "
  brackets: "[]"
timestamp:
  word: 1
entry_start:
  pattern: '\\d{4}-'
end_of_file_keywords:
  case_sensitive: true
  keywords: [fetched]
"""


def _write(folder: Path, rules: str = RULES_TEXT) -> Path:
    (folder / "log_format.yaml").write_text(FORMAT_TEXT, encoding="utf-8")
    path = folder / "filtering_rules.yaml"
    path.write_text(rules, encoding="utf-8")
    return path


def _load_error(folder: Path, rules: str) -> str:
    with pytest.raises(RulesError) as caught:
        load_filtering_rules(_write(folder, rules))
    return str(caught.value)


def test_all_rules_are_read_into_their_lists(tmp_path: Path) -> None:
    rules = load_filtering_rules(_write(tmp_path)).rules

    assert rules.must_show.keywords == ("TimeOut",)
    assert rules.must_show.all_rules == ((("failed", "FAILED"), ("slot 4",)),)
    assert rules.show.all_rules == ((("timeout",), ("retry",)),)
    assert rules.ignore.all_rules == ((("heartbeat",), ("ok",)),)


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ("{all: [timeout]}", "an all rule needs at least two parts"),
        ("{all: []}", "an all rule needs at least two parts"),
        ("{all: timeout}", "an all rule needs at least two parts"),
        ("{all: [timeout, '']}", "a keyword must not be empty"),
        ("{all: [timeout, []]}", "the group in square brackets is empty"),
        ("{all: [timeout, timeout]}", "the same part stands twice"),
        ("{all: [timeout, [a, [b]]]}", "a group cannot hold another group"),
        ("{all: [timeout, 404]}", "404 must be text"),
        ("{any: [a, b]}", "an entry with a name must be all: [part, part]"),
        ("{all: [a, b], show: [c]}", "an entry with a name must be all: [part, part]"),
    ],
)
def test_all_rule_mistakes_are_named(tmp_path: Path, entry: str, problem: str) -> None:
    text = RULES_TEXT.replace("    - all: [timeout, retry]", f"    - {entry}")

    assert f"show > keywords > entry 1: {problem}" in _load_error(tmp_path, text)


def test_label_names_the_rule_as_in_the_fields() -> None:
    assert all_rule_label((("timeout",), ("slot 4",))) == "all: timeout, slot 4"
    assert (
        all_rule_label((("failed", "FAILED"), ("a, b",)))
        == 'all: [failed, FAILED], "a, b"'
    )
    assert all_rule_label((("[x]",), ("y",))) == 'all: "[x]", y'


# Matching

CRITICAL = CriticalFlags(
    missing_log_level=True,
    invalid_log_level=True,
    embedded_log_level=False,
    invalid_timestamp=True,
    interrupted_log_line=True,
    missing_end_of_file=True,
    long_log_entry=True,
)


def _rules(
    must_show: KeywordList | None = None,
    show: KeywordList | None = None,
    ignore: KeywordList | None = None,
) -> FilteringRules:
    return FilteringRules(
        must_show=must_show or KeywordList("must_show", (), True),
        show=show or KeywordList("show", (), True),
        ignore=ignore or KeywordList("ignore", (), True),
        accepted_log_levels=("DEBUG", "INFO", "WARN", "ERROR"),
        show_log_levels=(),
        critical=CRITICAL,
        effective_level=EffectiveLevelRule(": ", "[", "]"),
        timestamp=TimestampRule(1),
        end_of_file_keywords=KeywordList("end_of_file_keywords", ("fetched",), True),
    )


def _list(name: str, *rules: Any, case: bool = True, part: bool = False) -> KeywordList:
    return KeywordList(
        name, (), case_sensitive=case, match_part_of_words=part, all_rules=rules
    )


TIMEOUT_SLOT = (("timeout",), ("slot 4",))


def _decide(rules: FilteringRules, *lines: str) -> Decision:
    entry = [LogLine(text, "a.log", number) for number, text in enumerate(lines, 1)]
    return LogLineFilter(rules).decide_entry(entry)


def test_all_rule_matches_when_every_part_stands_on_the_log_line() -> None:
    decision = _decide(
        _rules(show=_list("show", TIMEOUT_SLOT)),
        "2026-01-01T08:00:01 quillon: [INFO] timeout on slot 4",
    )

    assert decision.shown and not decision.critical
    assert decision.matches == (Match("show", "all: timeout, slot 4"),)


def test_all_rule_needs_every_part() -> None:
    decision = _decide(
        _rules(show=_list("show", TIMEOUT_SLOT)),
        "2026-01-01T08:00:01 quillon: [INFO] timeout on slot 5",
    )

    assert not decision.shown
    assert decision.matches == ()


def test_all_rule_matches_across_the_log_lines_of_a_log_entry() -> None:
    decision = _decide(
        _rules(show=_list("show", TIMEOUT_SLOT)),
        "2026-01-01T08:00:01 quillon: [INFO] timeout",
        "    at quillon.Spool.rotate(slot 4)",
    )

    assert decision.matches == (Match("show", "all: timeout, slot 4"),)


def test_parts_match_in_any_order() -> None:
    decision = _decide(
        _rules(show=_list("show", TIMEOUT_SLOT)),
        "2026-01-01T08:00:01 quillon: [INFO] slot 4 had a timeout",
    )

    assert decision.shown


def test_any_form_of_a_group_counts_for_its_part() -> None:
    rule = (("failed", "FAILED"), ("slot 4",))
    rules = _rules(must_show=_list("must_show", rule))

    upper = _decide(rules, "2026-01-01T08:00:01 quillon: [INFO] FAILED on slot 4")
    other = _decide(rules, "2026-01-01T08:00:01 quillon: [INFO] Failed on slot 4")

    assert upper.critical
    assert upper.matches == (Match("must_show", "all: [failed, FAILED], slot 4"),)
    assert not other.shown


def test_every_place_a_part_matches_is_counted_and_coloured() -> None:
    decision = _decide(
        _rules(show=_list("show", TIMEOUT_SLOT)),
        "2026-01-01T08:00:01 quillon: [INFO] timeout, timeout on slot 4",
    )

    (match,) = decision.matches
    assert match.count == 3
    assert match.spans == ((36, 43), (45, 52), (56, 62))


def test_list_settings_apply_to_every_part() -> None:
    line = "2026-01-01T08:00:01 quillon: [INFO] TIMEOUTS on SLOT 4"
    whole = _rules(show=_list("show", TIMEOUT_SLOT, case=False))
    part = _rules(show=_list("show", TIMEOUT_SLOT, case=False, part=True))

    assert not _decide(whole, line).shown
    assert _decide(part, line).shown


def test_a_part_never_matches_the_found_effective_log_level() -> None:
    rule = (("INFO",), ("ready",))
    decision = _decide(
        _rules(show=_list("show", rule)),
        "2026-01-01T08:00:01 quillon: [INFO] ready",
    )

    assert not decision.shown


def test_all_rule_in_ignore_hides_only_when_every_part_matches() -> None:
    show = KeywordList("show", ("heartbeat",), True)
    ignore = _list("ignore", (("heartbeat",), ("ok",)))
    rules = _rules(show=show, ignore=ignore)

    hidden = _decide(rules, "2026-01-01T08:00:01 quillon: [INFO] heartbeat ok")
    shown = _decide(rules, "2026-01-01T08:00:01 quillon: [INFO] heartbeat late")

    assert not hidden.shown
    assert hidden.ignored == (Match("ignore", "all: heartbeat, ok"),)
    assert shown.shown


def test_all_rule_in_ignore_never_hides_a_critical_finding() -> None:
    must_show = KeywordList("must_show", ("TimeOut",), True)
    ignore = _list("ignore", (("TimeOut",), ("slot",)))
    decision = _decide(
        _rules(must_show=must_show, ignore=ignore),
        "2026-01-01T08:00:01 quillon: [INFO] TimeOut on slot 4",
    )

    assert decision.shown and decision.critical
    assert decision.conflicts == (Match("ignore", "all: TimeOut, slot"),)


# Reports

LOG = """\
2026-01-01T08:00:01 quillon: [INFO] timeout, retry now
2026-01-01T08:00:02 quillon: [INFO] FAILED to open
    at quillon.Spool.open(slot 4)
2026-01-01T08:00:03 quillon: [INFO] heartbeat ok
2026-01-01T08:00:04 quillon: [INFO] logs fetched
"""


def test_reports_name_the_all_rule_with_its_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    retry_rule = "    - all: [timeout, retry]"
    _write(tmp_path, RULES_TEXT.replace(retry_rule, f"{retry_rule}\n    - heartbeat"))
    (tmp_path / "a.log").write_text(LOG, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(app, ["scan", "a.log", "--html", "report.html"])

    assert result.exit_code == 0, result.output
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<h3>show: all: timeout, retry (1 log entry, 2 matches)</h3>" in page
    assert (
        "<h3>must_show: all: [failed, FAILED], slot 4 (1 log entry, 2 matches)</h3>"
        in page
    )
    assert 'a.log:4"' not in page


# The fields of lo ui


@pytest.mark.parametrize(
    ("text", "entries"),
    [
        ("all: timeout, slot 4", [{"all": ["timeout", "slot 4"]}]),
        (
            'all: [failed, FAILED], "a, b"',
            [{"all": [["failed", "FAILED"], "a, b"]}],
        ),
        ('  all:  "[x]" , y ', [{"all": ["[x]", "y"]}]),
        ('"all: x"', ["all: x"]),
        ("timeout\nall: a, b", ["timeout", {"all": ["a", "b"]}]),
    ],
)
def test_all_rule_lines_are_read_from_the_fields(
    text: str, entries: list[object]
) -> None:
    assert parse_keywords("show", text) == (entries, [])


@pytest.mark.parametrize(
    ("text", "mistake"),
    [
        ("all: timeout", "an all rule needs at least two parts"),
        ("all:", "an all rule needs at least two parts"),
        ("all: a, ", "a keyword must not be empty"),
        ("all: a, []", "the group in square brackets is empty"),
        ("all: a, a", "the same part stands twice"),
        ("all: a, [b, c", "a square bracket is not closed"),
        ("all: a, [b, [c]]", "a group cannot hold another group"),
        ("all: a, b]", "a square bracket must start the group"),
    ],
)
def test_all_rule_line_mistakes_are_named(text: str, mistake: str) -> None:
    assert parse_keywords("show", text)[1] == [f"show > keywords > entry 1: {mistake}"]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    for name in ("filtering_rules.yaml", "log_format.yaml"):
        shutil.copy(FIXTURES / name, tmp_path / name)
    return tmp_path / "filtering_rules.yaml"


def _with_list(form: RulesForm, name: str, keywords: str) -> RulesForm:
    field = dataclasses.replace(form.lists[name], keywords=keywords)
    return dataclasses.replace(form, lists={**form.lists, name: field})


def test_saved_all_rule_is_written_and_read_back(path: Path) -> None:
    form = read_form(path)

    write_form(path, _with_list(form, "show", 'timeout\nall: [failed, FAILED], "a, b"'))

    assert '- all: [[failed, FAILED], "a, b"]' in path.read_text(encoding="utf-8")
    rules = load_filtering_rules(path).rules
    assert rules.show.keywords == ("timeout",)
    assert rules.show.all_rules == ((("failed", "FAILED"), ("a, b",)),)
    assert read_form(path).lists["show"].keywords == (
        'timeout\nall: [failed, FAILED], "a, b"'
    )


def test_changing_an_all_rule_in_must_show_is_confirmed(path: Path) -> None:
    form = read_form(path)
    before = _with_list(form, "must_show", "TimeOut\nall: overheated, slot 4")
    after = _with_list(form, "must_show", "TimeOut\nall: overheated, slot 4, fan")

    assert less_critical(before, after) == [
        "must_show: all: overheated, slot 4 is removed"
    ]
