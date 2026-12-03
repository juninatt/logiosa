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
