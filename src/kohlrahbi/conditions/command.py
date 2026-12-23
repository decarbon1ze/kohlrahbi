"""
Command line interface for handling conditions.
"""

# pylint: disable=import-outside-toplevel
# Heavy submodules are imported lazily inside the command functions so that `--help` stays fast.

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

from kohlrahbi.cli_utils import bar_progress, prepare_command

console = Console()

conditions_app = typer.Typer(invoke_without_command=True)


@conditions_app.callback(invoke_without_command=True)
def conditions(
    edi_energy_mirror_path: Annotated[
        Path,
        typer.Option(
            "-eemp",
            "--edi-energy-mirror-path",
            help="The root path to the edi_energy_mirror repository.",
            exists=True,
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = ...,  # type: ignore[assignment]
    output_path: Annotated[
        Path,
        typer.Option(
            "-o",
            "--output-path",
            help="Define the path where you want to save the generated files.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = Path("output"),
    format_version: Annotated[
        str,
        typer.Option(
            "--format-version",
            help="Format version of the AHB documents, e.g. FV2310.",
        ),
    ] = ...,  # type: ignore[assignment]
    assume_yes: Annotated[
        bool,
        typer.Option(
            "-y",
            "--assume-yes",
            help="Confirm all prompts automatically.",
        ),
    ] = False,
    line_break_decisions_path: Annotated[
        Path | None,
        typer.Option(
            "--line-break-decisions-path",
            help="The directory with the line break decisions. The default is the directory inside the package.",
            file_okay=False,
            dir_okay=True,
            resolve_path=True,
        ),
    ] = None,
    verbose: Annotated[
        bool,
        typer.Option(
            "-v",
            "--verbose",
            help="Enable verbose logging output.",
        ),
    ] = False,
) -> None:
    """
    Scrape AHB documents for conditions.
    """
    output_path, efv = prepare_command(
        console=console, verbose=verbose, output_path=output_path, assume_yes=assume_yes, format_version=format_version
    )

    from kohlrahbi.conditions import scrape_conditions
    from kohlrahbi.linebreaks import DEFAULT_DECISIONS_PATH, DecisionsNotUpToDateError

    with bar_progress(console) as progress:
        task = progress.add_task("Loading pruefi mapping...", total=None)

        def on_start(total: int) -> None:
            progress.update(task, description="Scraping conditions...", total=total)

        def on_file(name: str) -> None:
            progress.update(task, description=f"Scraped {name}")
            progress.advance(task)

        try:
            scrape_conditions(
                basic_input_path=edi_energy_mirror_path,
                output_path=output_path,
                format_version=efv,
                on_start=on_start,
                on_file=on_file,
                line_break_decisions_path=line_break_decisions_path or DEFAULT_DECISIONS_PATH,
            )
        except DecisionsNotUpToDateError as error:
            progress.stop()
            console.print(f"[red]{escape(str(error))}[/red]")
            raise typer.Exit(code=1) from error

    console.print(
        Panel(
            f"[blue]Output:[/blue] {output_path}",
            title="Conditions Scraping Complete",
            border_style="green",
        )
    )
