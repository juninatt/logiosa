from pathlib import Path

import pytest

from logiosa.rules import (
    CriticalFlags,
    EffectiveLevelRule,
    EntryStartRule,
    KeywordList,
    RulesError,
    TimestampRule,
    load_filtering_rules,
)

VALID = """\
must_show:
  case_sensitive: true
  keywords:
    - [failed, FAILED, Failed]
    - [Warning, WARNING]
    - TimeOut
show:
  case_sensitive: false
  match_part_of_words: true
  keywords: [out, critical, unknown, fault, broken]
ignore:
  case_sensitive: true
  keywords: [StackTrace]
accepted_log_levels: [DEBUG, INFO, WARN, ERROR]
show_log_levels: [WARN, ERROR]
static_rules:
  missing_log_level: {critical: true}
  invalid_log_level: {critical: true}
  embedded_log_level: {critical: false}
  invalid_timestamp: {critical: true}
  interrupted_log_line: {critical: true}
  missing_end_of_file: {critical: true}
  long_log_entry: {critical: true}
"""

FORMAT = """\
# Finds the effective log level. Change only if the log format changes.
effective_level:
  after: ": "
  brackets: "[]"

# Where the timestamp stands. Change only if the log format changes.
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


def _write(tmp_path: Path, text: str, log_format: str = FORMAT) -> Path:
    """Write filtering_rules.yaml, and log_format.yaml next to it."""
    (tmp_path / "log_format.yaml").write_text(log_format, encoding="utf-8")
    path = tmp_path / "filtering_rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _load_error(tmp_path: Path, text: str, log_format: str = FORMAT) -> str:
    with pytest.raises(RulesError) as caught:
        load_filtering_rules(_write(tmp_path, text, log_format))
    return str(caught.value)


def test_reads_every_list_and_rule(tmp_path: Path) -> None:
    loaded = load_filtering_rules(_write(tmp_path, VALID))
    rules = loaded.rules

    assert rules.must_show == KeywordList(
        "must_show",
        ("failed", "FAILED", "Failed", "Warning", "WARNING", "TimeOut"),
        case_sensitive=True,
    )
    assert rules.show == KeywordList(
        "show",
        ("out", "critical", "unknown", "fault", "broken"),
        case_sensitive=False,
        match_part_of_words=True,
    )
    assert rules.must_show.match_part_of_words is False
    assert rules.ignore == KeywordList("ignore", ("StackTrace",), True)
    assert rules.accepted_log_levels == ("DEBUG", "INFO", "WARN", "ERROR")
    assert rules.show_log_levels == ("WARN", "ERROR")
    assert rules.critical == CriticalFlags(
        missing_log_level=True,
        invalid_log_level=True,
        embedded_log_level=False,
        invalid_timestamp=True,
        interrupted_log_line=True,
        missing_end_of_file=True,
        long_log_entry=True,
    )
    assert rules.effective_level == EffectiveLevelRule(": ", "[", "]")
    assert rules.timestamp == TimestampRule(1)
    assert rules.end_of_file_keywords == KeywordList(
        "end_of_file_keywords", ("fetched",), True
    )
    assert loaded.warnings == ()


def test_empty_lists_are_allowed(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: []").replace(
        "show_log_levels: [WARN, ERROR]", "show_log_levels: []"
    )

    rules = load_filtering_rules(_write(tmp_path, text)).rules

    assert rules.ignore.keywords == ()
    assert rules.show_log_levels == ()


def test_missing_case_sensitive_means_case_sensitive_with_a_warning(
    tmp_path: Path,
) -> None:
    text = VALID.replace("show:\n  case_sensitive: false\n", "show:\n")

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.show.case_sensitive is True
    assert loaded.warnings == (
        "show: case_sensitive is missing; the list is case-sensitive",
    )


def test_show_log_levels_value_that_is_not_accepted_gives_a_warning(
    tmp_path: Path,
) -> None:
    text = VALID.replace(
        "show_log_levels: [WARN, ERROR]",
        "show_log_levels: [WARNING, ERROR, error, WARNING]",
    )

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.show_log_levels == ("WARNING", "ERROR", "error", "WARNING")
    assert loaded.warnings == (
        "show_log_levels: WARNING is not in accepted_log_levels; "
        "it selects no log line",
        "show_log_levels: error is not in accepted_log_levels; it selects no log line",
    )


def test_misspelled_list_name_stops_with_the_allowed_names(tmp_path: Path) -> None:
    message = _load_error(tmp_path, VALID.replace("ignore:", "ignroe:"))

    assert "ignroe: unknown name" in message
    assert (
        "must_show, show, ignore, accepted_log_levels, show_log_levels, "
        "static_rules" in message
    )
    assert "effective_level" not in message
    assert "ignore: is missing" in message


def test_misspelled_setting_inside_a_list_is_named(tmp_path: Path) -> None:
    text = VALID.replace(
        "  case_sensitive: true\n  keywords:\n    - [failed",
        ("  case_sensitve: true\n  keywords:\n    - [failed"),
    )

    message = _load_error(tmp_path, text)

    assert "must_show > case_sensitve: unknown name" in message
    assert "case_sensitive, match_part_of_words, keywords" in message


def test_keyword_that_yaml_reads_as_a_number_must_be_quoted(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: [404]")

    message = _load_error(tmp_path, text)

    assert "ignore > keywords > entry 1: 404 must be text; put it in quotes" in message


def test_quoted_number_is_a_keyword(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: ['404']")

    assert load_filtering_rules(_write(tmp_path, text)).rules.ignore.keywords == (
        "404",
    )


def test_empty_keyword_is_refused(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: ['']")

    assert "ignore > keywords > entry 1: a keyword must not be empty" in _load_error(
        tmp_path, text
    )


def test_match_part_of_words_must_be_true_or_false(tmp_path: Path) -> None:
    text = VALID.replace("match_part_of_words: true", "match_part_of_words: yes!")

    assert "show > match_part_of_words: must be true or false" in _load_error(
        tmp_path, text
    )


def test_case_sensitive_must_be_true_or_false(tmp_path: Path) -> None:
    text = VALID.replace("case_sensitive: false", "case_sensitive: maybe")

    assert "show > case_sensitive: must be true or false" in _load_error(tmp_path, text)


@pytest.mark.parametrize("brackets", ["'['", "'[[]'"])
def test_brackets_must_be_two_characters(tmp_path: Path, brackets: str) -> None:
    log_format = FORMAT.replace('brackets: "[]"', f"brackets: {brackets}")

    message = _load_error(tmp_path, VALID, log_format)

    assert "brackets: must be exactly two characters" in message


def test_missing_effective_level_rule_stops(tmp_path: Path) -> None:
    log_format = FORMAT[FORMAT.index("# Where the timestamp") :]

    message = _load_error(tmp_path, VALID, log_format)

    assert message.startswith(str(tmp_path / "log_format.yaml"))
    assert "effective_level: is missing" in message


def test_missing_timestamp_rule_stops(tmp_path: Path) -> None:
    log_format = FORMAT[: FORMAT.index("# Where the timestamp")]

    assert "timestamp: is missing" in _load_error(tmp_path, VALID, log_format)


def test_missing_end_of_file_keywords_list_stops(tmp_path: Path) -> None:
    log_format = FORMAT[: FORMAT.index("# Recognises")]

    message = _load_error(tmp_path, VALID, log_format)

    assert "end_of_file_keywords: is missing" in message


def test_empty_end_of_file_keywords_list_is_allowed(tmp_path: Path) -> None:
    log_format = FORMAT.replace("keywords: [fetched]", "keywords: []")

    loaded = load_filtering_rules(_write(tmp_path, VALID, log_format))

    assert loaded.rules.end_of_file_keywords.keywords == ()


def test_end_of_file_keywords_without_case_sensitive_gives_a_warning(
    tmp_path: Path,
) -> None:
    log_format = FORMAT.replace(
        "end_of_file_keywords:\n  case_sensitive: true", "end_of_file_keywords:"
    )

    loaded = load_filtering_rules(_write(tmp_path, VALID, log_format))

    assert loaded.rules.end_of_file_keywords.case_sensitive is True
    assert loaded.warnings == (
        "end_of_file_keywords: case_sensitive is missing; the list is case-sensitive",
    )


def test_end_of_file_keywords_mistakes_name_log_format_yaml(tmp_path: Path) -> None:
    log_format = FORMAT.replace("keywords: [fetched]", "keywords: [404, []]")

    message = _load_error(tmp_path, VALID, log_format)

    assert message.startswith(str(tmp_path / "log_format.yaml"))
    assert "end_of_file_keywords > keywords > entry 1: 404 must be text" in message
    assert "end_of_file_keywords > keywords > entry 2: the group" in message


# The old name log_request, from version 1.0.0


def test_old_name_log_request_is_read_with_a_warning(tmp_path: Path) -> None:
    log_format = FORMAT.replace("end_of_file_keywords:", "log_request:")

    loaded = load_filtering_rules(_write(tmp_path, VALID, log_format))

    assert loaded.rules.end_of_file_keywords == KeywordList(
        "end_of_file_keywords", ("fetched",), True
    )
    assert loaded.warnings == (
        "log_format.yaml: log_request is an old name; rename it end_of_file_keywords",
    )


def test_both_names_stop_the_run(tmp_path: Path) -> None:
    old = "log_request:\n  case_sensitive: true\n  keywords: [fetched]\n"

    message = _load_error(tmp_path, VALID, FORMAT + old)

    assert (
        "log_request: is the old name of end_of_file_keywords; keep only "
        "end_of_file_keywords"
    ) in message


def test_old_name_keyword_mistakes_name_the_old_name(tmp_path: Path) -> None:
    log_format = FORMAT.replace("end_of_file_keywords:", "log_request:").replace(
        "keywords: [fetched]", "keywords: [404]"
    )

    message = _load_error(tmp_path, VALID, log_format)

    assert "log_request > keywords > entry 1: 404 must be text" in message


def test_missing_log_format_file_stops_and_says_where_it_looked(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path, VALID)
    (tmp_path / "log_format.yaml").unlink()

    with pytest.raises(RulesError) as caught:
        load_filtering_rules(path)

    assert str(caught.value).startswith(f"{tmp_path / 'log_format.yaml'}: cannot")


def test_log_format_rules_in_filtering_rules_are_refused(tmp_path: Path) -> None:
    message = _load_error(tmp_path, VALID + FORMAT)

    assert message.startswith(str(tmp_path / "filtering_rules.yaml"))
    assert "effective_level: unknown name" in message


def test_log_format_file_that_is_not_a_set_of_names_stops(tmp_path: Path) -> None:
    message = _load_error(tmp_path, VALID, "- effective_level\n")

    assert message.endswith(
        "the file: must hold the names effective_level, timestamp, "
        "entry_start and end_of_file_keywords, each followed by a colon"
    )


def test_invalid_yaml_stops_with_the_file_name(tmp_path: Path) -> None:
    message = _load_error(tmp_path, "must_show: [unclosed\n")

    assert "filtering_rules.yaml: is not valid YAML" in message


def test_empty_file_stops(tmp_path: Path) -> None:
    assert "filtering_rules.yaml: is empty" in _load_error(tmp_path, "")


def test_missing_file_stops(tmp_path: Path) -> None:
    with pytest.raises(RulesError, match="cannot be read"):
        load_filtering_rules(tmp_path / "missing.yaml")


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ("[failed, 404]", "404 must be text"),
        ("[failed, [nested]]", "a group cannot hold another group"),
        ("[]", "the group in square brackets is empty"),
    ],
)
def test_mistakes_inside_a_group_are_named(
    tmp_path: Path, entry: str, problem: str
) -> None:
    text = VALID.replace("keywords: [StackTrace]", f"keywords:\n    - {entry}")

    assert f"ignore > keywords > entry 1: {problem}" in _load_error(tmp_path, text)


def test_every_mistake_is_reported_at_once(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: [404, '']")

    message = _load_error(tmp_path, text)

    assert "entry 1: 404 must be text" in message
    assert "entry 2: a keyword must not be empty" in message


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            "show_log_levels: [WARN, ERROR]",
            "show_log_levels: [404]",
            "show_log_levels > entry 1: must be text; put it in quotes",
        ),
        (
            "show_log_levels: [WARN, ERROR]",
            "show_log_levels: WARN",
            "show_log_levels: must be a list in square brackets",
        ),
        (
            "accepted_log_levels: [DEBUG, INFO, WARN, ERROR]",
            "accepted_log_levels: [DEBUG, '']",
            "accepted_log_levels > entry 2: must not be empty",
        ),
        (
            "accepted_log_levels: [DEBUG, INFO, WARN, ERROR]\n",
            "",
            "accepted_log_levels: is missing",
        ),
        (
            "accepted_log_levels: [DEBUG, INFO, WARN, ERROR]",
            "accepted_log_levels: []",
            "accepted_log_levels: must hold at least one value",
        ),
        (
            "embedded_log_level: {critical: false}",
            "embedded_log_level: false",
            "static_rules > embedded_log_level: write it as {critical: true} or "
            "{critical: false}",
        ),
        (
            "embedded_log_level: {critical: false}",
            "embedded_log_level: {critical: maybe}",
            "static_rules > embedded_log_level > critical: must be true or false",
        ),
        (
            "embedded_log_level: {critical: false}",
            "embedded_log_levle: {critical: false}",
            "static_rules > embedded_log_levle: unknown name; the allowed names "
            "here are missing_log_level, invalid_log_level, embedded_log_level, "
            "invalid_timestamp, interrupted_log_line",
        ),
        (
            "embedded_log_level: {critical: false}",
            "embedded_log_level: {critcal: false}",
            "static_rules > embedded_log_level > critcal: unknown name; the "
            "allowed names here are critical",
        ),
        ('after: ": "', "after: ''", "effective_level > after: must not be empty"),
        (
            'after: ": "',
            'aftre: ": "',
            "effective_level > aftre: unknown name; the allowed names here are "
            "after, brackets",
        ),
        (
            "case_sensitive: false",
            "case_sensitive: false\n  keyword: [x]",
            "show > keyword: unknown name",
        ),
        (
            "show:\n  case_sensitive: false\n  match_part_of_words: true\n"
            "  keywords: [out, critical, unknown, fault, broken]",
            "show: [out]",
            "show: must have case_sensitive and keywords under it, for example "
            "show: {case_sensitive: true, keywords: [a, b]}",
        ),
        (
            "static_rules:\n  missing_log_level: {critical: true}\n"
            "  invalid_log_level: {critical: true}\n"
            "  embedded_log_level: {critical: false}\n"
            "  invalid_timestamp: {critical: true}\n"
            "  interrupted_log_line: {critical: true}\n"
            "  missing_end_of_file: {critical: true}\n"
            "  long_log_entry: {critical: true}",
            "static_rules: [missing_log_level]",
            "static_rules: must have the static rules under it, for example "
            "static_rules: {missing_log_level: {critical: true}}",
        ),
        (
            'effective_level:\n  after: ": "\n  brackets: "[]"',
            'effective_level: ": "',
            "effective_level: must have after and brackets under it, for example "
            'effective_level: {after: ": ", brackets: "[]"}',
        ),
        ("word: 1", "word: 0", "timestamp > word: must be 1 or more"),
        ("word: 1", "word: first", "timestamp > word: must be a whole number"),
        ("word: 1", "word: true", "timestamp > word: must be a whole number"),
        (
            "word: 1",
            "wrod: 1",
            "timestamp > wrod: unknown name; the allowed names here are word",
        ),
        (
            "timestamp:\n  word: 1",
            "timestamp: 1",
            "timestamp: must have word under it, for example timestamp: {word: 1}",
        ),
    ],
)
def test_other_mistakes_are_named(
    tmp_path: Path, old: str, new: str, problem: str
) -> None:
    message = _load_error(tmp_path, VALID.replace(old, new), FORMAT.replace(old, new))

    assert problem in message


def test_file_that_is_not_a_set_of_names_stops(tmp_path: Path) -> None:
    message = _load_error(tmp_path, "- must_show\n- show\n")

    assert message.endswith(
        "the file: must hold the names must_show, show, ignore, "
        "accepted_log_levels, show_log_levels and static_rules, each followed "
        "by a colon"
    )


def test_keyword_mistakes_are_reported_with_mistakes_elsewhere(
    tmp_path: Path,
) -> None:
    text = VALID.replace("ignore:", "ignroe:").replace("TimeOut", "404")

    message = _load_error(tmp_path, text)

    assert "ignroe: unknown name" in message
    assert "must_show > keywords > entry 3: 404 must be text" in message


def test_missing_critical_flag_means_critical_with_a_warning(tmp_path: Path) -> None:
    text = VALID.replace("embedded_log_level: {critical: false}", "embedded_log_level:")

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.critical.embedded_log_level is True
    assert loaded.warnings == (
        "static_rules > embedded_log_level: critical is missing; the rule is critical",
    )


def test_missing_static_rules_section_makes_every_rule_critical(
    tmp_path: Path,
) -> None:
    text = VALID[: VALID.index("static_rules:")]

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.critical == CriticalFlags(
        True, True, True, True, True, True, True
    )
    assert len(loaded.warnings) == 7


def test_empty_static_rules_section_makes_every_rule_critical(
    tmp_path: Path,
) -> None:
    text = VALID[: VALID.index("  missing_log_level:")]

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.critical == CriticalFlags(
        True, True, True, True, True, True, True
    )
    assert len(loaded.warnings) == 7


def test_show_log_levels_may_hold_a_value_that_is_not_accepted(
    tmp_path: Path,
) -> None:
    text = VALID.replace("show_log_levels: [WARN, ERROR]", "show_log_levels: [warn]")

    assert load_filtering_rules(_write(tmp_path, text)).rules.show_log_levels == (
        "warn",
    )


# The entry_start rule in log_format.yaml

_NO_ENTRY_START = FORMAT.replace(
    "# Every log line is a log entry of its own.\nentry_start:\n  pattern: '^'\n", ""
)


def test_reads_the_entry_start_rule(tmp_path: Path) -> None:
    log_format = FORMAT.replace("pattern: '^'", r"pattern: '\d{4}-\d\d-\d\dT'")

    loaded = load_filtering_rules(_write(tmp_path, VALID, log_format))

    assert loaded.rules.entry_start == EntryStartRule(r"\d{4}-\d\d-\d\dT")
    assert not any("entry_start" in warning for warning in loaded.warnings)


def test_missing_entry_start_makes_every_log_line_an_entry_with_a_warning(
    tmp_path: Path,
) -> None:
    assert "entry_start" not in _NO_ENTRY_START

    loaded = load_filtering_rules(_write(tmp_path, VALID, _NO_ENTRY_START))

    assert loaded.rules.entry_start is None
    assert (
        "log_format.yaml: entry_start is missing; every log line is a log entry "
        "of its own"
    ) in loaded.warnings


def test_entry_start_that_is_not_a_regular_expression_stops(tmp_path: Path) -> None:
    log_format = FORMAT.replace("pattern: '^'", "pattern: '(unclosed'")

    message = _load_error(tmp_path, VALID, log_format)

    assert "entry_start > pattern: is not a valid regular expression" in message


@pytest.mark.parametrize(
    ("entry_start", "expected"),
    [
        ("entry_start:\n  pattern: ''\n", "entry_start > pattern: must not be empty"),
        ("entry_start:\n  regex: 'x'\n", "entry_start > regex: unknown name; the "),
        ("entry_start: x\n", "entry_start: must have pattern under it"),
    ],
)
def test_misshapen_entry_start_stops(
    tmp_path: Path, entry_start: str, expected: str
) -> None:
    log_format = _NO_ENTRY_START + entry_start

    assert expected in _load_error(tmp_path, VALID, log_format)


# The limit of the static rule long_log_entry


def test_reads_the_limit_of_long_log_entry(tmp_path: Path) -> None:
    text = VALID.replace(
        "long_log_entry: {critical: true}",
        "long_log_entry: {critical: false, max_lines: 50}",
    )

    rules = load_filtering_rules(_write(tmp_path, text)).rules

    assert rules.max_entry_lines == 50
    assert rules.critical.long_log_entry is False


def test_missing_limit_of_long_log_entry_is_200_without_a_warning(
    tmp_path: Path,
) -> None:
    loaded = load_filtering_rules(_write(tmp_path, VALID))

    assert loaded.rules.max_entry_lines == 200
    assert not any("max_lines" in warning for warning in loaded.warnings)


@pytest.mark.parametrize(
    ("setting", "expected"),
    [
        ("{critical: true, max_lines: 0}", "max_lines: must be 1 or more"),
        ("{critical: true, max_lines: many}", "max_lines: must be a whole number"),
        (
            "{critical: true, lines: 9}",
            "lines: unknown name; the allowed names here are critical, max_lines",
        ),
        ("200", "long_log_entry: write it as {critical: true, max_lines: 200}"),
    ],
)
def test_misshapen_long_log_entry_stops(
    tmp_path: Path, setting: str, expected: str
) -> None:
    text = VALID.replace(
        "long_log_entry: {critical: true}", f"long_log_entry: {setting}"
    )

    assert expected in _load_error(tmp_path, text)
