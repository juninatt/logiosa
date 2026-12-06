import subprocess
import sys
from importlib.metadata import entry_points

from typer.testing import CliRunner

import logiosa
from logiosa.cli import app

runner = CliRunner()


def test_package_exposes_version() -> None:
    assert logiosa.__version__
    assert logiosa.__version__ != "0.0.0"


def test_version_option_prints_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"logiosa {logiosa.__version__}"


def test_short_version_option() -> None:
    result = runner.invoke(app, ["-V"])

    assert result.exit_code == 0
    assert logiosa.__version__ in result.stdout


def test_installs_the_logiosa_command_and_the_lo_alias() -> None:
    scripts = {
        entry.name: entry.value
        for entry in entry_points(group="console_scripts")
        if entry.value == "logiosa.cli:app"
    }

    assert scripts == {"logiosa": "logiosa.cli:app", "lo": "logiosa.cli:app"}


def test_runs_as_a_python_module() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "logiosa", "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"logiosa {logiosa.__version__}"
