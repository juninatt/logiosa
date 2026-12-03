r"""Reading log input: turn files, directories and globs into a stream of log lines.

Reading is streamed: one log line is held in memory at a time, so the size of
the input does not matter. Log lines are split on ``\n`` only, and a trailing
``\r`` is removed, so files with Windows line endings read the same as files
with Unix line endings. Bytes that are not valid UTF-8 are replaced instead of
stopping the run, because corrupt log lines are reported as findings later.

Gzip files are recognised by their content, not their name, and are
decompressed while they are read. A gzip file that is damaged or ends early
does not stop the run: every log line that can be read is yielded, followed by
an `InputIssue` that later becomes a critical finding.
"""

import gzip
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import BufferedIOBase
from pathlib import Path

_GLOB_CHARACTERS = frozenset("*?[")
_GZIP_MAGIC = b"\x1f\x8b"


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


def read_log_lines(path: Path) -> Iterator[LogLine | InputIssue]:
    """Read a file as a stream of log lines.

    Args:
        path: The file to read.

    Yields:
        Each log line with its source and line number. An empty last line,
        left by a final line ending, is not yielded. If a gzip file is damaged
        or ends early, an `InputIssue` follows the last readable log line and
        reading of that file stops.
    """
    source = str(path)
    line_no = 0
    with _open_binary(path) as stream:
        try:
            for raw in stream:
                line_no += 1
                text = raw.decode("utf-8", errors="replace").removesuffix("\n")
                yield LogLine(text.removesuffix("\r"), source, line_no)
        except (gzip.BadGzipFile, EOFError, zlib.error):
            yield InputIssue(
                source,
                line_no,
                "the gzip file is damaged or incomplete; log lines after line "
                f"{line_no} could not be read",
            )


def _open_binary(path: Path) -> BufferedIOBase:
    """Open a file for reading bytes, decompressing it if it is gzip."""
    with path.open("rb") as probe:
        is_gzip = probe.read(len(_GZIP_MAGIC)) == _GZIP_MAGIC
    if is_gzip:
        return gzip.open(path, "rb")
    return path.open("rb")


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
