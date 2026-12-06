import gzip
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

import logiosa.io
from logiosa.io import (
    IncompleteInput,
    InputError,
    LogLine,
    SkippedDuplicate,
    read_log_lines,
    resolve_inputs,
    skip_duplicates,
)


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


def test_absolute_wildcard_pattern_gives_matching_files_sorted(tmp_path: Path) -> None:
    _write(tmp_path / "day-2.txt", b"")
    _write(tmp_path / "day-1.txt", b"")
    _write(tmp_path / "other.txt", b"")

    result = resolve_inputs([str(tmp_path / "day-*.txt")])

    assert result == [tmp_path / "day-1.txt", tmp_path / "day-2.txt"]


def test_relative_wildcard_pattern(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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


def test_last_log_line_without_line_ending_is_marked(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"first\r\nlast")

    lines = [item for item in read_log_lines(log_file) if isinstance(item, LogLine)]

    assert [line.line_ending for line in lines] == [True, False]


def test_invalid_utf8_and_nul_bytes_are_kept_readable(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"bad \xff byte\n\x00\x00\n")

    texts = _texts(log_file)

    assert texts == ["bad \ufffd byte", "\x00\x00"]


def test_invalid_utf8_and_nul_bytes_are_marked(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"bad \xff byte\n\x00\x00\ngood \xc3\xa5\n")

    lines = [item for item in read_log_lines(log_file) if isinstance(item, LogLine)]

    assert [line.broken_bytes for line in lines] == [True, True, False]


def test_reading_is_lazy(tmp_path: Path) -> None:
    log_file = _write(tmp_path / "a.txt", b"x\n")

    assert isinstance(read_log_lines(log_file), Iterator)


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

    *log_lines, incomplete = read_log_lines(log_file)

    assert log_lines, "the readable part is still read"
    assert all(isinstance(item, LogLine) for item in log_lines)
    assert isinstance(incomplete, IncompleteInput)
    assert incomplete.source == str(log_file)
    assert incomplete.line_no == len(log_lines)
    assert "damaged or incomplete" in incomplete.reason


def test_damaged_gzip_content_is_reported(tmp_path: Path) -> None:
    data = bytearray(gzip.compress(b"first\n" * 100))
    data[20:40] = b"\xff" * 20
    log_file = _write(tmp_path / "a.gz", bytes(data))

    assert isinstance(list(read_log_lines(log_file))[-1], IncompleteInput)


# zip


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def _mark_first_file_encrypted(archive: Path) -> None:
    """Set the encrypted flag of the first file, which zipfile cannot write."""
    data = bytearray(archive.read_bytes())
    data[6] |= 0x1  # flag in the local file header
    data[data.find(b"PK\x01\x02") + 8] |= 0x1  # flag in the central directory
    archive.write_bytes(bytes(data))


def test_zip_files_are_read_in_name_order(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "logs.zip", {"b.txt": b"second\n", "a.txt": b"first\n"})

    assert list(read_log_lines(archive)) == [
        LogLine("first", f"{archive}/a.txt", 1),
        LogLine("second", f"{archive}/b.txt", 1),
    ]


def test_zip_is_recognised_by_content_not_name(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "export.bin", {"a.txt": b"first\n"})

    assert _texts(archive) == ["first"]


def test_gzip_file_inside_zip_is_decompressed(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "logs.zip", {"a.log.gz": gzip.compress(b"first\n")})

    assert _texts(archive) == ["first"]


def test_folders_hidden_files_and_archive_metadata_are_skipped(tmp_path: Path) -> None:
    archive = _zip(
        tmp_path / "logs.zip",
        {
            "day/": b"",
            "day/a.txt": b"first\n",
            "day/.hidden": b"secret\n",
            "__MACOSX/day/._a.txt": b"metadata\n",
        },
    )

    assert _texts(archive) == ["first"]


def test_damaged_zip_archive_is_reported(tmp_path: Path) -> None:
    data = _zip(tmp_path / "ok.zip", {"a.txt": b"first\n" * 100}).read_bytes()
    archive = _write(tmp_path / "cut.zip", data[: len(data) // 2])

    assert list(read_log_lines(archive)) == [
        IncompleteInput(
            str(archive),
            0,
            "the zip archive is damaged or incomplete and could not be opened",
        )
    ]


def test_damaged_file_in_zip_is_reported_and_the_next_file_is_read(
    tmp_path: Path,
) -> None:
    archive = tmp_path / "logs.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as writer:
        writer.writestr("a.txt", b"first\n" * 2000)
        writer.writestr("b.txt", b"second\n")
    data = bytearray(archive.read_bytes())
    data[data.find(b"first")] = ord("F")  # breaks the checksum of a.txt
    archive.write_bytes(bytes(data))

    *log_lines, incomplete, last = read_log_lines(archive)

    # The checksum is checked when the last block is read, so the log lines
    # before that block are still read.
    assert log_lines, "the readable part is still read"
    assert isinstance(incomplete, IncompleteInput)
    assert incomplete.source == f"{archive}/a.txt"
    assert last == LogLine("second", f"{archive}/b.txt", 1)


def test_encrypted_file_in_zip_is_reported(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "logs.zip", {"a.txt": b"x\n", "b.txt": b"second\n"})
    _mark_first_file_encrypted(archive)

    items = list(read_log_lines(archive))

    assert items[0] == IncompleteInput(
        f"{archive}/a.txt", 0, "the file is encrypted and could not be read"
    )
    assert items[1] == LogLine("second", f"{archive}/b.txt", 1)


def test_zip_reads_the_same_log_lines_as_the_files(tmp_path: Path) -> None:
    contents = {"a.txt": b"one\r\ntwo\n", "b.txt": b"three\nfour"}
    files = [_write(tmp_path / name, data) for name, data in contents.items()]
    archive = _zip(tmp_path / "logs.zip", contents)

    from_zip = _texts(archive)
    from_files = [text for p in files for text in _texts(p)]

    assert from_zip == from_files


# display name


def test_given_source_name_is_shown_instead_of_the_path(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "tmp1234.zip", {"a.txt": b"first\n"})

    items = list(read_log_lines(archive, source="uploaded.zip"))

    assert items == [LogLine("first", "uploaded.zip/a.txt", 1)]


# skip_duplicates


def test_identical_files_are_read_once_and_reported(tmp_path: Path) -> None:
    first = _write(tmp_path / "day-1.txt", b"same\n")
    other = _write(tmp_path / "day-2.txt", b"other\n")
    copy = _write(tmp_path / "copy" / "day-1.txt", b"same\n")

    kept, skipped = skip_duplicates([first, other, copy])

    assert kept == [first, other]
    assert skipped == [SkippedDuplicate(copy, same_as=first)]


def test_files_of_equal_size_but_different_content_are_kept(tmp_path: Path) -> None:
    files = [_write(tmp_path / f"{n}.txt", b"%d\n" % n) for n in range(3)]

    assert skip_duplicates(files) == (files, [])


def test_hashing_is_only_needed_for_files_of_equal_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [_write(tmp_path / f"{n}.txt", b"x" * n) for n in range(1, 4)]
    hashed: list[Path] = []
    original = logiosa.io._sha256

    def spy(path: Path) -> str:
        hashed.append(path)
        return original(path)

    monkeypatch.setattr(logiosa.io, "_sha256", spy)

    assert skip_duplicates(files) == (files, [])
    assert hashed == []


def test_each_file_is_hashed_at_most_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [_write(tmp_path / f"{n}.txt", b"%d\n" % n) for n in range(5)]
    hashed: list[Path] = []
    original = logiosa.io._sha256

    def spy(path: Path) -> str:
        hashed.append(path)
        return original(path)

    monkeypatch.setattr(logiosa.io, "_sha256", spy)
    skip_duplicates(files)

    assert sorted(hashed) == files
