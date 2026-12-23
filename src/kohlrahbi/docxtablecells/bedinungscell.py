"""
This module contains the class BedingungCell
"""

from typing import cast

import pandas as pd
from docx.table import _Cell
from pydantic import BaseModel, ConfigDict

from kohlrahbi.ahbtable.ahbcondtions import split_into_definitions
from kohlrahbi.linebreaks import LineBreakResolver, LineBreaksOfFormat


class BedingungCell(BaseModel):
    """
    BedingungCell contains all information and a method
    to extract the Bedingungen of an AHB Bedingung cell.
    """

    table_cell: _Cell
    line_breaks: LineBreaksOfFormat | None = None
    """The line break decisions for the conditions of the cell. Without them every line break becomes a space."""
    text: str | None = None
    """The text to parse in place of the text of the cell: the cell together with the row that it continues."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    def parse(self, ahb_row_dataframe: pd.DataFrame) -> pd.DataFrame:
        """
        Parses a cell in the Bedingung column and puts the information into the appropriate column of the dataframe.
        """
        text = self.table_cell.text if self.text is None else self.text
        bedingung = self.beautify_bedingungen(text, self.line_breaks)

        row_index = ahb_row_dataframe.index.max()
        existing_bedingung = cast(str, ahb_row_dataframe.at[row_index, "Bedingung"])
        ahb_row_dataframe.at[row_index, "Bedingung"] = existing_bedingung + bedingung
        return ahb_row_dataframe

    # pylint: disable=line-too-long
    @staticmethod
    def beautify_bedingungen(bedingung: str, line_breaks: LineBreaksOfFormat | None = None) -> str:
        """
        Writes each Bedingung of a cell as running text in a line of its own.
        The condition texts are the same as in the conditions.json: a condition key that the text of another
        condition only mentions starts no line, and ``line_breaks`` decides whether a line break of the cell
        becomes a space or nothing. Without ``line_breaks`` every line break becomes a space.

        Example input:
        [494] Das hier genannte\nDatum muss der Zeitpunkt sein, zu dem das Dokument erstellt wurde, oder ein Zeitpunkt, der davor liegt\n[931] Format: ZZZ = +00
        result:
        [494] Das hier genannte Datum muss der Zeitpunkt sein, zu dem das Dokument erstellt wurde, oder ein Zeitpunkt, der davor liegt
        [931] Format: ZZZ = +00
        """
        line_breaks = line_breaks or LineBreaksOfFormat(LineBreakResolver(), "")
        text_before_first_bedingung, definitions = split_into_definitions(bedingung)
        bedingungen = "\n".join(
            f"[{key}] {line_breaks.to_running_text(key, text)}".rstrip() for key, text in definitions
        )
        return " ".join([*text_before_first_bedingung.split(), bedingungen]).strip()
