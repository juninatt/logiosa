"""Critical findings and static findings are always shown (D-015).

Every mechanism that selects or hides log lines gets a case here.
"""

from pathlib import Path

import pytest

from logiosa.levels import LogLevelFinder
from logiosa.rules import EffectiveLevelRule, RulesError, load_filtering_rules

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
  no_log_level: {critical: true}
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
            RULES.replace("no_log_level: {critical: true}", "no_log_level: {}"),
            None,
        ),
        (
            RULES.replace("no_log_level: {critical: true}", ""),
            None,
        ),
        (
            RULES.replace("{critical: true}", "{critcal: false}", 1),
            "critcal: unknown name",
        ),
        (
            RULES.replace("no_log_level:", "no_log_levle:"),
            "no_log_levle: unknown name",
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
        assert loaded.rules.critical.no_log_level is True
        assert any("no_log_level: critical is missing" in w for w in loaded.warnings)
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
