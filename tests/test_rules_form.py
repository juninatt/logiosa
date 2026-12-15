"""Reading and writing the rule fields of lo ui, with invented rule files."""

import dataclasses
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from logiosa.rules import RulesError, load_filtering_rules
from logiosa.rules_form import KeywordField, parse_keywords, read_form, write_form

FIXTURES = Path(__file__).parent / "fixtures" / "dynamic"


@pytest.fixture
def path(tmp_path: Path) -> Path:
    for name in ("filtering_rules.yaml", "log_format.yaml"):
        shutil.copy(FIXTURES / name, tmp_path / name)
    return tmp_path / "filtering_rules.yaml"


@pytest.mark.parametrize(
    ("text", "entries"),
    [
        ("timeout", ["timeout"]),
        ("  failed ,FAILED  ", [["failed", "FAILED"]]),
        ('"retry, giving up"', ["retry, giving up"]),
        ('"say ""hi"""', ['say "hi"']),
        ('new, "a, b"\n\n slow ', [["new", "a, b"], "slow"]),
        ('" padded "', [" padded "]),
    ],
)
def test_keyword_text_is_read_into_entries(text: str, entries: list[object]) -> None:
    assert parse_keywords("show", text) == (entries, [])


@pytest.mark.parametrize(
    ("text", "mistake"),
    [
        ("a\nb, ", "show > keywords > entry 2: a keyword must not be empty"),
        ('"open', "show > keywords > entry 1: a quote is not closed"),
        ('"a" b', "show > keywords > entry 1: a comma must follow the closing quote"),
        ('a"b', "show > keywords > entry 1: a quote must start the keyword"),
    ],
)
def test_keyword_text_mistakes_are_named(text: str, mistake: str) -> None:
    assert parse_keywords("show", text)[1] == [mistake]


def test_unchanged_fields_leave_the_file_as_it_was(path: Path) -> None:
    before = path.read_bytes()

    write_form(path, read_form(path))

    assert path.read_bytes() == before


def test_crlf_line_endings_are_kept(path: Path) -> None:
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    form = read_form(path)
    form.lists["show"] = KeywordField(False, False, "timeout\nslow")

    write_form(path, form)

    content = path.read_bytes()
    assert b"keywords: [timeout, slow]\r\n" in content
    assert b"\n" not in content.replace(b"\r\n", b"")


def test_static_rules_are_added_when_the_file_has_none(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    path.write_text(text[: text.index("static_rules:")], encoding="utf-8")
    form = dataclasses.replace(read_form(path), max_lines=300)

    write_form(path, form)

    assert path.read_text(encoding="utf-8").endswith(
        "static_rules:\n  long_log_entry: {max_lines: 300}\n"
    )
    assert load_filtering_rules(path).rules.max_entry_lines == 300


def test_a_mistake_writes_nothing_and_keeps_no_copy(path: Path) -> None:
    before = path.read_bytes()
    form = read_form(path)
    form.lists["ignore"] = KeywordField(True, False, '"open')

    with pytest.raises(RulesError, match="a quote is not closed"):
        write_form(path, form)

    assert path.read_bytes() == before
    assert not (path.parent / "rules_history").exists()


def test_a_file_the_run_would_refuse_is_never_written(path: Path) -> None:
    before = path.read_bytes()
    form = dataclasses.replace(read_form(path), max_lines=0)

    with pytest.raises(RulesError, match="max_lines"):
        write_form(path, form)

    assert path.read_bytes() == before
    assert not (path.parent / "rules_history").exists()


def test_copies_in_the_same_second_never_overwrite_each_other(path: Path) -> None:
    now = datetime(2026, 1, 1, 8, 0, 0, tzinfo=UTC)
    form = read_form(path)

    first = write_form(path, form, now)
    second = write_form(path, form, now)

    assert first.name == "filtering_rules.2026-01-01T08-00-00.yaml"
    assert second.name == "filtering_rules.2026-01-01T08-00-00_2.yaml"
    assert sorted([second.name, first.name]) == [first.name, second.name]
