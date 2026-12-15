from dataclasses import replace

import pytest

from logiosa.filtering import Decision, LogLineFilter, Match
from logiosa.rules import (
    CriticalFlags,
    EffectiveLevelRule,
    FilteringRules,
    KeywordList,
    TimestampRule,
)

RULES = FilteringRules(
    must_show=KeywordList("must_show", ("TimeOut",), case_sensitive=True),
    show=KeywordList("show", ("timeout", "[slot 4]"), case_sensitive=True),
    ignore=KeywordList("ignore", ("bramble",), case_sensitive=True),
    accepted_log_levels=("DEBUG", "INFO", "WARN", "ERROR"),
    show_log_levels=("WARN",),
    critical=CriticalFlags(
        missing_log_level=True,
        invalid_log_level=True,
        embedded_log_level=False,
        invalid_timestamp=False,
        interrupted_log_line=True,
        missing_end_of_file=True,
        long_log_entry=True,
    ),
    effective_level=EffectiveLevelRule(": ", "[", "]"),
    timestamp=TimestampRule(1),
    end_of_file_keywords=KeywordList(
        "end_of_file_keywords", ("fetched",), case_sensitive=True
    ),
)


def _decide(text: str, rules: FilteringRules = RULES) -> Decision:
    return LogLineFilter(rules).decide(text)


def _keywords(
    name: str, *keywords: str, case: bool = True, part: bool = False
) -> KeywordList:
    return KeywordList(name, keywords, case_sensitive=case, match_part_of_words=part)


# What is shown


def test_log_line_that_nothing_selects_is_hidden() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [INFO] ready")

    assert not decision.shown
    assert decision.matches == ()


def test_must_show_makes_a_critical_finding() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [INFO] TimeOut")

    assert decision.shown
    assert decision.critical
    assert decision.matches == (Match("must_show", "TimeOut"),)


def test_show_makes_a_finding_whatever_the_log_level() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [DEBUG] timeout")

    assert decision.shown
    assert not decision.critical
    assert decision.matches == (Match("show", "timeout"),)


def test_ignore_hides_a_finding() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [DEBUG] timeout in bramble")

    assert not decision.shown
    assert decision.ignored == (Match("ignore", "bramble"),)
    assert decision.conflicts == ()


def test_show_log_levels_selects_by_effective_log_level() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [WARN] ready")

    assert decision.shown
    assert decision.matches == (Match("show_log_levels", "WARN"),)


def test_show_log_levels_wins_over_ignore_and_states_the_conflict() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [WARN] bramble ready")

    assert decision.shown
    assert decision.conflicts == (Match("ignore", "bramble"),)


def test_empty_show_log_levels_selects_nothing() -> None:
    rules = replace(RULES, show_log_levels=())

    assert not _decide("2026-01-01T08:00:01 quillon: [WARN] ready", rules).shown


def test_show_log_levels_compares_exactly() -> None:
    rules = replace(RULES, show_log_levels=("warn",))

    assert not _decide("2026-01-01T08:00:01 quillon: [WARN] ready", rules).shown


def test_every_match_is_stated() -> None:
    decision = _decide(
        "2026-01-01T08:00:01 quillon: [WARN] TimeOut, timeout, error and Error"
    )

    assert decision.matches == (
        Match("must_show", "TimeOut"),
        Match("show", "timeout"),
        Match("show_log_levels", "WARN"),
        Match("embedded_log_level", "error"),
        Match("embedded_log_level", "Error"),
    )


# Static rules and the critical flag


def test_log_line_without_a_log_level_is_shown_with_its_value() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [NOTICE] ready")

    assert decision.shown
    assert decision.critical
    assert decision.matches == (Match("invalid_log_level", "NOTICE"),)


def test_static_rule_without_the_critical_flag_is_shown_but_not_critical() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [INFO] retry after error")

    assert decision.shown
    assert not decision.critical
    assert decision.matches == (Match("embedded_log_level", "error"),)


