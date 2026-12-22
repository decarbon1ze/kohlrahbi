"""This module contains the ahbconditions class."""

import json
import re
from pathlib import Path

from docx.table import Table as DocxTable
from efoli import EdifactFormat
from pydantic import BaseModel, ConfigDict, Field

from kohlrahbi.linebreaks import ROW_BREAK, LineBreakResolver
from kohlrahbi.logger import logger


class AhbConditions(BaseModel):
    """
    Class which contains a dict of conditions for each edifact format
    """

    conditions_dict: dict[EdifactFormat, dict[str, str]] = Field(default_factory=dict)

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @classmethod
    def from_docx_table(
        cls,
        docx_tables: list[DocxTable],
        edifact_format: EdifactFormat,
        line_breaks: LineBreakResolver | None = None,
    ) -> "AhbConditions":
        """
        Create an AhbConditions object from the docx tables of one document.
        ``line_breaks`` holds the line break decisions of the document; without it every line break gets its default.
        """
        table_data = []
        for table in docx_tables:
            for row in table.rows:
                # The header row of a table is no conditions row.
                # Some documents state its first cell with a leading tab.
                is_header_row = row.cells[0].text.strip() == "EDIFACT Struktur"
                if row.cells[-1].text and not is_header_row:
                    row_data = row.cells[-1].text
                    table_data.append(row_data)

        conditions_dict = {}
        are_there_conditions = len(table_data) > 0
        if are_there_conditions:
            conditions_dict = AhbConditions.collect_conditions(
                conditions_list=table_data, edifact_format=edifact_format, line_breaks=line_breaks
            )

        return cls(conditions_dict=conditions_dict)

    @staticmethod
    def collect_conditions(
        conditions_list: list[str], edifact_format: EdifactFormat, line_breaks: LineBreakResolver | None = None
    ) -> dict[EdifactFormat, dict[str, str]]:
        """collect conditions from list of all conditions and store them in conditions dict."""
        conditions_dict: dict[EdifactFormat, dict[str, str]] = {edifact_format: {}}
        line_breaks = line_breaks or LineBreakResolver()

        # The definitions in document order. A cell that starts without a condition key continues the last
        # definition of the cell before it: the document splits a table row there, e.g. at a page break.
        definitions: list[tuple[str, str]] = []
        number_of_open_definition: int | None = None
        for cell_text in conditions_list:
            continuation, definitions_of_cell = split_into_definitions(cell_text, number_of_open_definition)
            if continuation.strip() and definitions:
                key, text = definitions[-1]
                definitions[-1] = (key, f"{text}{ROW_BREAK}{continuation}")
            definitions.extend(definitions_of_cell)
            if definitions_of_cell:
                number_of_open_definition = int(definitions_of_cell[-1][0])
        for key, text in definitions:
            running_text = line_breaks.to_running_text(edifact_format.value, key, text)
            _keep_longer_text(conditions_dict[edifact_format], key, running_text)
        logger.info("The package conditions for %s were collected.", edifact_format)
        return conditions_dict

    def include_condition_dict(self, to_add: dict[EdifactFormat, dict[str, str]] | None) -> None:
        """ " Include a dict of conditions to the conditions_dict"""
        if to_add is None:
            logger.info("Conditions dict to be added is empty.")
            return
        for edifact_format, edi_cond_dict in to_add.items():
            for condition_key, condition_text in edi_cond_dict.items():
                if edifact_format in self.conditions_dict:  # pylint:disable=unsupported-membership-test
                    if (
                        # pylint:disable=unsubscriptable-object
                        (
                            condition_key in self.conditions_dict[edifact_format]
                            and len(condition_text) > len(self.conditions_dict[edifact_format][condition_key])
                        )
                        # pylint:disable=unsubscriptable-object
                        or condition_key not in self.conditions_dict[edifact_format]
                    ):
                        self.conditions_dict[edifact_format][condition_key] = condition_text
                else:
                    self.conditions_dict[edifact_format] = {  # pylint:disable=unsupported-assignment-operation
                        condition_key: condition_text
                    }

        logger.info("Conditions were updated.")

    def dump_as_json(self, output_directory_path: Path) -> None:
        """
        Writes all collected conditions to a json file.
        The file will be stored in the directory:
            'output_directory_path/<edifact_format>/conditions.json'
        """
        # pylint:disable=no-member
        for edifact_format, format_cond_dict in self.conditions_dict.items():
            condition_json_output_directory_path = output_directory_path / str(edifact_format)
            condition_json_output_directory_path.mkdir(parents=True, exist_ok=True)
            file_path = condition_json_output_directory_path / "conditions.json"
            # resort ConditionKeyConditionTextMappings for output
            sorted_condition_dict = {k: format_cond_dict[k] for k in sorted(format_cond_dict, key=int)}
            array = [
                {"condition_key": i, "condition_text": sorted_condition_dict[i], "edifact_format": edifact_format}
                for i in sorted_condition_dict
            ]
            with open(file_path, "w", encoding="utf-8") as file:
                json.dump(array, file, ensure_ascii=False, indent=2)

            logger.info(
                "The conditions.json file for %s is saved at %s",
                edifact_format,
                file_path,
            )


