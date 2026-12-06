from pathlib import Path

import pytest

from logiosa.rules import (
    EffectiveLevelRule,
    KeywordList,
    RulesError,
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
  keywords: [out, critical, unknown, fault, broken]
ignore:
  case_sensitive: true
  keywords: [StackTrace]
log_levels: [WARN, ERROR]

# Finds the effective log level. Change only if the format of the log
# files changes.
effective_level:
  after: ": "
  brackets: "[]"
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "filtering_rules.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _load_error(tmp_path: Path, text: str) -> str:
    with pytest.raises(RulesError) as caught:
        load_filtering_rules(_write(tmp_path, text))
    return str(caught.value)


def test_reads_every_list_and_the_effective_level_rule(tmp_path: Path) -> None:
    loaded = load_filtering_rules(_write(tmp_path, VALID))
    rules = loaded.rules

    assert rules.must_show == KeywordList(
        "must_show",
        ("failed", "FAILED", "Failed", "Warning", "WARNING", "TimeOut"),
        case_sensitive=True,
    )
    assert rules.show == KeywordList(
        "show", ("out", "critical", "unknown", "fault", "broken"), False
    )
    assert rules.ignore == KeywordList("ignore", ("StackTrace",), True)
    assert rules.log_levels == ("WARN", "ERROR")
    assert rules.effective_level == EffectiveLevelRule(": ", "[", "]")
    assert loaded.warnings == ()


def test_empty_lists_are_allowed(tmp_path: Path) -> None:
    text = VALID.replace("keywords: [StackTrace]", "keywords: []").replace(
        "log_levels: [WARN, ERROR]", "log_levels: []"
    )

    rules = load_filtering_rules(_write(tmp_path, text)).rules

    assert rules.ignore.keywords == ()
    assert rules.log_levels == ()


def test_missing_case_sensitive_means_case_sensitive_with_a_warning(
    tmp_path: Path,
) -> None:
    text = VALID.replace("show:\n  case_sensitive: false\n", "show:\n")

    loaded = load_filtering_rules(_write(tmp_path, text))

    assert loaded.rules.show.case_sensitive is True
    assert loaded.warnings == (
        "show: case_sensitive is missing; the list is case-sensitive",
    )


def test_misspelled_list_name_stops_with_the_allowed_names(tmp_path: Path) -> None:
    message = _load_error(tmp_path, VALID.replace("ignore:", "ignroe:"))

    assert "ignroe: unknown name" in message
    assert "must_show, show, ignore, log_levels, effective_level" in message
    assert "ignore: is missing" in message


def test_misspelled_setting_inside_a_list_is_named(tmp_path: Path) -> None:
    text = VALID.replace(
        "  case_sensitive: true\n  keywords:\n    - [failed",
        ("  case_sensitve: true\n  keywords:\n    - [failed"),
    )

    message = _load_error(tmp_path, text)

    assert "must_show > case_sensitve: unknown name" in message
    assert "case_sensitive, keywords" in message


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


def test_case_sensitive_must_be_true_or_false(tmp_path: Path) -> None:
    text = VALID.replace("case_sensitive: false", "case_sensitive: maybe")

    assert "show > case_sensitive: must be true or false" in _load_error(tmp_path, text)


@pytest.mark.parametrize("brackets", ["'['", "'[[]'"])
def test_brackets_must_be_two_characters(tmp_path: Path, brackets: str) -> None:
    text = VALID.replace('brackets: "[]"', f"brackets: {brackets}")

    assert "brackets: must be exactly two characters" in _load_error(tmp_path, text)


def test_missing_effective_level_rule_stops(tmp_path: Path) -> None:
    text = VALID[: VALID.index("# Finds")]

    assert "effective_level: is missing" in _load_error(tmp_path, text)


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
            "log_levels: [WARN, ERROR]",
            "log_levels: [404]",
            "log_levels > entry 1: must be text; put it in quotes",
        ),
        (
            "log_levels: [WARN, ERROR]",
            "log_levels: WARN",
            "log_levels: must be a list in square brackets",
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
            "show:\n  case_sensitive: false\n  keywords: [out, critical, unknown, "
            "fault, broken]",
            "show: [out]",
            "show: must hold the names case_sensitive, keywords",
        ),
    ],
)
def test_other_mistakes_are_named(
    tmp_path: Path, old: str, new: str, problem: str
) -> None:
    assert problem in _load_error(tmp_path, VALID.replace(old, new))


def test_file_that_is_not_a_set_of_names_stops(tmp_path: Path) -> None:
    message = _load_error(tmp_path, "- must_show\n- show\n")

    assert "the file: must hold the names must_show, show, ignore" in message


def test_keyword_mistakes_are_reported_with_mistakes_elsewhere(
    tmp_path: Path,
) -> None:
    text = VALID.replace("ignore:", "ignroe:").replace("TimeOut", "404")

    message = _load_error(tmp_path, text)

    assert "ignroe: unknown name" in message
    assert "must_show > keywords > entry 3: 404 must be text" in message
