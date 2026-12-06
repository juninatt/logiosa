import pytest

from logiosa.levels import LogLevelFinder
from logiosa.rules import EffectiveLevelRule

ACCEPTED = ("DEBUG", "INFO", "WARN", "ERROR")
FINDER = LogLevelFinder(ACCEPTED, EffectiveLevelRule(": ", "[", "]"))


@pytest.mark.parametrize("level", ACCEPTED)
def test_finds_the_effective_level_after_the_first_separator(level: str) -> None:
    text = f"t1 quillon[7]: [{level}] bramble count 3"

    found = FINDER.find(text)

    assert found.effective_level == level
    assert found.value == level
    assert found.level_span == (15, 17 + len(level))
    assert text[15 : 17 + len(level)] == f"[{level}]"
    assert not found.has_no_log_level
    assert not found.has_embedded_log_level


def test_only_the_first_separator_counts() -> None:
    found = FINDER.find("t1 quillon: tidal: [INFO] bramble")

    assert found.effective_level is None
    assert found.value is None
    assert found.has_missing_log_level


def test_effective_level_must_stand_directly_after_the_separator() -> None:
    assert FINDER.find("t1 quillon:  [INFO] bramble").effective_level is None


@pytest.mark.parametrize(
    ("text", "value", "rule"),
    [
        ("t1 quillon: [NOTICE] bramble", "NOTICE", "invalid"),
        ("t1 quillon: [error] bramble", "error", "invalid"),
        ("t1 quillon: [Info] bramble", "Info", "invalid"),
        ("t1 quillon: [] bramble", "", "missing"),
        ("t1 quillon: [INFO bramble", "[INFO", "invalid"),
        ("t1 quillon: INFO bramble", "INFO", "invalid"),
        ("t1 quillon [Info] bramble", "Info", "invalid"),
        ("t1 quillon bramble", None, "missing"),
        ("", None, "missing"),
    ],
    ids=[
        "value not accepted",
        "lower case",
        "capital first letter",
        "empty brackets",
        "no closing bracket",
        "no brackets",
        "no separator",
        "nothing at all",
        "empty log line",
    ],
)
def test_log_line_without_an_accepted_value_has_no_log_level(
    text: str, value: str | None, rule: str
) -> None:
    found = FINDER.find(text)

    assert found.has_no_log_level
    assert found.effective_level is None
    assert found.value == value
    assert found.level_span is None
    assert found.has_missing_log_level is (rule == "missing")
    assert found.has_invalid_log_level is (rule == "invalid")


@pytest.mark.parametrize(
    ("message", "embedded"),
    [
        ("bramble ERROR", ("ERROR",)),
        ("bramble error", ("error",)),
        ("bramble Error", ("Error",)),
        ("bramble eRRoR", ("eRRoR",)),
        ("info and Warn", ("info", "Warn")),
        ("[ERROR] twice", ("ERROR",)),
        ("bramble (debug) 42", ("debug",)),
        ("bramble=warn,", ("warn",)),
    ],
)
def test_finds_an_embedded_log_level_anywhere_else(
    message: str, embedded: tuple[str, ...]
) -> None:
    found = FINDER.find(f"t1 quillon: [INFO] {message}")

    assert found.effective_level == "INFO"
    assert found.embedded_log_levels == embedded
    assert found.has_embedded_log_level


def test_a_log_level_before_the_effective_level_is_an_embedded_log_level() -> None:
    found = FINDER.find("t1 info-quillon: [DEBUG] bramble")

    assert found.effective_level == "DEBUG"
    assert found.embedded_log_levels == ("info",)


@pytest.mark.parametrize(
    "message",
    ["three errors", "a warning", "BRAMBLEDEBUG", "error_code", "error42", "infos"],
)
def test_a_log_level_inside_another_word_is_not_an_embedded_log_level(
    message: str,
) -> None:
    assert FINDER.find(f"t1 quillon: [INFO] {message}").embedded_log_levels == ()


@pytest.mark.parametrize("value", ["error", "NOTICE", "Warn", "INFO bramble"])
def test_the_place_of_the_effective_level_never_holds_an_embedded_log_level(
    value: str,
) -> None:
    found = FINDER.find(f"t1 quillon: [{value}] bramble")

    assert found.embedded_log_levels == ()


