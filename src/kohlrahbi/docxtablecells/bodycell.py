"""
This module contains the class BodyCell
"""

from typing import cast

import pandas as pd
from docx.table import _Cell
from docx.text.paragraph import Paragraph
from pydantic import BaseModel, ConfigDict

from kohlrahbi.linebreaks import JOINED_BREAK, LineBreaksOfFormat, has_line_break
from kohlrahbi.models.flat_ahb_reader import FlatAhbCsvReader
from kohlrahbi.table_header import get_tabstop_positions

INDEX_OF_CODES_AND_QUALIFIER_COLUMN = 4
INDEXES_OF_NAME_COLUMNS = (INDEX_OF_CODES_AND_QUALIFIER_COLUMN, INDEX_OF_CODES_AND_QUALIFIER_COLUMN + 1)
"""The columns "Codes und Qualifier" and "Beschreibung": the line break decisions for names apply to their texts."""
KNOW_SUFFIXES = {
    "g",
    "ung",
    "gs-",
    "vall",
    "n",
    "m",
    "t",
    "rage",
    "sgrund",
}  # only a temporary and incomplete list to  filter some cases, not intended as NLP


def starts_with_known_suffix(text: str) -> bool:
    """Checks if the text starts with a word ending, so that it continues the word of the line before."""
    return any(text.startswith(suffix + " ") for suffix in KNOW_SUFFIXES)


class BodyCell(BaseModel):
    """
    BodyCell contains all information and a method
    to extract dataelement/qualifier, the name of the dataelement
    as well as the conditions for each Prüfidentifikator.
    """

    table_cell: _Cell
    left_indent_position: int
    indicator_tabstop_positions: list[int]
    line_breaks: LineBreaksOfFormat | None = None
    """
    The line break decisions for the names of the cell. Without them a line break becomes a space,
    or nothing in front of a known word ending.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    # This function has a lot of branches; that's inherent to the parsing logic, not easily avoidable.
    def parse(self, ahb_row_dataframe: pd.DataFrame) -> pd.DataFrame:
        """Parses a paragraph in the middle column and puts the information into the appropriate columns

        Args:
            paragraph (Paragraph): Current paragraph in the edifact struktur cell
            dataframe (pd.DataFrame): Contains all infos
            left_indent_position (int): Position of the left indent from the indicator middle cell
            tabstop_positions (list[int]): All tabstop positions of the indicator middle cell
        """

        def add_text_to_column(row_index: int, column_index: int, text: str) -> None:
            if len(text) > 0:
                existing_text = cast(str, ahb_row_dataframe.iat[row_index, column_index])
                if len(existing_text) > 0:
                    joins = starts_with_known_suffix(text) or len(text) == 1
                    if column_index in INDEXES_OF_NAME_COLUMNS:
                        # the line break stays in the text until the end of the cell, see below
                        text = (JOINED_BREAK if joins else "\n") + text
                    elif not joins:
                        text = " " + text
                ahb_row_dataframe.iat[row_index, column_index] = existing_text + text

        def handle_code_or_qualifier_entry(
            splitted_text_at_tabs: list[str], row_index: int, is_first_iteration: bool
        ) -> int:
            if (  # pylint: disable=protected-access
                FlatAhbCsvReader._is_value_pool_entry(candidate=splitted_text_at_tabs[0])
                and len(splitted_text_at_tabs) >= 2
            ):
                if not is_first_iteration:
                    ahb_row_dataframe.loc[ahb_row_dataframe.index.max() + 1, :] = ""
                    row_index += 1
            add_text_to_column(row_index, INDEX_OF_CODES_AND_QUALIFIER_COLUMN, splitted_text_at_tabs.pop(0))
            return row_index

        def handle_tab_stops(
            paragraph: Paragraph, splitted_text_at_tabs: list[str], row_index: int, column_indezes: list[int]
        ) -> None:
            tab_stops_in_current_paragraph = get_tabstop_positions(paragraph=paragraph)
            if len(tab_stops_in_current_paragraph) == len(splitted_text_at_tabs) - 1:
                # we have remaining parts from a qualifier or code
                tab_stops_in_current_paragraph = [
                    paragraph.paragraph_format.left_indent,
                    *tab_stops_in_current_paragraph,
                ]
            for tabstop in tab_stops_in_current_paragraph:
                for indicator_tabstop_position, column_index in zip(
                    self.indicator_tabstop_positions, column_indezes, strict=False
                ):
                    if tabstop == indicator_tabstop_position:
                        add_text_to_column(row_index, column_index, splitted_text_at_tabs.pop(0))

        def handle_no_tab_stops(splitted_text_at_tabs: list[str], row_index: int) -> None:
            if splitted_text_at_tabs:
                column_index = ahb_row_dataframe.columns.get_loc("Beschreibung")
                assert isinstance(column_index, int)
                add_text_to_column(row_index, column_index, splitted_text_at_tabs.pop(0))

        cell_is_empty = self.table_cell.paragraphs[0].text == ""
        if cell_is_empty:
            return ahb_row_dataframe

        is_first_iteration = True

        for paragraph in self.table_cell.paragraphs:
            row_index = ahb_row_dataframe.index.max()
            paragraph.text = paragraph.text.replace("\xa0", "")
            splitted_text_at_tabs = paragraph.text.split("\t")

            if paragraph.paragraph_format.left_indent == self.left_indent_position:
                row_index = handle_code_or_qualifier_entry(splitted_text_at_tabs, row_index, is_first_iteration)
                column_indezes = list(
                    range(
                        INDEX_OF_CODES_AND_QUALIFIER_COLUMN + 1,
                        INDEX_OF_CODES_AND_QUALIFIER_COLUMN + 1 + len(self.indicator_tabstop_positions),
                    )
                )
            else:
                if splitted_text_at_tabs[0] == "":
                    del splitted_text_at_tabs[0]
                column_indezes = list(
                    range(
                        INDEX_OF_CODES_AND_QUALIFIER_COLUMN + 1,
                        INDEX_OF_CODES_AND_QUALIFIER_COLUMN + 1 + len(self.indicator_tabstop_positions),
                    )
                )

            if self.has_paragraph_tabstops(paragraph=paragraph):
                handle_tab_stops(paragraph, splitted_text_at_tabs, row_index, column_indezes)
            else:
                handle_no_tab_stops(splitted_text_at_tabs, row_index)

            is_first_iteration = False

        # A name can stand in more than one line of the cell. Each line break becomes a space or nothing.
        line_breaks = self.line_breaks or LineBreaksOfFormat.without_decisions()
        for row_index in range(len(ahb_row_dataframe.index)):
            for column_index in INDEXES_OF_NAME_COLUMNS:
                name = cast(str, ahb_row_dataframe.iat[row_index, column_index])
                if has_line_break(name):
                    ahb_row_dataframe.iat[row_index, column_index] = line_breaks.name_to_running_text(name)
                else:
                    ahb_row_dataframe.iat[row_index, column_index] = name.replace(JOINED_BREAK, "").replace("\n", " ")

        return ahb_row_dataframe

    def has_paragraph_tabstops(self, paragraph: Paragraph) -> bool:
        """
        Checks if the given paragraph contains tabstops
        """
        tab_stops = list(paragraph.paragraph_format.tab_stops)
        return any(tab_stops)
