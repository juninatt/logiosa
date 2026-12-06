"""Critical findings and static findings are always shown (D-015).

Every mechanism that selects or hides log lines gets a case here.
"""

from pathlib import Path

import pytest

from logiosa.rules import RulesError, load_filtering_rules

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
log_levels: []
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
