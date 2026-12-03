"""Checks that the synthetic fixtures cover what the example config describes."""

import re
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest
import yaml

FIXTURES = Path(__file__).parent / "fixtures"
PROCESS_AND_LEVEL = re.compile(r" proc=([a-z]+)\[\d+\] lvl=([A-Z]+) ")


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    text = (files("logiosa") / "data" / "example_config.yaml").read_text(
        encoding="utf-8"
    )
    loaded = yaml.safe_load(text)
    assert isinstance(loaded, dict)
    return loaded


def _log_lines(name: str) -> list[str]:
    return (FIXTURES / name).read_text(encoding="utf-8").splitlines()


def test_valid_fixture_uses_every_process_and_level(config: dict[str, Any]) -> None:
    found = [PROCESS_AND_LEVEL.search(log_line) for log_line in _log_lines("valid.txt")]
    assert all(found), "every valid log line has a process and a level"

    processes = {m.group(1) for m in found if m}
    levels = {m.group(2) for m in found if m}
    known = {p for module in config["modules"].values() for p in module["processes"]}

    assert processes == known
    assert levels == set(config["format"]["levels"])


def test_valid_fixture_has_log_lines_with_and_without_thread() -> None:
    log_lines = _log_lines("valid.txt")

    assert any(" thr=" in log_line for log_line in log_lines)
    assert any(" thr=" not in log_line for log_line in log_lines)


# An independent, hand-written description of a valid log line in the example
# format. It checks the fixtures without depending on the parser under test.
VALID_LOG_LINE = re.compile(
    r"@\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}"
    r" node=[a-z]+-\d{2}"
    r" proc=[a-z]+\[\d+\]"
    r" lvl=(TRACE|DEBUG|NOTE|WARN|FAIL)"
    r"( thr=[a-z0-9-]+)?"
    r" src=[a-z]+(\.[a-z]+)*"
    r" msg: .*"
)
TIMESTAMP_INSIDE = re.compile(r".+@\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} node=")
KINDS = {"truncated", "merged", "corrupt"}


@pytest.fixture(scope="module")
def expected() -> dict[str, dict[int, str]]:
    loaded = yaml.safe_load((FIXTURES / "expected.yaml").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_expected_kinds_are_known(expected: dict[str, dict[int, str]]) -> None:
    for entries in expected.values():
        for kind in entries.values():
            assert kind in KINDS or kind.startswith("format-error:"), kind


@pytest.mark.parametrize("name", sorted(p.name for p in FIXTURES.glob("*.txt")))
def test_log_lines_match_their_expected_kind(
    name: str, expected: dict[str, dict[int, str]]
) -> None:
    entries = expected.get(name, {})
    log_lines = (FIXTURES / name).read_text(encoding="utf-8").split("\n")
    if log_lines[-1] == "":
        log_lines.pop()

    for number in entries:
        assert 1 <= number <= len(log_lines), f"{name}:{number} does not exist"

    for number, log_line in enumerate(log_lines, start=1):
        kind = entries.get(number, "valid")
        where = f"{name}:{number} ({kind})"
        if kind == "valid":
            assert VALID_LOG_LINE.fullmatch(log_line), where
        elif kind == "merged":
            assert TIMESTAMP_INSIDE.match(log_line), where
        else:
            assert not VALID_LOG_LINE.fullmatch(log_line), where
