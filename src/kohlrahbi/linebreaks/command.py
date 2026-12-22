"""
Command line interface for the line break decisions of condition texts, names and section names.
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
    """
    Reads the conditions and the AHB tables of each document and returns the line breaks of each document.
    The conditions go into a temporary directory. The AHB tables hold the names and the section names.
    """
    from efoli import EdifactFormatVersion

    from kohlrahbi.ahb import get_pruefi_to_file_mapping, read_line_breaks_of_ahb_tables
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
    pruefis_of_document: dict[str, list[str]] = {}
    for pruefi, file_name in get_pruefi_to_file_mapping(mirror_path, EdifactFormatVersion(format_version)).items():
        pruefis_of_document.setdefault(file_name, []).append(pruefi)
    with console.status("Reading the AHB tables...") as reading:
        for document_path, line_breaks in line_breaks_of_document.items():
            reading.update(f"Reading the AHB tables of {document_path.name}...")
            read_line_breaks_of_ahb_tables(document_path, pruefis_of_document.get(document_path.name, []), line_breaks)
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
    Show for each AHB document how many line breaks of its texts have a decision.

    The texts are the conditions, the names (of data elements, codes and segment groups) and the section names.
    A line break without a decision gets its default: a space. A row break after a hyphen in a condition joins,
    and a line break in front of a known word ending in a name.
    "Differs from default" counts the decisions that change a text.
    """
    setup_logging(verbose=verbose)
    check_python_version(console)
    _, line_breaks_of_document = _scrape(edi_energy_mirror_path, format_version, decisions_path)

    from kohlrahbi.linebreaks import KINDS

    table = Table(title=f"Line breaks in the texts of {format_version}")
    table.add_column("Document", overflow="fold")
    table.add_column("Texts", no_wrap=True)
    for column in ("Decided:\njoin", "Decided:\nspace", "Differs from\ndefault", "No decision\n(default)"):
        table.add_column(column, justify="right", no_wrap=True)
    undecided_in_total = 0
    for document_path, line_breaks in sorted(line_breaks_of_document.items()):
        decisions = line_breaks.decisions
        for kind in KINDS:
            counts = (
                decisions.count("join", kind) if decisions else 0,
                decisions.count("space", kind) if decisions else 0,
                line_breaks.count_differing_from_default(kind),
                line_breaks.count_undecided(kind),
            )
            undecided_in_total += counts[3]
            if kind == "conditions" or any(counts):  # most documents have no line break in a name
                document = document_path.name if kind == "conditions" else ""
                table.add_row(document, kind.replace("_", " "), *(str(count) for count in counts))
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
