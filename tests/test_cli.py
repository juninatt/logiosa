from typer.testing import CliRunner

import wingardium_logiosa
from wingardium_logiosa.cli import app

runner = CliRunner()


def test_package_exposes_version() -> None:
    assert wingardium_logiosa.__version__
    assert wingardium_logiosa.__version__ != "0.0.0"


def test_version_option_prints_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert (
        result.stdout.strip() == f"wingardium-logiosa {wingardium_logiosa.__version__}"
    )


def test_short_version_option() -> None:
    result = runner.invoke(app, ["-V"])

    assert result.exit_code == 0
    assert wingardium_logiosa.__version__ in result.stdout
