"""Command-line entry point.

Only ``--version`` exists for now; commands are added feature by feature.
"""

from typing import Annotated

import typer

from logiosa import __version__

app = typer.Typer(
    name="wl",
    help="Filter noise and detect known fault patterns in structured device logs.",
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
    """Filter noise and detect known fault patterns in structured device logs."""
