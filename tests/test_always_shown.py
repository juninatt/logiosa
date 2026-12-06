"""Critical findings and static findings are always shown (D-015).

Every mechanism that selects or hides log lines gets a case here.
"""

from pathlib import Path

import pytest

from logiosa.filtering import LogLineFilter
from logiosa.levels import LogLevelFinder
from logiosa.rules import (
    CriticalFlags,
    EffectiveLevelRule,
    FilteringRules,
    KeywordList,
    RulesError,
    load_filtering_rules,
)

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
  interrupted_log_line: {critical: true}
  incomplete_input: {critical: true}
effective_level:
  after: ": "
  brackets: "[]"
"""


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
    path = tmp_path / "filtering_rules.yaml"
    path.write_text(broken, encoding="utf-8")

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
    path = tmp_path / "filtering_rules.yaml"
    path.write_text(broken, encoding="utf-8")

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
        "t1 quillon: [NOTICE] bramble",
        "t1 quillon: [error] bramble",
        "t1 quillon: [ INFO] bramble",
        "t1 quillon: bramble [INFO]",
        "t1 quillon:[Info] bramble",
        "t1 quillon: [INFO bramble",
        "bramble",
        "",
    ],
)
def test_log_line_without_a_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_no_log_level


@pytest.mark.parametrize(
    "text",
    [
        "t1 quillon: [INFO] ERROR",
        "t1 quillon: [INFO] eRRoR",
        "t1 quillon: [INFO] (Warn)",
        "t1 quillon: [DEBUG] [INFO]",
        "t1 debug-quillon: [INFO] bramble",
        "t1 quillon: [NOTICE] warn",
    ],
)
def test_embedded_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_embedded_log_level


@pytest.mark.parametrize(
    "text",
    ["t1 quillon: INFO bramble", "t1 quillon: [INFO bramble", "t1 quillon: ERROR"],
)
def test_broken_effective_log_level_is_never_missed(text: str) -> None:
    assert _FINDER.find(text).has_no_log_level


# Deciding what is shown


_QUIET = CriticalFlags(
    missing_log_level=False,
    invalid_log_level=False,
    embedded_log_level=False,
    interrupted_log_line=False,
    incomplete_input=False,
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
        )
    )


_IGNORE_ALL = [
    KeywordList("ignore", ("quillon",), case_sensitive=True),
    KeywordList("ignore", ("QUILLON",), case_sensitive=False),
    KeywordList("ignore", ("quil",), case_sensitive=True, match_part_of_words=True),
]


@pytest.mark.parametrize("ignore", _IGNORE_ALL, ids=["exact", "any case", "part"])
@pytest.mark.parametrize(
    "text",
    [
        "t1 quillon: [INFO] TimeOut",
        "t1 quillon: TimeOut bramble",
        "t1 quillon [INFO] TimeOut",
    ],
    ids=["after the effective log level", "broken effective log level", "no :"],
)
def test_ignore_cannot_hide_a_critical_finding(ignore: KeywordList, text: str) -> None:
    decision = _filter(ignore).decide(text)

    assert decision.shown
    assert decision.critical
    assert decision.conflicts


@pytest.mark.parametrize("ignore", _IGNORE_ALL, ids=["exact", "any case", "part"])
@pytest.mark.parametrize(
    "text",
    [
        "t1 quillon: [] bramble",
        "t1 quillon bramble",
        "t1 quillon: [NOTICE] bramble",
        "t1 quillon: INFO bramble",
        "t1 quillon: NOTICE bramble",
        "t1 quillon: ERROR: bramble",
        "t1 quillon: bramble",
        "t1 quillon [NOTICE] bramble",
        "t1 quillon: [INFO] bramble error",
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
    ],
)
def test_ignore_cannot_hide_a_static_finding_without_the_critical_flag(
    ignore: KeywordList, text: str
) -> None:
    decision = _filter(ignore).decide(text)

    assert decision.shown
    assert not decision.critical
    assert decision.conflicts
