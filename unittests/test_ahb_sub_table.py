"""
This module contains all tests regarding the AhbSubTable class
"""

from pathlib import Path

import docx
import pandas as pd
import pytest
from docx.table import Table

from kohlrahbi.ahbtable.ahbsubtable import AhbSubTable
from kohlrahbi.docxtablecells import BedingungCell
from kohlrahbi.linebreaks import NAMES, LineBreak, LineBreakDecisions, LineBreakResolver, LineBreaksOfFormat
from kohlrahbi.read_functions import get_ahb_table, get_all_paragraphs_and_tables
from kohlrahbi.unfoldedahb import UnfoldedAhb


class TestAhbSubTable:
    """
    All tests regarding the AhbSubTable class
    """

    def test_from_table(self) -> None:
        """
        Test the instantiation of a AhbSubTable

        This method tests the instantiation of an AhbSubTable object by creating a word reader object,
        extracting the table from the document, and checking if the resulting object is an instance of AhbSubTable.

        Raises:
            TypeError: If the input is not a docx table instance.
        """
        ahb_file_path: Path = Path.cwd() / Path(
            "unittests/test-edi-energy-mirror-repo/docx_files/UTILMD-11042-test.docx"
        )
        doc = docx.Document(str(ahb_file_path))  # Creating word reader object.
        all_paragraphs_and_tables = list(get_all_paragraphs_and_tables(parent=doc))

        # the first item in a word file seems to be always a paragraph. So we need the second item.
        docx_table = all_paragraphs_and_tables[1]

        if isinstance(docx_table, Table):
            ahb_sub_table = AhbSubTable.from_table_with_header(docx_table=docx_table)

            assert isinstance(ahb_sub_table, AhbSubTable)
        else:
            raise TypeError("You did not pass a docx table instance.")

    @pytest.mark.parametrize(
        "docx_path, segment_id, segment_code",
        [
            pytest.param(
                Path(__file__).parent
                / Path(
                    # pylint: disable=line-too-long
                    "test-files/docx_files/UTILMDAHBStrom-informatorischeLesefassung1.2aKonsolidierteLesefassungmitFehlerkorrekturenStand05.04.2024_99991231_20240405.docx"
                ),
                "00003",
                "UNH",
            ),
            pytest.param(
                Path(__file__).parent
                / Path(
                    # pylint: disable=line-too-long
                    "test-files/docx_files/UTILMDAHBStrom-informatorischeLesefassung1.2aKonsolidierteLesefassungmitFehlerkorrekturenStand05.04.2024_99991231_20240405.docx"
                ),
                "00004",
                "BGM",
            ),
            pytest.param(
                Path(__file__).parent
                / Path(
                    # pylint: disable=line-too-long
                    "test-files/docx_files/UTILMDAHBStrom-informatorischeLesefassung1.2aKonsolidierteLesefassungmitFehlerkorrekturenStand05.04.2024_99991231_20240405.docx"
                ),
                "00540",
                "UNT",
            ),
        ],
    )
    def test_segment_id_parsing(self, docx_path: Path, segment_id: str, segment_code: str) -> None:
        """
        https://github.com/Hochfrequenz/kohlrahbi/issues/304
        """
        assert docx_path.exists()
        doc = docx.Document(str(docx_path))  # Creating word reader object.
        ahb_table = get_ahb_table(document=doc, pruefi="55109")
        assert ahb_table is not None
        unfolded_ahb = UnfoldedAhb.from_ahb_table(ahb_table=ahb_table, pruefi="55109")
        assert unfolded_ahb is not None
        flat_ahb = unfolded_ahb.convert_to_flat_ahb()
        assert flat_ahb is not None
        assert any(line for line in flat_ahb.lines if line.segment_id is not None)
        assert any(
            line for line in flat_ahb.lines if line.segment_id == segment_id and line.segment_code == segment_code
        )


