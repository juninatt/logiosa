"""Black-box tests for tools/leakguard.py.

Secret-looking strings are assembled at runtime so this file never trips the
guard itself.
"""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "leakguard.py"
PRIVATE_WORD = "acme" + "corp"


def run_guard(
    tmp_path: Path, *args: str, private: str = ""
) -> subprocess.CompletedProcess[str]:
    patterns = tmp_path / "patterns.local"
    patterns.write_text(private, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--private", str(patterns), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def write(tmp_path: Path, name: str, content: str) -> str:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_clean_file_passes(tmp_path: Path) -> None:
    file = write(tmp_path, "clean.py", "print('hello')\naddress = '192.0.2.10'\n")

    result = run_guard(tmp_path, file, private=PRIVATE_WORD)

    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("UI." + "ACCESS" + "_KEY: abc123def456 -> x", "secret value"),
        ("db_pass" + "word = 'hunter2hunter2'", "secret value"),
        ("-----BEGIN " + "RSA PRIVATE KEY-----", "private key block"),
        ("mac=" + ":".join(["a4"] * 6), "MAC address"),
        ("host 10.20.30." + "40 unreachable", "IP address"),
    ],
)
def test_generic_patterns_block(tmp_path: Path, content: str, reason: str) -> None:
    file = write(tmp_path, "leak.txt", content + "\n")

    result = run_guard(tmp_path, file, private=PRIVATE_WORD)

    assert result.returncode == 1
    assert reason in result.stdout
    assert "leak.txt:1" in result.stdout


def test_redacted_secret_passes(tmp_path: Path) -> None:
    file = write(tmp_path, "ok.txt", "ACCESS" + "_KEY: REDACTED\n")

    assert run_guard(tmp_path, file, private=PRIVATE_WORD).returncode == 0


def test_private_pattern_blocks_planted_hostname(tmp_path: Path) -> None:
    file = write(tmp_path, "notes.md", f"seen on {PRIVATE_WORD.upper()}-HOST-0042\n")

    result = run_guard(tmp_path, file, private=f"# comment\n\n{PRIVATE_WORD}\n")

    assert result.returncode == 1
    assert "private pattern #1" in result.stdout


def test_allow_marker_exempts_generic_patterns(tmp_path: Path) -> None:
    example = "TOKEN" + "=abcdef123456"
    file = write(tmp_path, "doc.md", f"{example}  <!-- leakguard: allow -->\n")

    assert run_guard(tmp_path, file, private=PRIVATE_WORD).returncode == 0


def test_allow_marker_never_exempts_private_patterns(tmp_path: Path) -> None:
    file = write(tmp_path, "doc.md", f"{PRIVATE_WORD}  <!-- leakguard: allow -->\n")

    result = run_guard(tmp_path, file, private=PRIVATE_WORD)

    assert result.returncode == 1
    assert "private pattern #1" in result.stdout


@pytest.mark.parametrize("name", ["day.log", "day.log.gz", "archive.gz", "day.log.1"])
def test_log_files_are_blocked_by_name(tmp_path: Path, name: str) -> None:
    file = write(tmp_path, name, "harmless\n")

    result = run_guard(tmp_path, file, private=PRIVATE_WORD)

    assert result.returncode == 1
    assert "log or archive file" in result.stdout


def test_commit_message_is_scanned(tmp_path: Path) -> None:
    message = write(
        tmp_path, "COMMIT_EDITMSG", f"fix(parser): handle {PRIVATE_WORD} lines\n"
    )

    result = run_guard(tmp_path, "--commit-msg", message, private=PRIVATE_WORD)

    assert result.returncode == 1
    assert "commit message:1" in result.stdout


def test_commit_message_comments_are_ignored(tmp_path: Path) -> None:
    message = write(
        tmp_path, "COMMIT_EDITMSG", f"docs: tidy\n# {PRIVATE_WORD} in git comment\n"
    )

    assert (
        run_guard(tmp_path, "--commit-msg", message, private=PRIVATE_WORD).returncode
        == 0
    )


def test_missing_private_file_warns(tmp_path: Path) -> None:
    file = write(tmp_path, "clean.py", "x = 1\n")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--private", str(tmp_path / "missing"), file],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "no private patterns loaded" in result.stdout
