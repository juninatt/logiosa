"""Command-line entry point.

``lo scan`` reads log files with the filter lists in filtering_rules.yaml
and writes the shown log lines.
"""

from pathlib import Path
from typing import Annotated

import typer

from logiosa import __version__
from logiosa.io import InputError
from logiosa.report import render
from logiosa.rules import RulesError, load_filtering_rules
from logiosa.scan import scan
from logiosa.static_rules import write_static_rules

RULES_FILE = "filtering_rules.yaml"

app = typer.Typer(
    name="logiosa",
    help="Lift the important log lines out of noisy logs.",
    no_args_is_help=True,
    add_completion=False,
)


def _print_version(value: bool) -> None:
    """Print the version and stop when ``--version`` is given.

    Args:
        value: True when the option was given on the command line.

    Raises:
        typer.Exit: Always when ``value`` is true, to end the program.
    """
    if value:
        typer.echo(f"logiosa {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show the version and exit.",
            callback=_print_version,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Lift the important log lines out of noisy logs."""


@app.command("scan")
def scan_command(
    inputs: Annotated[
        list[str],
        typer.Argument(
            help="Log files, directories and wildcard patterns.",
            show_default=False,
        ),
    ],
    rules: Annotated[
        Path | None,
        typer.Option(
            "--rules",
            help=f"The {RULES_FILE} to use; {RULES_FILE} in this folder if left out.",
            dir_okay=False,
        ),
    ] = None,
) -> None:
    """Show the important log lines, sorted into groups.

    Args:
        inputs: Log files, directories and wildcard patterns.
        rules: The filter lists to use.

    Raises:
        typer.Exit: With code 2 when filtering_rules.yaml or the input
            cannot be used.
    """
    rules_path = (rules or Path(RULES_FILE)).resolve()
    try:
        loaded = load_filtering_rules(rules_path)
        result = scan(inputs, loaded.rules)
    except (RulesError, InputError) as error:
        typer.echo(f"logiosa: {error}", err=True)
        raise typer.Exit(2) from error

    warnings = list(loaded.warnings)
    try:
        write_static_rules(rules_path.parent, loaded.rules.critical)
    except OSError as error:
        warnings.append(f"static_rules.yaml could not be written: {error.strerror}")
    for line in render(result, warnings):
        typer.echo(line)
