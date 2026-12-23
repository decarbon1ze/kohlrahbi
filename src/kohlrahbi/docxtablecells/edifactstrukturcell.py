"""
This module contains the class EdifactStrukturCell
"""

import re

import pandas as pd
from docx.table import _Cell
from pydantic import BaseModel, ConfigDict

from kohlrahbi.linebreaks import LineBreaksOfFormat, has_line_break

_segment_group_pattern = re.compile(r"^SG\d+$")
_segment_pattern = re.compile(r"^[A-Z]{3}$")
_data_element_pattern = re.compile(r"^\d{4}$")
_segment_id_pattern = re.compile(r"^[A-Z\d]\d{4}$")


def _is_edifact_struktur(text: str) -> bool:
    """Checks if the text is a segment group, a segment, a data element or a segment ID, and no section name."""
    patterns = (_segment_group_pattern, _segment_pattern, _data_element_pattern, _segment_id_pattern)
    return any(pattern.match(text) for pattern in patterns)


# pylint: disable=too-few-public-methods
class EdifactStrukturCell(BaseModel):
    """
    EdifactStrukturCell contains all information and a method
    to extract the segment name, segment group, segment and data element.
    """

    table_cell: _Cell
    edifact_struktur_cell_left_indent_position: int
    line_breaks: LineBreaksOfFormat | None = None
    """The line break decisions for the section name of the cell. Without them every line break becomes a space."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    def parse(self, ahb_row_dataframe: pd.DataFrame) -> pd.DataFrame:
        """Parses a paragraph in the edifact struktur column and puts the information into the appropriate columns

        Args:
            table_cell (Cell): edifact struktur cell
            dataframe (pd.DataFrame): Contains all infos
            row_index (int): Current index of the DataFrame
            edifact_struktur_cell_left_indent_position (int): Position of the left indent from the indicator edifact
                struktur cell
        """

        # a paragraph of the cell is a line of its text
        joined_text = "\n".join(p.text for p in self.table_cell.paragraphs)
        splitted_text_at_tabs = joined_text.split("\t")

        row_index = ahb_row_dataframe.index.max()

        for text_with_line_breaks in splitted_text_at_tabs:
            text = text_with_line_breaks.replace("\n", " ")
            if has_line_break(text_with_line_breaks) and not _is_edifact_struktur(text):
                # A section name can stand in more than one line. Each line break becomes a space or nothing.
                line_breaks = self.line_breaks or LineBreaksOfFormat.without_decisions()
                text = line_breaks.section_name_to_running_text(text_with_line_breaks)
            if _segment_group_pattern.match(text):
                ahb_row_dataframe.at[row_index, "Segment Gruppe"] = text
            elif _segment_pattern.match(text):
                ahb_row_dataframe.at[row_index, "Segment"] = text
            elif _data_element_pattern.match(text):
                ahb_row_dataframe.at[row_index, "Datenelement"] = text
            elif _segment_id_pattern.match(text):
                ahb_row_dataframe.at[row_index, "Segment ID"] = text
            elif text != "":
                ahb_row_dataframe.at[row_index, "Segment Gruppe"] = text
        return ahb_row_dataframe