def test_embedded_log_level_is_found_on_a_log_line_without_a_log_level() -> None:
    found = FINDER.find("t1 quillon: [NOTICE] bramble error")

    assert found.has_no_log_level
    assert found.embedded_log_levels == ("error",)


def test_only_accepted_log_levels_are_searched_for() -> None:
    finder = LogLevelFinder(("ERROR",), EffectiveLevelRule(": ", "[", "]"))

    found = finder.find("t1 quillon: [ERROR] info warning debug")

    assert found.embedded_log_levels == ()


def test_other_separator_and_brackets_from_filtering_rules() -> None:
    finder = LogLevelFinder(ACCEPTED, EffectiveLevelRule(" | ", "<", ">"))

    found = finder.find("t1 | <WARN> bramble: [ERROR]")

    assert found.effective_level == "WARN"
    assert found.embedded_log_levels == ("ERROR",)


@pytest.mark.parametrize(
    ("text", "embedded"),
    [
        ("t1 quillon: INFO bramble", ()),
        ("t1 quillon: [INFO bramble", ()),
        ("t1 quillon: INFO", ()),
        ("t1 quillon: [bramble error", ("error",)),
    ],
)
def test_broken_effective_log_level_ends_at_the_next_space(
    text: str, embedded: tuple[str, ...]
) -> None:
    found = FINDER.find(text)

    assert found.has_invalid_log_level
    assert found.value == text.split(": ", 1)[1].split(" ")[0]
    assert found.embedded_log_levels == embedded


@pytest.mark.parametrize(
    ("text", "level", "embedded"),
    [
        ("t1 quillon [INFO] bramble", "INFO", ()),
        ("t1 quillon[7] [INFO] bramble", "INFO", ()),
        ("t1 quillon bramble [ERROR] info", "ERROR", ("info",)),
        ("t1 quillon [error] [WARN] bramble", "WARN", ("error",)),
        ("t1 quillon:[INFO] bramble", "INFO", ()),
    ],
)
def test_without_the_separator_the_first_accepted_brackets_hold_the_level(
    text: str, level: str, embedded: tuple[str, ...]
) -> None:
    found = FINDER.find(text)

    assert found.effective_level == level
    assert found.embedded_log_levels == embedded


def test_without_the_separator_the_first_letter_brackets_are_invalid() -> None:
    found = FINDER.find("t1 quillon[7] [NOTICE] bramble error")

    assert found.has_invalid_log_level
    assert found.value == "NOTICE"
    assert found.embedded_log_levels == ("error",)


@pytest.mark.parametrize(
    ("text", "value", "rule"),
    [
        ("t1 quillon: INFO ready", "INFO", "invalid"),
        ("t1 quillon: error ready", "error", "invalid"),
        ("t1 quillon: [INFO ready", "[INFO", "invalid"),
        ("t1 quillon: NOTICE ready", "NOTICE", "invalid"),
        ("t1 quillon: ERROR: disk full", "ERROR:", "invalid"),
        ("t1 quillon: NOTICE, ready", "NOTICE,", "invalid"),
        ("t1 quillon: ready.", None, "missing"),
        ("t1 quillon: ready", None, "missing"),
        ("t1 quillon: bramble INFO", None, "missing"),
        ("t1 quillon:  [INFO] ready", None, "missing"),
        ("t1 quillon [NOTICE] ready", "NOTICE", "invalid"),
        ("t1 quillon [error] ready", "error", "invalid"),
        ("t1 quillon[7] ready", None, "missing"),
        ("t1 quillon[7] [NOTICE] ready", "NOTICE", "invalid"),
        ("t1 quillon [slot 4] ready", None, "missing"),
        ("t1 quillon ready", None, "missing"),
    ],
)
def test_missing_and_invalid_log_levels_are_told_apart(
    text: str, value: str | None, rule: str
) -> None:
    found = FINDER.find(text)

    assert found.value == value
    assert found.has_missing_log_level is (rule == "missing")
    assert found.has_invalid_log_level is (rule == "invalid")


def test_without_the_separator_accepted_brackets_come_first() -> None:
    assert FINDER.find("t1 quillon [slot] [INFO] ready").effective_level == "INFO"


def test_an_ordinary_word_after_the_separator_is_searched() -> None:
    found = FINDER.find("t1 quillon: bramble INFO")

    assert found.has_missing_log_level
    assert found.embedded_log_levels == ("INFO",)