def test_static_rule_with_the_critical_flag_makes_a_critical_finding() -> None:
    rules = replace(RULES, critical=replace(RULES.critical, embedded_log_level=True))

    assert _decide(
        "2026-01-01T08:00:01 quillon: [INFO] retry after error", rules
    ).critical


def test_log_line_without_a_readable_timestamp_is_shown_with_the_word() -> None:
    decision = _decide("2026-01-01T25:00:00 quillon: [INFO] ready")

    assert decision.shown
    assert not decision.critical
    assert decision.matches == (Match("invalid_timestamp", "2026-01-01T25:00:00"),)


def test_invalid_timestamp_with_the_critical_flag_makes_a_critical_finding() -> None:
    rules = replace(RULES, critical=replace(RULES.critical, invalid_timestamp=True))

    assert _decide("quillon: [INFO] ready", rules).critical


def test_interrupted_log_line_states_each_sign() -> None:
    decision = LogLineFilter(RULES).decide(
        "2026-01-01T08:00:01 quillon: [INFO] bram2026-01-01T08:00:02 quillon:",
        broken_bytes=True,
        line_ending=False,
    )

    assert decision.shown
    assert decision.critical
    assert decision.matches == (
        Match("interrupted_log_line", "second timestamp"),
        Match("interrupted_log_line", "broken bytes"),
        Match("interrupted_log_line", "no line ending"),
    )


def test_interrupted_log_line_without_the_critical_flag_is_a_static_finding() -> None:
    rules = replace(RULES, critical=replace(RULES.critical, interrupted_log_line=False))

    decision = LogLineFilter(rules).decide(
        "2026-01-01T08:00:01 quillon: [INFO] ready", line_ending=False
    )

    assert decision.shown
    assert not decision.critical


def test_error_is_not_a_critical_finding_by_itself() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: [ERROR] ready")

    assert not decision.critical
    assert not decision.shown


# Matching keywords


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("2026-01-01T08:00:01 quillon: [INFO] timeout", True),
        ("2026-01-01T08:00:01 quillon: [INFO] (timeout)", True),
        ("2026-01-01T08:00:01 quillon: [INFO] timeouts", False),
        ("2026-01-01T08:00:01 quillon: [INFO] Timeout", False),
        ("2026-01-01T08:00:01 quillon: [INFO] at [slot 4]", True),
        ("2026-01-01T08:00:01 quillon: [INFO] at x[slot 4]y", True),
    ],
)
def test_keywords_match_whole_words_with_the_same_letter_case(
    text: str, shown: bool
) -> None:
    assert _decide(text).shown is shown


def test_case_sensitive_false_matches_any_letter_case() -> None:
    rules = replace(RULES, show=_keywords("show", "timeout", case=False))

    decision = _decide("2026-01-01T08:00:01 quillon: [INFO] TIMEOUT", rules)

    assert decision.matches == (Match("show", "timeout"),)


def test_match_part_of_words_matches_inside_another_word() -> None:
    rules = replace(RULES, show=_keywords("show", "warn", part=True))

    assert _decide("2026-01-01T08:00:01 quillon: [INFO] a warning", rules).shown


def test_match_part_of_words_on_ignore_hides_more() -> None:
    rules = replace(RULES, ignore=_keywords("ignore", "bramb", part=True))

    assert not _decide(
        "2026-01-01T08:00:01 quillon: [INFO] timeout in bramble", rules
    ).shown


def test_keywords_do_not_match_in_a_found_effective_log_level() -> None:
    rules = replace(RULES, show=_keywords("show", "INFO"))

    assert not _decide("2026-01-01T08:00:01 quillon: [INFO] ready", rules).shown


def test_keywords_match_in_a_broken_effective_log_level() -> None:
    decision = _decide("2026-01-01T08:00:01 quillon: TimeOut ready")

    assert decision.critical
    assert Match("must_show", "TimeOut") in decision.matches


