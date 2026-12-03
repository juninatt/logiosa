r"""Reading log input: turn files, directories and globs into a stream of log lines.

Reading is streamed: one log line is held in memory at a time, so the size of
the input does not matter. Log lines are split on ``\n`` only, and a trailing
``\r`` is removed, so files with Windows line endings read the same as files
with Unix line endings. Bytes that are not valid UTF-8 are replaced instead of
stopping the run, because corrupt log lines are reported as findings later.

Gzip files are recognised by their content, not their name, and are
decompressed while they are read. Zip archives are also recognised by their
content; every file inside them is read in turn, without unpacking anything
to disk. Compressed data that is damaged or ends early does not stop the run:
every log line that can be read is yielded, followed by an `InputIssue` that
later becomes a critical finding.
"""

import gzip
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from typing import IO

_GLOB_CHARACTERS = frozenset("*?[")
_GZIP_MAGIC = b"\x1f\x8b"
_ZIP_MAGIC = b"PK\x03\x04"
_ZIP_ENCRYPTED = 0x1  # general purpose flag bit for an encrypted file


class InputError(Exception):
    """Raised when the input cannot be read.

    For example, a path that does not exist or a pattern that matches no file.
    """


@dataclass(frozen=True, slots=True)
class LogLine:
    """One log line as read from the input, before any parsing.

    Attributes:
        text: The log line without its line ending.
        source: The file the log line was read from, as shown to the user.
        line_no: The 1-based line number within that file.
    """

    text: str
    source: str
    line_no: int


@dataclass(frozen=True, slots=True)
class InputIssue:
    """A file that could not be read to the end.

    The log lines before the problem are still read and analysed. The issue
    is reported as a critical finding, so nobody reads the results without
    knowing that part of the input is missing.

    Attributes:
        source: The file that could not be read to the end.
        line_no: The number of the last log line that was read, or 0.
        reason: What went wrong, in words meant for the user.
    """

    source: str
    line_no: int
    reason: str


def resolve_inputs(specs: Iterable[str]) -> list[Path]:
    """Expand files, directories and glob patterns into a list of files.

    A directory contributes the files directly inside it, sorted by name and
    without hidden files. A glob contributes its matches, sorted by name. The
    same file given twice is listed once, in the place it was first given.

    Args:
        specs: Paths to files or directories, or glob patterns.

    Returns:
        The files to read, in order.

    Raises:
        InputError: If a path does not exist or a pattern matches no file.
    """
    files: list[Path] = []
    seen: set[Path] = set()
    for spec in specs:
        for path in _expand(spec):
            key = path.resolve()
            if key not in seen:
                seen.add(key)
                files.append(path)
    return files


@dataclass(frozen=True, slots=True)
class SkippedDuplicate:
    """A file left out because its content is identical to an earlier file.

    Attributes:
        path: The file that was left out.
        same_as: The earlier file with the same content, which is read.
    """

    path: Path
    same_as: Path


def skip_duplicates(paths: Iterable[Path]) -> tuple[list[Path], list[SkippedDuplicate]]:
    """Leave out files whose bytes are identical to an earlier file.

    The same log is often given twice, for example as a copy in another folder,
    which would count every event twice. Only files of equal size are hashed,
    so in the usual case no file is read here at all.

    Args:
        paths: The files to read, in order.

    Returns:
        The files to read, in their original order, and the files left out,
        each with the earlier file it duplicates.
    """
    kept: list[Path] = []
    skipped: list[SkippedDuplicate] = []
    kept_by_size: dict[int, list[Path]] = {}
    digests: dict[Path, str] = {}

    def digest(path: Path) -> str:
        # Each file is hashed at most once, and only when a file of the same
        # size turns up.
        if path not in digests:
            digests[path] = _sha256(path)
        return digests[path]

    for path in paths:
        same_size = kept_by_size.setdefault(path.stat().st_size, [])
        original = next((e for e in same_size if digest(e) == digest(path)), None)
        if original is None:
            same_size.append(path)
            kept.append(path)
        else:
            skipped.append(SkippedDuplicate(path, same_as=original))
    return kept, skipped


