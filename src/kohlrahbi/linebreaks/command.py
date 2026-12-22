"""
Command line interface for the line break decisions of condition texts.
"""

# pylint: disable=import-outside-toplevel
# Heavy submodules are imported lazily inside the command functions so that `--help` stays fast.

import tempfile
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from kohlrahbi.cli_utils import bar_progress, check_python_version
from kohlrahbi.logger import setup_logging

console = Console()

linebreaks_app = typer.Typer(no_args_is_help=True)

MirrorOption = Annotated[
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
]
FormatVersionOption = Annotated[
    str, typer.Option("--format-version", help="Format version of the AHB documents, e.g. FV2610.")
]
DecisionsPathOption = Annotated[
    Path | None,
    typer.Option(
        "--decisions-path",
        help="The directory with the decisions files. The default is the directory inside the package.",
        file_okay=False,
        dir_okay=True,
        resolve_path=True,
    ),
]
VerboseOption = Annotated[bool, typer.Option("-v", "--verbose", help="Enable verbose logging output.")]


def _scrape(mirror_path: Path, format_version: str, decisions_path: Path | None):  # type: ignore[no-untyped-def]
    """Scrapes the conditions into a temporary directory and returns the line breaks of each document."""
    from efoli import EdifactFormatVersion

    from kohlrahbi.conditions import scrape_conditions
    from kohlrahbi.linebreaks import DEFAULT_DECISIONS_PATH

    decisions_path = decisions_path or DEFAULT_DECISIONS_PATH
    with tempfile.TemporaryDirectory() as output_directory, console.status("Reading the conditions..."):
        line_breaks_of_document = scrape_conditions(
            basic_input_path=mirror_path,
            output_path=Path(output_directory),
            format_version=EdifactFormatVersion(format_version),
            line_break_decisions_path=decisions_path,
        )
    return decisions_path, line_breaks_of_document


@linebreaks_app.command()
def status(
    edi_energy_mirror_path: MirrorOption = ...,  # type: ignore[assignment]
    format_version: FormatVersionOption = ...,  # type: ignore[assignment]
    decisions_path: DecisionsPathOption = None,
    fail_on_undecided: Annotated[
        bool, typer.Option("--fail-on-undecided", help="Exit with code 1 if a line break has no decision.")
    ] = False,
    verbose: VerboseOption = False,
) -> None:
    """
    Show for each AHB document how many line breaks of condition texts have a decision.

    A line break without a decision gets its default: a space, or a join for a row break after a hyphen.
    "Differs from default" counts the decisions that change the text of a condition.
    """
    setup_logging(verbose=verbose)
    check_python_version(console)
    _, line_breaks_of_document = _scrape(edi_energy_mirror_path, format_version, decisions_path)

    table = Table(title=f"Line breaks in the condition texts of {format_version}")
    table.add_column("Document", overflow="fold")
    for column in ("Decided:\njoin", "Decided:\nspace", "Differs from\ndefault", "No decision\n(default)"):
        table.add_column(column, justify="right", no_wrap=True)
    undecided_in_total = 0
    for document_path, line_breaks in sorted(line_breaks_of_document.items()):
        decisions, undecided = line_breaks.decisions, line_breaks.count_undecided()
        undecided_in_total += undecided
        joins = decisions.count("join") if decisions else 0
        spaces = decisions.count("space") if decisions else 0
        table.add_row(
            document_path.name,
            str(joins),
            str(spaces),
            str(line_breaks.count_differing_from_default()),
            str(undecided),
        )
    console.print(table)
    if undecided_in_total:
        console.print(
            f"{undecided_in_total} line breaks have no decision and get their default. "
            "'kohlrahbi linebreaks decide' proposes decisions."
        )
        if fail_on_undecided:
            raise typer.Exit(code=1)


@linebreaks_app.command()
def decide(
    edi_energy_mirror_path: MirrorOption = ...,  # type: ignore[assignment]
    format_version: FormatVersionOption = ...,  # type: ignore[assignment]
    model: Annotated[
        str,
        typer.Option(
            "--model",
            help="The Pydantic AI model that proposes the decisions, e.g. 'claude-agent:claude-opus-5-5' for a "
            "Claude subscription, 'anthropic:claude-opus-5-5' or 'ollama:llama3.3'.",
        ),
    ] = ...,  # type: ignore[assignment]
    decisions_path: DecisionsPathOption = None,
    batch_size: Annotated[int, typer.Option("--batch-size", help="The number of condition texts per request.")] = 10,
    verbose: VerboseOption = False,
) -> None:
    """
    Let a model propose a decision for each line break that has none, and write the decisions files.

    A line break that another version of the document has a decision for gets that decision without the model.
    A text whose answer does not fit its line breaks is asked again, in a request of its own.

    Review the changed files before you commit them: kohlrahbi applies their decisions from then on.
    """
    setup_logging(verbose=verbose)
    check_python_version(console)

    from kohlrahbi.linebreaks.deciders import PydanticAiDecider
    from kohlrahbi.linebreaks.proposal import propose_decisions

    try:
        decider = PydanticAiDecider(model)
    except ImportError as error:
        # Pydantic AI or the package of the provider is not installed
        console.print(f"[red]{escape(str(error))}[/red]")
        raise typer.Exit(code=1) from error
    decisions_path, line_breaks_of_document = _scrape(edi_energy_mirror_path, format_version, decisions_path)
    undecided = sum(line_breaks.count_undecided() for line_breaks in line_breaks_of_document.values())
    if not undecided:
        console.print("[green]Every line break has a decision.[/green]")
        return

    with bar_progress(console) as progress:
        task = progress.add_task(f"Deciding {undecided} line breaks with {model}...", total=None)
        proposal = propose_decisions(
            line_breaks_of_document,
            decider,
            decisions_path,
            batch_size=batch_size,
            on_batch=lambda: progress.advance(task),
        )

    if proposal.carried_over:
        console.print(
            f"[green]{proposal.carried_over} decisions carried over from other versions of the documents.[/green]"
        )
    console.print(f"[green]{proposal.joins} joins and {proposal.spaces} spaces decided by {model}.[/green]")
    if proposal.rejected_texts or proposal.conflicts:
        console.print(
            f"[yellow]{proposal.rejected_texts} texts got no answer that fits them, {proposal.conflicts} line "
            "breaks got two different answers. These line breaks stay undecided.[/yellow]"
        )
    for file_path in proposal.files:
        console.print(f"  {file_path}")
    console.print("Review the joins in these files before you commit them.")
