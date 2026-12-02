"""Block commits that would leak secrets, real logs or private identifiers.

Used as a pre-commit hook in two modes:

* ``leakguard.py FILE...``             scan files about to be committed
* ``leakguard.py --commit-msg FILE``   scan the commit message

Generic patterns live in this file. Project-private patterns live in the
untracked ``.leakguard.local`` (one regular expression per line, matched
case-insensitively; blank lines and lines starting with ``#`` are ignored).

A line containing ``leakguard: allow`` is exempt from the generic patterns
(for documented examples); private patterns always apply. Only the standard
library is used so the hook runs with any Python 3.11+.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ALLOW_MARKER = "leakguard: allow"
DEFAULT_PRIVATE_FILE = Path(".leakguard.local")

# Files that are never scanned for content (machine-generated, no user text).
SKIPPED_FILES = frozenset({"uv.lock"})

# File names that must never be committed, whatever their content.
FORBIDDEN_NAME = re.compile(r"\.(log|gz)$|\.log\.\d+$", re.IGNORECASE)

# Patterns are assembled from parts so this file never matches itself.
_SECRET_WORDS = "|".join(
    ["ACCESS" + "_KEY", "API" + "_KEY", "SECRET", "TOKEN", "PASS" + "WORD"]
)
GENERIC_PATTERNS: dict[str, re.Pattern[str]] = {
    "secret value": re.compile(
        r"\b[\w.-]*(?:"
        + _SECRET_WORDS
        + r")[\w.-]*\s*[:=]\s*['\"]?(?!REDACTED\b)[^\s'\",]{6,}",
        re.IGNORECASE,
    ),
    "private key block": re.compile("-----BEGIN " + r"[A-Z ]*PRIVATE KEY-----"),
    "MAC address": re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"),
}

IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
# Addresses that may appear in docs and fixtures.
ALLOWED_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "192.0.2.0/24",  # TEST-NET-1 (RFC 5737)
        "198.51.100.0/24",  # TEST-NET-2
        "203.0.113.0/24",  # TEST-NET-3
        "127.0.0.0/8",
        "0.0.0.0/32",
    )
)


@dataclass(frozen=True)
class Hit:
    source: str
    line_no: int
    reason: str
    text: str

    def __str__(self) -> str:
        where = f"{self.source}:{self.line_no}" if self.line_no else self.source
        return f"{where}: {self.reason}: {self.text}"


def load_private_patterns(path: Path) -> list[re.Pattern[str]]:
    """Read private patterns; a missing file yields an empty list."""
    if not path.is_file():
        return []
    patterns: list[re.Pattern[str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            patterns.append(re.compile(line, re.IGNORECASE))
    return patterns


def _real_ips(line: str) -> Iterable[str]:
    for match in IPV4.finditer(line):
        try:
            address = ipaddress.ip_address(match.group())
        except ValueError:
            continue  # not an address, e.g. 999.1.1.1
        if not any(address in net for net in ALLOWED_NETWORKS):
            yield match.group()


def scan_lines(
    source: str, lines: Iterable[str], private: Sequence[re.Pattern[str]]
) -> list[Hit]:
    hits: list[Hit] = []
    for line_no, line in enumerate(lines, start=1):
        if ALLOW_MARKER not in line:
            for reason, pattern in GENERIC_PATTERNS.items():
                match = pattern.search(line)
                if match:
                    hits.append(Hit(source, line_no, reason, match.group()))
            hits.extend(
                Hit(source, line_no, "IP address", ip) for ip in _real_ips(line)
            )
        # Private patterns are absolute: the allow marker does not apply to them.
        for index, pattern in enumerate(private, start=1):
            match = pattern.search(line)
            if match:
                hits.append(
                    Hit(source, line_no, f"private pattern #{index}", match.group())
                )
    return hits


def scan_file(path: Path, private: Sequence[re.Pattern[str]]) -> list[Hit]:
    name = path.as_posix()
    if FORBIDDEN_NAME.search(path.name):
        return [Hit(name, 0, "log or archive file", path.name)]
    if path.name in SKIPPED_FILES or not path.is_file():
        return []
    text = path.read_bytes().decode("utf-8", errors="replace")
    return scan_lines(name, text.splitlines(), private)


def scan_commit_message(path: Path, private: Sequence[re.Pattern[str]]) -> list[Hit]:
    lines = path.read_text(encoding="utf-8").splitlines()
    # Lines starting with '#' are git's own comments and are stripped from the message.
    kept = ["" if line.startswith("#") else line for line in lines]
    return scan_lines("commit message", kept, private)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", type=Path, help="files to scan")
    parser.add_argument("--commit-msg", type=Path, help="scan this commit message file")
    parser.add_argument(
        "--private",
        type=Path,
        default=DEFAULT_PRIVATE_FILE,
        help="file with private patterns (default: .leakguard.local)",
    )
    args = parser.parse_args(argv)

    private = load_private_patterns(args.private)
    if not private:
        print(f"leakguard: warning: no private patterns loaded from {args.private}")

    hits: list[Hit] = []
    if args.commit_msg is not None:
        hits.extend(scan_commit_message(args.commit_msg, private))
    for path in args.files:
        hits.extend(scan_file(path, private))

    if hits:
        print(
            "leakguard: commit blocked. Remove these or mark the line 'leakguard: allow':"
        )
        for hit in hits:
            print(f"  {hit}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
