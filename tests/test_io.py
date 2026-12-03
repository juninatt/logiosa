from collections.abc import Iterator
from pathlib import Path

import pytest

from logiosa.io import InputError, LogLine, read_log_lines, resolve_inputs

FIXTURES = Path(__file__).parent / "fixtures"


def _write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# resolve_inputs


def test_file_is_returned_as_is(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"x\n")

    assert resolve_inputs([str(log_file)]) == [log_file]


def test_directory_gives_its_files_sorted_without_hidden_files(tmp_path: Path) -> None:
    _write(tmp_path / "b.txt", b"")
    _write(tmp_path / "a.txt", b"")
    _write(tmp_path / ".hidden", b"")
    _write(tmp_path / "sub" / "c.txt", b"")

    assert resolve_inputs([str(tmp_path)]) == [tmp_path / "a.txt", tmp_path / "b.txt"]


def test_absolute_glob_gives_matching_files_sorted(tmp_path: Path) -> None:
    _write(tmp_path / "day-2.txt", b"")
    _write(tmp_path / "day-1.txt", b"")
    _write(tmp_path / "other.txt", b"")

    result = resolve_inputs([str(tmp_path / "day-*.txt")])

    assert result == [tmp_path / "day-1.txt", tmp_path / "day-2.txt"]


def test_relative_glob(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write(tmp_path / "logs" / "a.txt", b"")
    monkeypatch.chdir(tmp_path)

    assert resolve_inputs(["logs/*.txt"]) == [Path("logs/a.txt")]


def test_same_file_twice_is_listed_once(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"")

    assert resolve_inputs([str(log_file), str(tmp_path)]) == [log_file]


@pytest.mark.parametrize("spec", ["missing.txt", "missing-*.txt"])
def test_nothing_found_is_an_error(tmp_path: Path, spec: str) -> None:
    with pytest.raises(InputError, match="missing"):
        resolve_inputs([str(tmp_path / spec)])


# read_log_lines


def test_reads_log_lines_with_source_and_line_number(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"first\nsecond\n")

    assert list(read_log_lines(log_file)) == [
        LogLine("first", str(log_file), 1),
        LogLine("second", str(log_file), 2),
    ]


def test_windows_line_endings_are_removed(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"first\r\nsecond\r\n")

    assert [line.text for line in read_log_lines(log_file)] == ["first", "second"]


def test_carriage_return_inside_a_log_line_does_not_split_it(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"a\rb\n")

    assert [line.text for line in read_log_lines(log_file)] == ["a\rb"]


def test_last_log_line_without_line_ending_is_read(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"first\nlast")

    assert [line.text for line in read_log_lines(log_file)] == ["first", "last"]


def test_invalid_utf8_and_nul_bytes_are_kept_readable(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"bad \xff byte\n\x00\x00\n")

    texts = [line.text for line in read_log_lines(log_file)]

    assert texts == ["bad \ufffd byte", "\x00\x00"]


def test_reading_is_lazy(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"x\n")

    assert isinstance(read_log_lines(log_file), Iterator)


def test_reads_every_log_line_of_a_fixture() -> None:
    log_lines = list(read_log_lines(FIXTURES / "valid.txt"))

    assert len(log_lines) == 12
    assert log_lines[0].text.startswith("@2026-03-14 09:26:53.589 ")
