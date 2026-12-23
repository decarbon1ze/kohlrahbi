"""
Command line interface for the line break decisions of condition texts, names and section names.
"""

# pylint: disable=import-outside-toplevel
# Heavy submodules are imported lazily inside the command functions so that `--help` stays fast.

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.status import Status
from rich.table import Table

from kohlrahbi.cli_utils import check_python_version
from kohlrahbi.logger import setup_logging

if TYPE_CHECKING:
    from kohlrahbi.linebreaks import DecisionsState, LineBreakResolver
    from kohlrahbi.linebreaks.proposal import LineBreakDecider, Proposal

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
FormatVersionsOption = Annotated[
    list[str] | None,
    typer.Option(
        "--format-version",
        help="A format version of the AHB documents, e.g. FV2610. Give the option once for each format version. "
        "The default is every format version of the mirror.",
    ),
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
ModelOption = Annotated[
    str,
    typer.Option(
        "--model",
        help="The Pydantic AI model that proposes the decisions, e.g. 'claude-agent:claude-opus-5-5' for a "
        "Claude subscription, 'anthropic:claude-opus-5-5' or 'ollama:llama3.3'.",
    ),
]
BatchSizeOption = Annotated[int, typer.Option("--batch-size", help="The number of texts per request.")]


def _decider_for(model: str) -> "LineBreakDecider":
    """Returns the decider that asks the model. Exits if Pydantic AI or the package of the provider is missing."""
    from kohlrahbi.linebreaks.deciders import PydanticAiDecider

    try:
        return PydanticAiDecider(model)
    except ImportError as error:
        console.print(f"[red]{escape(str(error))}[/red]")
        raise typer.Exit(code=1) from error


def _documents_of(mirror_path: Path, format_versions: list[str] | None) -> dict[Path, list[str]]:
    """
    Returns the AHB documents that kohlrahbi reads, each with the format versions that it belongs to.
    Without ``format_versions`` these are the documents of every format version of the mirror.
    A document that stands in the directories of two format versions is one document.
    Exits if a format version has no directory in the mirror, or if there is no document.
    """
    from kohlrahbi.ahb import find_ahb_documents, get_ahb_documents_path

    if not format_versions:
        format_versions = sorted(path.name for path in (mirror_path / "edi_energy_de").glob("FV*") if path.is_dir())
    documents: dict[str, tuple[Path, list[str]]] = {}
    try:
        for format_version in format_versions:
            for document_path in find_ahb_documents(get_ahb_documents_path(mirror_path, format_version)):
                documents.setdefault(document_path.name, (document_path, []))[1].append(format_version)
    except FileNotFoundError as error:
        console.print(f"[red]{escape(str(error))}[/red]")
        raise typer.Exit(code=1) from error
    if not documents:
        console.print(f"[red]No AHB documents found in {escape(str(mirror_path))}.[/red]")
        raise typer.Exit(code=1)
    return {document_path: versions for _, (document_path, versions) in sorted(documents.items())}


def _read(document_path: Path, decisions_path: Path) -> "LineBreakResolver":
    """
    Reads one AHB document with the decisions of its file and returns its line breaks.
    'status' and 'decide' both read a document with this function, so they count the same line breaks.
    """
    from kohlrahbi.conditions import read_line_breaks_of_document
    from kohlrahbi.linebreaks import LineBreakResolver, load_decisions

    line_breaks = LineBreakResolver(load_decisions(document_path, decisions_path))
    read_line_breaks_of_document(document_path, line_breaks)
    return line_breaks


def _print_deviating_documents(documents: dict[Path, list[str]], states: dict[Path, "DecisionsState"]) -> None:
    """Prints the documents whose decisions file is not up to date, each with its format versions and its state."""
    deviating = [document_path for document_path, state in states.items() if state != "up to date"]
    if not deviating:
        return
    table = Table(title="AHB documents that deviate from their decisions file")
    table.add_column("Document", overflow="fold")
    table.add_column("Format versions")
    table.add_column("Decisions file", no_wrap=True)
    for document_path in deviating:
        table.add_row(document_path.name, ", ".join(documents[document_path]), states[document_path])
    console.print(table)


def _read_and_print_line_breaks(
    documents: list[Path], decisions_path: Path
) -> tuple[dict[Path, "DecisionsState"], int]:
    """
    Reads each document and prints how many line breaks of its texts have a decision.
    Returns the state of the decisions file of each document, by the line breaks that the document has now,
    and the number of line breaks without a decision.
    """
    from kohlrahbi.linebreaks import KINDS, decisions_state_of

    table = Table(title=f"Line breaks in the texts of {len(documents)} AHB documents")
    table.add_column("Document", overflow="fold")
    table.add_column("Texts", no_wrap=True)
    for column in ("Decided:\njoin", "Decided:\nspace", "Differs from\ndefault", "No decision\n(default)"):
        table.add_column(column, justify="right", no_wrap=True)
    states: dict[Path, DecisionsState] = {}
    undecided_in_total = 0
    with console.status("") as progress:
        for number, document_path in enumerate(documents, start=1):
            progress.update(f"[{number}/{len(documents)}] {document_path.name}: reading the document...")
            line_breaks = _read(document_path, decisions_path)
            states[document_path] = decisions_state_of(document_path, decisions_path, line_breaks)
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
    return states, undecided_in_total


@linebreaks_app.command()
def status(
    edi_energy_mirror_path: MirrorOption = ...,  # type: ignore[assignment]
    format_version: FormatVersionsOption = None,
    decisions_path: DecisionsPathOption = None,
    recheck: Annotated[
        bool,
        typer.Option(
            "--recheck",
            help="Read every document and count its line breaks, instead of comparing only the checksums.",
        ),
    ] = False,
    fail_on_deviation: Annotated[
        bool,
        typer.Option("--fail-on-deviation", help="Exit with code 1 if the decisions file of a document deviates."),
    ] = False,
    fail_on_undecided: Annotated[
        bool,
        typer.Option(
            "--fail-on-undecided",
            help="Exit with code 1 if a line break has no decision. Reads every document, like --recheck.",
        ),
    ] = False,
    verbose: VerboseOption = False,
) -> None:
    """
    Show which AHB documents deviate from their decisions file. This command writes no file.

    Without --recheck it compares the checksum of each document with its decisions file and reads no document,
    so it takes seconds. A document deviates if it has no decisions file ("missing"), if the file has the
    checksum of another content of the document ("outdated"), or if the file records line breaks without a
    decision ("incomplete"). 'linebreaks decide' reads exactly these documents.

    The checksum tells that a document did not change. It does not tell that the decisions are complete: after a
    change of kohlrahbi a document can have line breaks that its file does not know. With --recheck the command
    reads every document and shows for each kind of text how many line breaks have a decision. Use it before a
    release and after a change of the code that reads the documents.

    The texts are the conditions, the names (of data elements, codes and segment groups) and the section names.
    A line break without a decision gets its default: a space. A row break after a hyphen in a condition joins,
    and a line break in front of a known word ending in a name.
    "Differs from default" counts the decisions that change a text.
    """
    setup_logging(verbose=verbose)
    check_python_version(console)

    from kohlrahbi.linebreaks import DEFAULT_DECISIONS_PATH, decisions_state_of

    decisions_path = decisions_path or DEFAULT_DECISIONS_PATH
    documents = _documents_of(edi_energy_mirror_path, format_version)
    states_of_files = {document_path: decisions_state_of(document_path, decisions_path) for document_path in documents}
    reads_documents = recheck or fail_on_undecided
    if reads_documents:
        states, undecided = _read_and_print_line_breaks(list(documents), decisions_path)
    else:
        states, undecided = states_of_files, 0
    _print_deviating_documents(documents, states)

    deviating = [document_path for document_path, state in states.items() if state != "up to date"]
    if not deviating:
        console.print(f"[green]The decisions files of all {len(documents)} AHB documents are up to date.[/green]")
    else:
        # 'decide' skips a document whose file looks complete, also if the document has undecided line breaks
        skipped_by_decide = [path for path in deviating if states_of_files[path] == "up to date"]
        console.print(
            f"{len(deviating)} of {len(documents)} AHB documents deviate from their decisions file"
            + (f", with {undecided} line breaks without a decision." if reads_documents else ".")
        )
        if skipped_by_decide:
            console.print(
                f"The decisions files of {len(skipped_by_decide)} of them state no undecided line break, so only "
                "'kohlrahbi linebreaks decide --recheck' decides their line breaks."
            )
        else:
            console.print("'kohlrahbi linebreaks decide' decides their line breaks.")
    if not reads_documents:
        console.print(
            "This compares the checksums and reads no document. "
            "With --recheck the command reads every document and counts its line breaks."
        )
    if (fail_on_deviation and deviating) or (fail_on_undecided and undecided):
        raise typer.Exit(code=1)


def _decide_document(
    document_path: Path,
    prefix: str,
    decider: "LineBreakDecider",
    model: str,
    decisions_path: Path,
    batch_size: int,
    progress: Status,
    total: "Proposal",
) -> int:
    """
    Reads one document, decides its undecided line breaks and writes its decisions file.
    Adds the decisions to ``total``, and the file if its content changed.
    Returns the number of line breaks that are still undecided.
    """
    from kohlrahbi.linebreaks import decisions_file_of
    from kohlrahbi.linebreaks.proposal import propose_decisions

    progress.update(f"{prefix}: reading the document...")
    line_breaks = _read(document_path, decisions_path)
    file_path = decisions_file_of(document_path, decisions_path)
    content_before = file_path.read_bytes() if file_path.exists() else None
    undecided_before = line_breaks.count_undecided()
    requests = 0

    def show_request() -> None:
        nonlocal requests
        requests += 1
        progress.update(f"{prefix}: deciding {undecided_before} line breaks with {model}, request {requests}...")

    progress.update(f"{prefix}: deciding {undecided_before} line breaks with {model}...")
    try:
        proposal = propose_decisions(
            {document_path: line_breaks}, decider, decisions_path, batch_size=batch_size, on_batch=show_request
        )
        # also a document without an undecided line break gets its file: it records that the document was read
        line_breaks.save_decisions(decisions_path)
    finally:
        # a run that the user stops has written the answers so far
        if file_path.exists() and file_path.read_bytes() != content_before:
            total.files.append(file_path)
    undecided = line_breaks.count_undecided()
    total.carried_over += proposal.carried_over
    total.joins += proposal.joins
    total.spaces += proposal.spaces
    total.rejected_texts += proposal.rejected_texts
    total.conflicts += proposal.conflicts
    if not undecided_before:
        console.print(f"{document_path.name}: no line break without a decision")
    else:
        console.print(
            f"{document_path.name}: {proposal.carried_over} carried over, {proposal.joins} joins and "
            f"{proposal.spaces} spaces by {model}" + (f", [yellow]{undecided} undecided[/yellow]" if undecided else "")
        )
    return undecided


def _print_changed_files(files: list[Path]) -> None:
    if not files:
        console.print("No decisions file changed.")
        return
    console.print("Review the joins in the changed decisions files before you commit them:")
    for file_path in files:
        console.print(f"  {file_path}", soft_wrap=True)


@linebreaks_app.command()
def decide(
    edi_energy_mirror_path: MirrorOption = ...,  # type: ignore[assignment]
    model: ModelOption = ...,  # type: ignore[assignment]
    format_version: FormatVersionsOption = None,
    decisions_path: DecisionsPathOption = None,
    recheck: Annotated[
        bool,
        typer.Option(
            "--recheck",
            help="Read every document, also the ones whose decisions file is up to date. "
            "Use it after a change of the code that reads the documents.",
        ),
    ] = False,
    batch_size: BatchSizeOption = 10,
    verbose: VerboseOption = False,
) -> None:
    """
    Let a model propose a decision for each line break that has none, and write the decisions files.

    The command reads the documents that deviate from their decisions file: the file is missing, has the checksum
    of another content of the document, or records line breaks without a decision ('linebreaks status' lists
    them). It skips a document whose file is up to date, so a run over a mirror without changes takes seconds.
    With --recheck it reads every document: a file that is up to date can still miss line breaks, e.g. the ones
    that a newer kohlrahbi finds in the same document.

    A line break that another version of the document has a decision for gets that decision without the model.
    A text whose answer does not fit its line breaks is asked again, in a request of its own.
    Each document that the command reads gets a decisions file, also a document without line breaks: the file
    records that this content of the document was read.

    Review the changed files before you commit them: kohlrahbi applies their decisions from then on.
    """
    setup_logging(verbose=verbose)
    check_python_version(console)

    from kohlrahbi.linebreaks import DEFAULT_DECISIONS_PATH, decisions_state_of
    from kohlrahbi.linebreaks.proposal import Proposal

    decisions_path = decisions_path or DEFAULT_DECISIONS_PATH
    documents = list(_documents_of(edi_energy_mirror_path, format_version))
    to_read = [
        document_path
        for document_path in documents
        if recheck or decisions_state_of(document_path, decisions_path) != "up to date"
    ]
    if not to_read:
        console.print(f"[green]The decisions files of all {len(documents)} AHB documents are up to date.[/green]")
        console.print("No document was read. With --recheck the command reads every document.")
        return
    if len(to_read) < len(documents):
        console.print(
            f"Reading {len(to_read)} of {len(documents)} AHB documents. The decisions files of the others are up "
            "to date; with --recheck the command reads them too."
        )

    decider = _decider_for(model)  # before the first document is read: a missing package stops the run at once
    total = Proposal()
    still_undecided = 0
    try:
        with console.status("") as progress:
            for number, document_path in enumerate(to_read, start=1):
                prefix = f"[{number}/{len(to_read)}] {document_path.name}"
                still_undecided += _decide_document(
                    document_path, prefix, decider, model, decisions_path, batch_size, progress, total
                )
    except KeyboardInterrupt:
        console.print("[yellow]Stopped. The answers so far are in the decisions files.[/yellow]")
        _print_changed_files(total.files)
        raise
    console.print(
        f"[green]{total.carried_over} decisions carried over from other versions of the documents, "
        f"{total.joins} joins and {total.spaces} spaces decided by {model}.[/green]"
    )
    if still_undecided:
        console.print(
            f"[yellow]{still_undecided} line breaks stay undecided: {total.rejected_texts} texts got no answer that "
            f"fits them, {total.conflicts} line breaks got two different answers. Their documents stay incomplete; "
            "run the command again to ask for them again.[/yellow]"
        )
    _print_changed_files(total.files)
