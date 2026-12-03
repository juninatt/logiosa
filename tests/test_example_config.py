"""Checks that the built-in example config is complete and consistent."""

import re
from importlib.resources import files
from typing import Any

import pytest
import yaml

EXPECTED_MODULES = {"core", "peripheral", "frontend", "agent", "system", "infra"}
STANDARD_LEVELS = {"DEBUG", "INFO", "WARN", "ERROR"}


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    text = (files("logiosa") / "data" / "example_config.yaml").read_text(
        encoding="utf-8"
    )
    loaded = yaml.safe_load(text)
    assert isinstance(loaded, dict)
    return loaded


def _fields(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the named fields in order, including those inside optional groups."""
    result: list[dict[str, Any]] = []
    for item in config["format"]["fields"]:
        group = item.get("optional", [item])
        result.extend(entry for entry in group if "name" in entry)
    return result


def test_required_fields_present_and_message_last(config: dict[str, Any]) -> None:
    names = [field["name"] for field in _fields(config)]

    assert "timestamp" in names
    assert names[-1] == "message"
    assert len(names) == len(set(names))


def test_every_level_value_maps_to_a_standard_level(config: dict[str, Any]) -> None:
    level_field = next(f for f in _fields(config) if f["name"] == "level")
    levels = config["format"]["levels"]

    assert set(level_field["values"]) == set(levels)
    assert set(levels.values()) <= STANDARD_LEVELS


def test_all_patterns_compile(config: dict[str, Any]) -> None:
    fmt = config["format"]
    patterns = [
        f["pattern"]
        for f in _fields(config)
        if "pattern" in f and f["name"] != "timestamp"
    ]
    patterns += [rule["pattern"] for rule in fmt["embedded_levels"]]
    patterns += [
        rule["continuation"] for rule in fmt["multiline"] if "continuation" in rule
    ]

    for pattern in patterns:
        re.compile(pattern)


def test_embedded_levels_use_standard_levels(config: dict[str, Any]) -> None:
    for rule in config["format"]["embedded_levels"]:
        assert set(rule["values"].values()) <= STANDARD_LEVELS
        assert "level" in re.compile(rule["pattern"]).groupindex


def test_modules_and_processes(config: dict[str, Any]) -> None:
    modules = config["modules"]
    processes = [p for module in modules.values() for p in module["processes"]]

    assert set(modules) == EXPECTED_MODULES
    assert len(processes) == len(set(processes)), "a process belongs to two modules"
    assert modules["infra"]["noise"] is True
