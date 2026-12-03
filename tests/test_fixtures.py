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
KINDS = {"truncated", "merged", "corrupt", "continuation", "several-levels"}
VALID_KINDS = {"valid", "several-levels"}
STANDARD_LEVELS = {"DEBUG", "INFO", "WARN", "ERROR"}


@pytest.fixture(scope="module")
def expected() -> dict[str, dict[int, str]]:
    loaded = yaml.safe_load((FIXTURES / "expected.yaml").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_expected_kinds_are_known(expected: dict[str, dict[int, str]]) -> None:
    for entries in expected.values():
        for kind in entries.values():
            prefix, _, value = kind.partition(":")
            if prefix == "embedded":
                assert value in STANDARD_LEVELS, kind
            else:
                assert kind in KINDS or prefix == "format-error", kind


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
        if kind in VALID_KINDS or kind.startswith("embedded:"):
            assert VALID_LOG_LINE.fullmatch(log_line), where
        elif kind == "merged":
            assert TIMESTAMP_INSIDE.match(log_line), where
        else:
            assert not VALID_LOG_LINE.fullmatch(log_line), where


def test_embedded_level_rule_matches_exactly_the_marked_log_lines(
    config: dict[str, Any], expected: dict[str, dict[int, str]]
) -> None:
    rule = config["format"]["embedded_levels"][0]
    pattern = re.compile(rule["pattern"])
    entries = expected["embedded_levels.txt"]

    for number, log_line in enumerate(_log_lines("embedded_levels.txt"), start=1):
        message = log_line.split(" msg: ", 1)[1]
        match = (
            pattern.match(message) if f"proc={rule['process']}[" in log_line else None
        )
        kind = entries.get(number, "valid")
        if kind.startswith("embedded:"):
            assert match, number
            assert rule["values"][match.group("level")] == kind.split(":")[1]
        else:
            assert match is None, number


def test_continuation_rule_matches_stack_trace_log_lines(
    config: dict[str, Any],
) -> None:
    rule = next(r for r in config["format"]["multiline"] if "continuation" in r)
    pattern = re.compile(rule["continuation"])
    log_lines = _log_lines("multiline.txt")

    assert all(pattern.match(log_line) for log_line in log_lines[2:8])
    assert not any(pattern.match(log_line) for log_line in log_lines[:2])


def test_incident_evidence_points_to_the_right_log_lines() -> None:
    loaded = yaml.safe_load(
        (FIXTURES / "incident_findings.yaml").read_text(encoding="utf-8")
    )
    log_lines = _log_lines("incident.txt")
    entries = loaded["findings"] + loaded["suspicious"]

    for entry in entries:
        for evidence in entry["evidence"]:
            log_line = log_lines[evidence["line"] - 1]
            assert evidence["contains"] in log_line, (entry["type"], evidence)


def test_incident_covers_every_finding_type() -> None:
    loaded = yaml.safe_load(
        (FIXTURES / "incident_findings.yaml").read_text(encoding="utf-8")
    )

    assert {f["type"] for f in loaded["findings"]} == {
        "error-state",
        "component-missing",
        "operational-while-required-down",
        "starts-in-window",
        "unexpected-version",
        "update-error",
        "truncated",
    }
    assert {s["type"] for s in loaded["suspicious"]} == {
        "error-level",
        "unknown-process",
        "keyword",
    }


def test_every_fixture_file_is_described_in_the_readme() -> None:
    readme = (FIXTURES / "README.md").read_text(encoding="utf-8")
    names = [p.name for p in FIXTURES.iterdir() if p.suffix in {".txt", ".yaml"}]

    for name in names:
        assert f"`{name}`" in readme, f"{name} is missing from the fixtures README"