_CONDITION_KEY = re.compile(r"\[(\d+)]")
_LOGICAL_OPERATORS = ("∧", "∨", "⊻")
_WORD_BEFORE_A_MENTION = re.compile(r"Bedingung(en)?\s*$")


def _is_mention(text: str, key: re.Match[str], number_of_open_definition: int | None) -> bool:
    """
    Tells whether a condition key in a conditions text is a mention inside the text of another condition.
    A key that is no mention opens the definition of its condition.

    The text of a condition can mention other conditions, e.g. in the UTILMD AHB:
    "[2010] Segmentgruppe ist genau einmal ... anzugeben, bei der die Bedingungen [266] ∧ [479] an der
    Segmentgruppe erfüllt ist."
    A key is a mention if
    - it is an operand of an expression: a logical operator stands before or after it, or
    - it stands inside a line and follows the word "Bedingung(en)", or
    - it stands inside a line and its number is not greater than the number of the definition that it stands in.
      The definitions of a cell that share a line are in ascending order.
    A key at the start of a line that is no operand always opens a definition: the package tables list their
    definitions line by line, but not in ascending order.
    """
    text_before, text_after = text[: key.start()], text[key.end() :]
    if text_before.rstrip(" \t\n(").endswith(_LOGICAL_OPERATORS) or text_after.lstrip(" \t\n)").startswith(
        _LOGICAL_OPERATORS
    ):
        return True
    line_before = text_before.rsplit("\n", maxsplit=1)[-1]
    if not line_before.strip():
        return False
    is_out_of_order = number_of_open_definition is not None and int(key.group(1)) <= number_of_open_definition
    return _WORD_BEFORE_A_MENTION.search(line_before) is not None or is_out_of_order


def split_into_definitions(
    conditions_text: str, number_of_open_definition: int | None = None
) -> tuple[str, list[tuple[str, str]]]:
    """
    Splits the text of a conditions cell into the text before its first definition and its definitions (key, text).
    The text before the first definition continues the definition that the cell before left open;
    ``number_of_open_definition`` is the number of that definition.
    The texts are returned as they are in the cell, with their line breaks.
    """
    opening_keys: list[re.Match[str]] = []
    for key in _CONDITION_KEY.finditer(conditions_text):
        if not _is_mention(conditions_text, key, number_of_open_definition):
            opening_keys.append(key)
            number_of_open_definition = int(key.group(1))
    if not opening_keys:
        return conditions_text, []
    ends = [key.start() for key in opening_keys[1:]] + [len(conditions_text)]
    definitions = [
        (key.group(1), conditions_text[key.end() : end]) for key, end in zip(opening_keys, ends, strict=True)
    ]
    return conditions_text[: opening_keys[0].start()], definitions


def _keep_longer_text(conditions: dict[str, str], key: str, text: str) -> None:
    """Stores the text of a condition unless the condition already has a text that is at least as long."""
    existing_text = conditions.get(key)
    if existing_text is None or len(text) > len(existing_text):
        conditions[key] = text


def parse_conditions_from_string(
    conditions_text: str,
    edifact_format: EdifactFormat,
    conditions_dict: dict[EdifactFormat, dict[str, str]],
    line_breaks: LineBreakResolver | None = None,
) -> dict[EdifactFormat, dict[str, str]]:
    """
    Takes string with some conditions and sorts it into a dict.
    A condition key that the text of another condition only mentions does not open a condition, see _is_mention.
    ``line_breaks`` holds the line break decisions of the document; without it every line break gets its default.
    """
    _, definitions = split_into_definitions(conditions_text)
    line_breaks = line_breaks or LineBreakResolver()
    for key, text in definitions:
        running_text = line_breaks.to_running_text(edifact_format.value, key, text)
        _keep_longer_text(conditions_dict[edifact_format], key, running_text)
    return conditions_dict
