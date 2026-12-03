import gzip
from collections.abc import Iterator
from pathlib import Path

import pytest

from logiosa.io import (
    InputError,
    InputIssue,
    LogLine,
    read_log_lines,
    resolve_inputs,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _texts(path: Path) -> list[str]:
    """Read a file and return the text of its log lines only."""
    return [item.text for item in read_log_lines(path) if isinstance(item, LogLine)]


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

    assert _texts(log_file) == ["first", "second"]


def test_carriage_return_inside_a_log_line_does_not_split_it(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"a\rb\n")

    assert _texts(log_file) == ["a\rb"]


def test_last_log_line_without_line_ending_is_read(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"first\nlast")

    assert _texts(log_file) == ["first", "last"]


def test_invalid_utf8_and_nul_bytes_are_kept_readable(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"bad \xff byte\n\x00\x00\n")

    texts = _texts(log_file)

    assert texts == ["bad \ufffd byte", "\x00\x00"]


def test_reading_is_lazy(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"x\n")

    assert isinstance(read_log_lines(log_file), Iterator)


def test_reads_every_log_line_of_a_fixture() -> None:
    texts = _texts(FIXTURES / "valid.txt")

    assert len(texts) == 12
    assert texts[0].startswith("@2026-03-14 09:26:53.589 ")


# gzip


def test_gzip_file_is_decompressed_while_read(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.log.gz", gzip.compress(b"first\r\nsecond\n"))

    assert list(read_log_lines(log_file)) == [
        LogLine("first", str(log_file), 1),
        LogLine("second", str(log_file), 2),
    ]


def test_gzip_is_recognised_by_content_not_name(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "rotated.1", gzip.compress(b"first\n"))

    assert _texts(log_file) == ["first"]


def test_incomplete_gzip_keeps_what_can_be_read_and_reports_it(
    tmp_path: Path,
) -> None:
    data = gzip.compress(b"".join(b"log line %d\n" % n for n in range(5000)))
    log_file = _write(tmp_path / "a.gz", data[: len(data) // 2])

    *log_lines, issue = read_log_lines(log_file)

    assert log_lines, "the readable part is still read"
    assert all(isinstance(item, LogLine) for item in log_lines)
    assert isinstance(issue, InputIssue)
    assert issue.source == str(log_file)
    assert issue.line_no == len(log_lines)
    assert "damaged or incomplete" in issue.reason


def test_damaged_gzip_content_is_reported(tmp_path: Path) -> None:
    data = bytearray(gzip.compress(b"first\n" * 100))
    data[20:40] = b"\xff" * 20
    log_file = _write(tmp_path / "a.gz", bytes(data))

    assert isinstance(list(read_log_lines(log_file))[-1], InputIssue)


def test_reads_a_gzipped_fixture(tmp_path: Path) -> None:
    data = (FIXTURES / "valid.txt").read_bytes()
    log_file = _write(tmp_path / "valid.txt.gz", gzip.compress(data))

    assert len(list(read_log_lines(log_file))) == 12
