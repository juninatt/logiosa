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
