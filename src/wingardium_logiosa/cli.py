"""Command-line entry point.

Only ``--version`` exists for now; commands are added milestone by milestone.
"""

from typing import Annotated

import typer

from wingardium_logiosa import __version__

app = typer.Typer(
    name="wl",
    help="Filter noise and detect known fault patterns in structured device logs.",
    no_args_is_help=True,
    add_completion=False,
)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"wingardium-logiosa {__version__}")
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
    """Filter noise and detect known fault patterns in structured device logs."""