def test_condition_text_that_continues_after_a_page_break_gets_the_line_break_decisions() -> None:
    dataframe = pd.DataFrame(
        {"Bedingung": ["[931] Format: ZZZ = +00", "[493] Wenn MP-ID in NAD+MR (Nachrichtenempfäng"]}
    )
    cell = docx.Document().add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "er) aus Sparte\nGas\n\n[492] Wenn MP-ID in NAD+MR aus Sparte Strom"
    decisions = LineBreakDecisions(document="AHB_INVOIC_1.0a.docx", sha256="abc")
    decisions.decide("INVOIC", "493", LineBreak("(Nachrichtenempfäng", "er)", True), "join")
    line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "INVOIC")

    combined_text = AhbSubTable.combine_condition_text(dataframe, cell)

    assert list(dataframe["Bedingung"]) == ["[931] Format: ZZZ = +00", ""]
    assert BedingungCell.beautify_bedingungen(combined_text, line_breaks) == (
        "[493] Wenn MP-ID in NAD+MR (Nachrichtenempfänger) aus Sparte Gas\n[492] Wenn MP-ID in NAD+MR aus Sparte Strom"
    )
    # without a decision the row break gets its default, a space
    text_without_decisions = BedingungCell.beautify_bedingungen(combined_text)
    assert text_without_decisions.startswith("[493] Wenn MP-ID in NAD+MR (Nachrichtenempfäng er) aus")


def test_row_break_of_a_condition_has_the_same_name_as_in_the_conditions_json() -> None:
    """The name of the row break does not depend on the decision for the line break in front of it."""
    decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
    decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
    decisions.decide("IFTSTA", "155", LineBreak("Cases", "der", True), "space")
    line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")
    text_of_last_row = BedingungCell.beautify_bedingungen(
        "[931] Format: ZZZ = +00\n[155] Wenn im Rahmen des Use-\nCases", line_breaks
    )
    assert text_of_last_row == "[931] Format: ZZZ = +00\n[155] Wenn im Rahmen des Use-Cases"
    dataframe = pd.DataFrame({"Bedingung": [text_of_last_row]})
    cell = docx.Document().add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "der Messlokation vorhanden"

    combined_text = AhbSubTable.combine_condition_text(dataframe, cell, line_breaks)

    # the name of the row break is Cases⏎der, also after the join in front of it
    assert BedingungCell.beautify_bedingungen(combined_text, line_breaks) == (
        "[931] Format: ZZZ = +00\n[155] Wenn im Rahmen des Use-Cases der Messlokation vorhanden"
    )
    assert line_breaks.line_breaks.count_undecided() == 0


class TestRowThatContinuesAfterAPageBreak:
    COLUMNS = ("Segment Gruppe", "Segment", "Datenelement", "Segment ID", "Codes und Qualifier", "Beschreibung")

    def table_and_broken_line(self, beschreibung: str) -> tuple[pd.DataFrame, pd.DataFrame]:
        table = pd.DataFrame({column: [""] for column in [*self.COLUMNS, "17001", "Bedingung"]})
        table.loc[0, ["Codes und Qualifier", "Beschreibung", "17001"]] = ["Z38", "Messlokationsänderu", "X [1]"]
        broken_line = pd.DataFrame({column: [""] for column in table.columns})
        broken_line.loc[0, ["Beschreibung", "17001"]] = [beschreibung, "∧ [2]"]
        return table, broken_line

    @pytest.mark.parametrize(
        "beschreibung, expected",
        [
            pytest.param("vom NB an MSB", "Messlokationsänderu vom NB an MSB", id="space"),
            pytest.param("ng vom NB", "Messlokationsänderu ng vom NB", id="word that continues"),
            pytest.param("ung vom NB", "Messlokationsänderuung vom NB", id="known word ending"),
        ],
    )
    def test_line_break_of_a_name_gets_its_default_without_a_decision(self, beschreibung: str, expected: str) -> None:
        table, broken_line = self.table_and_broken_line(beschreibung)

        AhbSubTable.add_broken_line(table, broken_line)

        assert table.at[0, "Beschreibung"] == expected
        assert table.at[0, "Codes und Qualifier"] == "Z38"
        assert table.at[0, "17001"] == "X [1] ∧ [2]"  # an expression has no line break decisions

    def test_line_break_of_a_name_gets_its_decision(self) -> None:
        table, broken_line = self.table_and_broken_line("ng vom NB")
        decisions = LineBreakDecisions(document="AHB_ORDERS_1.1a.docx", sha256="abc")
        decisions.decide(NAMES, "", LineBreak("Messlokationsänderu", "ng", False), "join")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "ORDERS")

        AhbSubTable.add_broken_line(table, broken_line, line_breaks)

        assert table.at[0, "Beschreibung"] == "Messlokationsänderung vom NB"
        assert not line_breaks.line_breaks.undecided
