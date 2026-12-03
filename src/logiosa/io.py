r"""Reading log input: turn files, directories and globs into a stream of log lines.

Reading is streamed: one log line is held in memory at a time, so the size of
the input does not matter. Log lines are split on ``\n`` only, and a trailing
``\r`` is removed, so files with Windows line endings read the same as files
with Unix line endings. Bytes that are not valid UTF-8 are replaced instead of
stopping the run, because corrupt log lines are reported as findings later.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

_GLOB_CHARACTERS = frozenset("*?[")


class InputError(Exception):
    """Raised when an input path or pattern does not point to any file."""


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


def read_log_lines(path: Path) -> Iterator[LogLine]:
    """Read a file as a stream of log lines.

    Args:
        path: The file to read.

    Yields:
        Each log line with its source and line number. An empty last line,
        left by a final line ending, is not yielded.
    """
    source = str(path)
    with path.open("rb") as stream:
        for line_no, raw in enumerate(stream, start=1):
            text = raw.decode("utf-8", errors="replace").removesuffix("\n")
            yield LogLine(text.removesuffix("\r"), source, line_no)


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