def test_every_keyword_of_a_list_that_matches_is_stated() -> None:
    rules = replace(RULES, show=_keywords("show", "time", "out", part=True))

    decision = _decide("2026-01-01T08:00:01 quillon: [INFO] timeout", rules)

    assert decision.matches == (Match("show", "time"), Match("show", "out"))


def test_empty_keyword_lists_match_nothing() -> None:
    rules = replace(
        RULES,
        must_show=_keywords("must_show"),
        show=_keywords("show"),
        ignore=_keywords("ignore"),
    )

    assert not _decide(
        "2026-01-01T08:00:01 quillon: [INFO] TimeOut timeout", rules
    ).shown


def test_case_sensitive_false_still_needs_the_keyword() -> None:
    rules = replace(RULES, show=_keywords("show", "timeout", case=False))

    assert not _decide(
        "2026-01-01T08:00:01 quillon: [INFO] TIMEOUTS ready", rules
    ).shown
    assert not _decide("2026-01-01T08:00:01 quillon: [INFO] ready", rules).shown


# Where each match stands on the log line, for colouring the HTML report


def _marked(text: str, match: Match) -> list[str]:
    return [text[start:end] for start, end in match.spans]


def test_keyword_positions_cover_every_occurrence() -> None:
    rules = replace(RULES, show=_keywords("show", "timeout", case=False))
    text = "2026-01-01T08:00:01 quillon: [INFO] Timeout, then TIMEOUT"

    (match,) = _decide(text, rules).matches

    assert _marked(text, match) == ["Timeout", "TIMEOUT"]


def test_keyword_positions_of_every_keyword_list() -> None:
    text = "2026-01-01T08:00:01 quillon: [INFO] TimeOut bramble timeout"
    decision = _decide(text)

    assert [_marked(text, match) for match in decision.matches] == [
        ["TimeOut"],
        ["timeout"],
    ]
    assert [_marked(text, match) for match in decision.ignored] == [["bramble"]]


def test_keyword_position_before_the_effective_log_level() -> None:
    text = "2026-01-01T08:00:01 timeout: [INFO] ready"

    (match,) = _decide(text).matches

    assert _marked(text, match) == ["timeout"]


def test_log_level_positions() -> None:
    selected = "2026-01-01T08:00:01 quillon: [WARN] ready"
    invalid = "2026-01-01T08:00:01 quillon: [NOTICE] ready"

    (level,) = _decide(selected).matches
    (value,) = _decide(invalid).matches

    assert _marked(selected, level) == ["[WARN]"]
    assert _marked(invalid, value) == ["[NOTICE]"]


def test_embedded_log_level_positions_are_grouped_by_value() -> None:
    text = "2026-01-01T08:00:01 quillon: [INFO] error, Warn, error"

    matches = _decide(text).matches

    assert matches == (
        Match("embedded_log_level", "error"),
        Match("embedded_log_level", "Warn"),
    )
    assert [_marked(text, match) for match in matches] == [
        ["error", "error"],
        ["Warn"],
    ]


def test_timestamp_positions() -> None:
    unreadable = "2026-13-01T08:00:01 quillon: [INFO] ready"
    interrupted = "2026-01-01T08:00:01 quillon: [INFO] re2026-01-01T08:00:02 q"

    (word,) = _decide(unreadable).matches
    (second,) = _decide(interrupted).matches

    assert _marked(unreadable, word) == ["2026-13-01T08:00:01"]
    assert _marked(interrupted, second) == ["2026-01-01T08:00:02"]


def test_matches_with_nothing_to_colour_have_no_positions() -> None:
    log_filter = LogLineFilter(RULES)

    missing = log_filter.decide("2026-01-01T08:00:01 quillon: ready")
    damaged = log_filter.decide(
        "2026-01-01T08:00:01 quillon: [INFO] ready",
        broken_bytes=True,
        line_ending=False,
    )

    assert [match.spans for match in missing.matches + damaged.matches] == [
        (),
        (),
        (),
    ]


def test_positions_are_not_compared() -> None:
    assert Match("show", "timeout", ((0, 7),)) == Match("show", "timeout")
