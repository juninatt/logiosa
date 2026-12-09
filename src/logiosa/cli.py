"""Command-line entry point.

``lo scan`` reads log files with the filter lists in filtering_rules.yaml
and writes the shown log lines, optionally only those in a time period, in
the terminal or in an HTML report. ``lo ui`` serves a page in the browser
on this computer only.
"""

import webbrowser
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from logiosa import __version__
from logiosa.html_report import ReportHeader, write_html_report
from logiosa.io import InputError
from logiosa.period import PeriodError, time_period
from logiosa.report import render, render_brief
from logiosa.rules import LOG_FORMAT_FILE, RulesError, load_filtering_rules
from logiosa.scan import scan
from logiosa.static_rules import write_static_rules_or_warn
from logiosa.ui import UiServer

RULES_FILE = "filtering_rules.yaml"

_RulesOption = Annotated[
    Path | None,
    typer.Option(
        "--rules",
        help=f"The {RULES_FILE} to use; {RULES_FILE} in this folder if left out.",
        dir_okay=False,
    ),
]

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
    rules: _RulesOption = None,
    start: Annotated[
        str | None,
        typer.Option(
            "--from",
            help="Read only log lines at or after this clock time in UTC, "
            "such as 08:00, 08:00:30 or 08:00:30.250000.",
            show_default=False,
        ),
    ] = None,
    end: Annotated[
        str | None,
        typer.Option(
            "--to",
            help="Read only log lines up to the end of this clock time in UTC; "
            "09:30 includes all of 09:30.",
            show_default=False,
        ),
    ] = None,
    report: Annotated[
        Path | None,
        typer.Option(
            "--html",
            help="Write the report to this HTML file, replacing it if it "
            "exists; the terminal then shows only incomplete input, warnings "
            "and the summary.",
            dir_okay=False,
            show_default=False,
        ),
    ] = None,
) -> None:
    """Show the important log lines, sorted into groups.

    Args:
        inputs: Log files, directories and wildcard patterns.
        rules: The filter lists to use.
        start: The clock time after ``--from``.
        end: The clock time after ``--to``.
        report: The HTML file after ``--html``.

    Raises:
        typer.Exit: With code 2 when filtering_rules.yaml, the input or the
            time period cannot be used, or the HTML report cannot be written.
    """
    rules_path = (rules or Path(RULES_FILE)).resolve()
    try:
        period = time_period(start, end)
        loaded = load_filtering_rules(rules_path)
        result = scan(inputs, loaded.rules, period)
    except (PeriodError, RulesError, InputError) as error:
        typer.echo(f"logiosa: {error}", err=True)
        raise typer.Exit(2) from error

    warnings = [
        *loaded.warnings,
        *write_static_rules_or_warn(rules_path.parent, loaded.rules.critical),
    ]
    if report is None:
        lines = render(result, warnings)
    else:
        report = report.resolve()
        header = ReportHeader(
            made=datetime.now(UTC),
            rule_files=(rules_path, rules_path.parent / LOG_FORMAT_FILE),
        )
        try:
            write_html_report(report, result, warnings, loaded.rules.critical, header)
        except OSError as error:
            typer.echo(
                f"logiosa: the report could not be written to {report}: "
                f"{error.strerror}",
                err=True,
            )
            raise typer.Exit(2) from error
        lines = render_brief(result, warnings, report)
    for line in lines:
        typer.echo(line)


@app.command("ui")
def ui_command(rules: _RulesOption = None) -> None:
    """Open the page in the browser, served only to this computer.

    Args:
        rules: The filter lists to use.

    Raises:
        typer.Exit: With code 2 when filtering_rules.yaml or log_format.yaml
            cannot be used, or no port can be opened.
    """
    rules_path = (rules or Path(RULES_FILE)).resolve()
    try:
        loaded = load_filtering_rules(rules_path)
        server = UiServer(rules_path)
    except (RulesError, OSError) as error:
        typer.echo(f"logiosa: {error}", err=True)
        raise typer.Exit(2) from error
    write_static_rules_or_warn(rules_path.parent, loaded.rules.critical)
    typer.echo(f"Logiosa is running at {server.url}")
    typer.echo("Press Ctrl+C to stop.")
    webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        removed = server.close()
    if removed:
        typer.echo("Logiosa stopped; the copies of the log files are removed.")
    else:
        typer.echo(
            f"Logiosa stopped, but the copies of the log files in "
            f"{server.workspace.folder} could not all be removed."
        )
