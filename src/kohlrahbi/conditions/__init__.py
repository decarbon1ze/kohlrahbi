"""
This module contains the function to write the collected conditions to a json file.
"""

from collections.abc import Callable
from pathlib import Path

import docx
from efoli import EdifactFormat, EdifactFormatVersion, get_format_of_pruefidentifikator

from kohlrahbi.ahb import extract_pruefis_from_docx, get_pruefi_to_file_mapping, read_line_breaks_of_ahb_tables
from kohlrahbi.ahbtable.ahbcondtions import AhbConditions
from kohlrahbi.ahbtable.ahbpackagetable import AhbPackageTable
from kohlrahbi.conditions.allgemeine_festlegungen import time_conditions
from kohlrahbi.linebreaks import (
    DEFAULT_DECISIONS_PATH,
    LineBreakResolver,
    load_decisions,
    require_up_to_date_decisions,
)
from kohlrahbi.logger import logger
from kohlrahbi.read_functions import get_all_conditions_from_doc


def find_all_files_from_all_pruefis(pruefi_to_file_mapping: dict[str, str]) -> dict[EdifactFormat, list[str]]:
    """takes list of all pruefis with according files and returns a dict edifactformat-> list(filepaths)"""
    format_to_files_mapping: dict[EdifactFormat, list[str]] = {}
    for pruefi, filename in pruefi_to_file_mapping.items():
        if not filename:
            raise ValueError(f"No file provided for pruefi {pruefi}")
        edifact_format = get_format_of_pruefidentifikator(pruefi)
        if format_to_files_mapping.get(edifact_format) is None:
            format_to_files_mapping[edifact_format] = [filename]
        elif filename not in format_to_files_mapping[edifact_format]:
            format_to_files_mapping[edifact_format].append(filename)
    return format_to_files_mapping


def read_line_breaks_of_document(document_path: Path, line_breaks: LineBreakResolver) -> None:
    """
    Reads the conditions, the package table and the AHB tables of one AHB document and writes no file.
    ``line_breaks`` then holds every line break of the document that has no decision.
    The Prüfidentifikatoren come from the document itself and not from the cached mapping of a format version,
    so the function also reads a document that is new in the mirror.
    """
    pruefis = sorted(extract_pruefis_from_docx(document_path))
    doc = docx.Document(str(document_path))
    # the EDIFACT formats of the document, each once, in the order of its Prüfidentifikatoren
    for edifact_format in dict.fromkeys(get_format_of_pruefidentifikator(pruefi) for pruefi in pruefis):
        packages, _ = get_all_conditions_from_doc(doc, edifact_format, line_breaks)
        if packages and packages.table is not None:
            packages.provide_conditions(edifact_format, line_breaks)
    read_line_breaks_of_ahb_tables(document_path, pruefis, line_breaks)


def scrape_conditions(
    basic_input_path: Path,
    output_path: Path,
    format_version: EdifactFormatVersion,
    *,
    on_start: Callable[[int], None] | None = None,
    on_file: Callable[[str], None] | None = None,
    line_break_decisions_path: Path = DEFAULT_DECISIONS_PATH,
) -> dict[Path, LineBreakResolver]:
    """
    starts the scraping process for conditions of all formats

    kohlrahbi applies the line break decisions that ``line_break_decisions_path`` holds for the version of each
    document. The function returns, for each document, the resolver with the line breaks that have no decision.
    It raises a DecisionsNotUpToDateError before it reads a document, if the decisions file of one of the
    documents is missing, outdated or incomplete.

    ``on_start`` is invoked once with the total number of files to scrape and ``on_file`` with each
    file name once it has been processed, so a caller can advance a determinate progress bar as
    work completes.
    """
    path_to_file = basic_input_path / Path("edi_energy_de") / Path(format_version.value)
    pruefi_to_file_mapping = get_pruefi_to_file_mapping(basic_input_path, format_version)

    collected_conditions: AhbConditions = AhbConditions()
    collected_packages: AhbPackageTable = AhbPackageTable()
    line_breaks_of_document: dict[Path, LineBreakResolver] = {}
    all_format_files = find_all_files_from_all_pruefis(pruefi_to_file_mapping)
    require_up_to_date_decisions(
        (basic_input_path / path_to_file / file for files in all_format_files.values() for file in files),
        line_break_decisions_path,
    )
    if on_start is not None:
        on_start(sum(len(files) for files in all_format_files.values()))
    for edifact_format, files in all_format_files.items():
        for file in files:
            # pylint: disable=too-many-function-args
            path: Path = basic_input_path / path_to_file / Path(file)
            doc = docx.Document(str(path.absolute()))
            logger.info("Start scraping conditions for %s in %s", edifact_format, file)
            if not doc:
                logger.error("Could not open file %s as docx", Path(file))
            if path not in line_breaks_of_document:
                line_breaks_of_document[path] = LineBreakResolver(load_decisions(path, line_break_decisions_path))
            packages, cond_table = get_all_conditions_from_doc(doc, edifact_format, line_breaks_of_document[path])
            if packages and packages.table is not None:
                collected_conditions.include_condition_dict(
                    packages.provide_conditions(edifact_format, line_breaks_of_document[path])
                )
                collected_packages.include_package_dict(packages.package_dict)
            collected_conditions.include_condition_dict(cond_table.conditions_dict)
            if on_file is not None:
                on_file(file)
        collected_conditions.include_condition_dict({edifact_format: time_conditions})
    collected_conditions.dump_as_json(output_path)
    collected_packages.dump_as_json(output_path)
    undecided = sum(line_breaks.count_undecided() for line_breaks in line_breaks_of_document.values())
    if undecided:
        logger.info(
            "%s line breaks in condition texts have no decision and got their default. "
            "'kohlrahbi linebreaks status --recheck' counts them for each document.",
            undecided,
        )
    return line_breaks_of_document