def read_log_lines(
    path: Path, source: str | None = None
) -> Iterator[LogLine | InputIssue]:
    """Read a file as a stream of log lines.

    A zip archive is read file by file, in name order. Each file inside it is
    shown as ``archive.zip/name``, and may itself be gzip-compressed.

    Args:
        path: The file to read.
        source: The name shown to the user; the path when not given. Used
            for buffered stdin, whose temporary file name means nothing.

    Yields:
        Each log line with its source and line number. An empty last line,
        left by a final line ending, is not yielded. If compressed data is
        damaged or ends early, an `InputIssue` follows the last readable log
        line of that file, and reading continues with the next file.
    """
    with path.open("rb") as probe:
        is_zip = probe.read(len(_ZIP_MAGIC)) == _ZIP_MAGIC
    name = str(path) if source is None else source
    if is_zip:
        yield from _read_zip(path, name)
    else:
        yield from _read_file(name, lambda: path.open("rb"))


@contextmanager
def buffered_stdin(stream: IO[bytes] | None = None) -> Iterator[Path]:
    """Copy standard input to a temporary file so it can be read twice.

    Validation reads all input before the analysis reads it again, and stdin
    can only be read once. The copy is made in chunks, so memory use stays
    flat. The temporary file is created with private permissions in the
    user's own temporary directory, and is deleted when the block ends, also
    after an error, because it holds log content.

    Args:
        stream: The stream to copy; ``sys.stdin.buffer`` when not given.

    Yields:
        The path of the temporary file. Read it with ``source="<stdin>"``.
    """
    handle, name = tempfile.mkstemp(prefix="logiosa-stdin-")
    path = Path(name)
    try:
        with os.fdopen(handle, "wb") as copy:
            shutil.copyfileobj(sys.stdin.buffer if stream is None else stream, copy)
        yield path
    finally:
        path.unlink(missing_ok=True)


def _read_zip(path: Path, name: str) -> Iterator[LogLine | InputIssue]:
    """Read every file inside a zip archive, in name order."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        yield InputIssue(
            name,
            0,
            "the zip archive is damaged or incomplete and could not be opened",
        )
        return

    with archive:
        for info in sorted(archive.infolist(), key=lambda info: info.filename):
            if info.is_dir() or _is_hidden_member(info.filename):
                continue
            source = f"{name}/{info.filename}"
            if info.flag_bits & _ZIP_ENCRYPTED:
                yield InputIssue(
                    source, 0, "the file is encrypted and could not be read"
                )
                continue
            yield from _read_file(source, partial(archive.open, info))


def _read_file(
    source: str, open_raw: Callable[[], IO[bytes]]
) -> Iterator[LogLine | InputIssue]:
    """Read one file, plain or gzip-compressed, as a stream of log lines.

    Args:
        source: The name of the file as shown to the user.
        open_raw: Opens the file's raw bytes; called once to detect gzip and
            once to read.

    Yields:
        Each log line, and an `InputIssue` if compressed data is damaged.
    """
    line_no = 0
    try:
        with open_raw() as probe:
            is_gzip = probe.read(len(_GZIP_MAGIC)) == _GZIP_MAGIC
        with open_raw() as raw:
            stream: IO[bytes] | gzip.GzipFile = (
                gzip.GzipFile(fileobj=raw) if is_gzip else raw
            )
            for chunk in stream:
                line_no += 1
                text = chunk.decode("utf-8", errors="replace").removesuffix("\n")
                yield LogLine(text.removesuffix("\r"), source, line_no)
    except (gzip.BadGzipFile, zipfile.BadZipFile, EOFError, zlib.error):
        yield InputIssue(
            source,
            line_no,
            "the compressed data is damaged or incomplete; log lines after "
            f"line {line_no} could not be read",
        )


def _is_hidden_member(name: str) -> bool:
    """Tell whether a file in a zip archive is hidden or archive metadata."""
    parts = PurePosixPath(name).parts
    return any(part.startswith(".") or part == "__MACOSX" for part in parts)


def _sha256(path: Path) -> str:
    """Hash a file's bytes in chunks, so large files need little memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _expand(spec: str) -> list[Path]:
    """Expand one input spec into the files it names."""
    if _GLOB_CHARACTERS & set(spec):
        matches = sorted(p for p in _glob(spec) if p.is_file())
        if not matches:
            raise InputError(f"no file matches the pattern: {spec}")
        return matches

    path = Path(spec)
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(
            p for p in path.iterdir() if p.is_file() and not p.name.startswith(".")
        )
    raise InputError(f"no such file or directory: {spec}")


def _glob(spec: str) -> Iterator[Path]:
    """Glob a pattern that may be absolute, such as ``C:/logs/*.txt``."""
    parts = Path(spec).parts
    first = next(i for i, part in enumerate(parts) if _GLOB_CHARACTERS & set(part))
    base = Path(*parts[:first]) if first else Path()
    return base.glob(str(Path(*parts[first:])))
