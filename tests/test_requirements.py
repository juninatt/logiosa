"""Tests for tools/requirements.py and the requirement files it checks."""

import subprocess
import sys
from pathlib import Path

import pytest

import requirements as tool

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "requirements.py"
VALID = """\
group: Example
prefix: EX
description: An example group.
requirements:
  - id: EX-001
    status: proposed
    statement: The tool shall do one thing.
    source:
      date: 2026-12-03
      quote: Do one thing.
"""


def test_requirement_files_are_valid_and_readme_is_current() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_valid_file_loads_and_renders(tmp_path: Path) -> None:
    (tmp_path / "example.yaml").write_text(VALID, encoding="utf-8")

    page = tool.render(tool.load(tmp_path))

    assert "- **EX-001** *(proposed)* The tool shall do one thing." in page
    assert 'Source (2026-12-03): "Do one thing."' in page


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("id: EX-001", "id: EX-1", "must match"),
        ("status: proposed", "status: maybe", "status must be one of"),
        ("      date: 2026-12-03\n", "", "needs source.date"),
        ("statement: The tool shall do one thing.", "statement: ''", "non-empty"),
    ],
)
def test_invalid_file_is_rejected(
    tmp_path: Path, old: str, new: str, reason: str
) -> None:
    assert old in VALID
    (tmp_path / "example.yaml").write_text(VALID.replace(old, new), encoding="utf-8")

    with pytest.raises(tool.RequirementsError, match=reason):
        tool.load(tmp_path)


def test_id_used_twice_is_rejected(tmp_path: Path) -> None:
    twice = VALID + VALID[VALID.index("  - id: EX-001") :]
    (tmp_path / "example.yaml").write_text(twice, encoding="utf-8")

    with pytest.raises(tool.RequirementsError, match="ids used twice: EX-001"):
        tool.load(tmp_path)


def test_prefix_used_by_two_files_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "a.yaml").write_text(VALID, encoding="utf-8")
    (tmp_path / "b.yaml").write_text(VALID, encoding="utf-8")

    with pytest.raises(tool.RequirementsError, match="same prefix"):
        tool.load(tmp_path)
