from typing import Any

import pandas as pd
import pytest
from docx.shared import Length, Twips

from kohlrahbi.docxtablecells import BodyCell
from kohlrahbi.linebreaks import (
    JOINED_BREAK,
    NAMES,
    LineBreak,
    LineBreakDecisions,
    LineBreakResolver,
    LineBreaksOfFormat,
)
from unittests.cellparagraph import CellParagraph

left_indent_length: Length = Twips(64)


class TestBodyCell:
    """
    This test class contains all tests of the BodyCell class
    """

    @pytest.mark.parametrize(
        ["body_cell_paragraphs", "expected_dataframe"],
        [
            pytest.param(
                [
                    CellParagraph(
                        text="Nachrichten-Referenznummer\tX\tX\tX",
                        tabstop_positions=[Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["Nachrichten-Referenznummer"],
                        "Beschreibung": [""],
                        "11016": ["X"],
                        "11017": ["X"],
                        "11018": ["X"],
                        "Bedingung": [""],
                    }
                ),
                id="11016 | 11017 | 11018: Qualifier - Nachrichten-Referenznummer",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="UN\tUN/CEFACT\tX\tX\tX",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["UN"],
                        "Beschreibung": ["UN/CEFACT"],
                        "11016": ["X"],
                        "11017": ["X"],
                        "11018": ["X"],
                        "Bedingung": [""],
                    }
                ),
                id="11016 | 11017 | 11018: Code - UN",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="93\tDatum Vertragsende\tX\tX",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064)],
                        left_indent_length=Twips(64),
                    )
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["93"],
                        "Beschreibung": ["Datum Vertragsende"],
                        "11016": ["X"],
                        "11017": ["X"],
                        "11018": [""],
                        "Bedingung": [""],
                    }
                ),
                id="11016 | 11017: Code - 93 - only two X",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="157\tGültigkeit, Beginndatum\tX",
                        tabstop_positions=[Twips(693), Twips(5026)],
                        left_indent_length=Twips(64),
                    )
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["157"],
                        "Beschreibung": ["Gültigkeit, Beginndatum"],
                        "11016": [""],
                        "11017": [""],
                        "11018": ["X"],
                        "Bedingung": [""],
                    }
                ),
                id="11018: Code - 157 - only one X",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="E_0400\tEBD Nr. E_0400\tX [492]\tX [492]",
                        tabstop_positions=[Twips(693), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    )
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["E_0400"],
                        "Beschreibung": ["EBD Nr. E_0400"],
                        "11016": [""],
                        "11017": ["X [492]"],
                        "11018": ["X [492]"],
                        "Bedingung": [""],
                    }
                ),
                id="11017 | 11018: Code - E_0400 - X with condition",
            ),
        ],
    )
    def test_body_cell_parse_with_one_line(
        self, get_ahb_table_with_multiple_paragraphs: Any, body_cell_paragraphs: Any, expected_dataframe: Any
    ) -> None:
        table = get_ahb_table_with_multiple_paragraphs(body_cell_paragraphs=body_cell_paragraphs)

        indicator_tabstop_positions: list[int] = [Twips(693), Twips(3088), Twips(4064), Twips(5026)]

        bc: BodyCell = BodyCell(
            table_cell=table.row_cells(0)[0],
            left_indent_position=Twips(64),
            indicator_tabstop_positions=indicator_tabstop_positions,
        )

        empty_ahb_row: pd.DataFrame = pd.DataFrame(
            {
                "Segment Gruppe": [""],
                "Segment": [""],
                "Datenelement": [""],
                "Segment ID": [""],
                "Codes und Qualifier": [""],
                "Beschreibung": [""],
                "11016": [""],
                "11017": [""],
                "11018": [""],
                "Bedingung": [""],
            }
        )

        df = bc.parse(ahb_row_dataframe=empty_ahb_row)

        assert df.equals(expected_dataframe)

    @pytest.mark.parametrize(
        ["body_cell_paragraphs", "empty_ahb_row", "expected_dataframe"],
        [
            pytest.param(
                [
                    CellParagraph(
                        text="EM\tElektronische Post\tX [1P0..1]\tX [1P0..1]\tX [1P0..1]",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="FX\tTelefax\tX [1P0..1]\tX [1P0..1]\tX [1P0..1]",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="TE\tTelefon\tX [1P0..1]\tX [1P0..1]\tX [1P0..1]",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": [""],
                        "Beschreibung": [""],
                        "11016": [""],
                        "11017": [""],
                        "11018": [""],
                        "Bedingung": [""],
                    }
                ),
                pd.DataFrame(
                    {
                        "Segment Gruppe": ["", "", ""],
                        "Segment": ["", "", ""],
                        "Datenelement": ["", "", ""],
                        "Segment ID": ["", "", ""],
                        "Codes und Qualifier": ["EM", "FX", "TE"],
                        "Beschreibung": ["Elektronische Post", "Telefax", "Telefon"],
                        "11016": ["X [1P0..1]", "X [1P0..1]", "X [1P0..1]"],
                        "11017": ["X [1P0..1]", "X [1P0..1]", "X [1P0..1]"],
                        "11018": ["X [1P0..1]", "X [1P0..1]", "X [1P0..1]"],
                        "Bedingung": ["", "", ""],
                    }
                ),
                id="11016 | 11017 | 11018: SG3 COM 3155",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="9\tGS1\tX\tX\tX",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="293\tDE, BDEW\tX\tX\tX",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="(Bundesverband der",
                        tabstop_positions=[],
                        left_indent_length=Twips(693),
                    ),
                    CellParagraph(
                        text="Energie- und",
                        tabstop_positions=[],
                        left_indent_length=Twips(693),
                    ),
                    CellParagraph(
                        text="Wasserwirtschaft e.V.)",
                        tabstop_positions=[],
                        left_indent_length=Twips(693),
                    ),
                    CellParagraph(
                        text="332\tDE, DVGW Service &\tX\tX\tX",
                        tabstop_positions=[Twips(693), Twips(3088), Twips(4064), Twips(5026)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="Consult GmbH",
                        tabstop_positions=[],
                        left_indent_length=Twips(693),
                    ),
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": [""],
                        "Beschreibung": [""],
                        "11016": [""],
                        "11017": [""],
                        "11018": [""],
                        "Bedingung": [""],
                    }
                ),
                pd.DataFrame(
                    {
                        "Segment Gruppe": ["", "", ""],
                        "Segment": ["", "", ""],
                        "Datenelement": ["", "", ""],
                        "Segment ID": ["", "", ""],
                        "Codes und Qualifier": ["9", "293", "332"],
                        "Beschreibung": [
                            "GS1",
                            "DE, BDEW (Bundesverband der Energie- und Wasserwirtschaft e.V.)",
                            "DE, DVGW Service & Consult GmbH",
                        ],
                        "11016": ["X", "X", "X"],
                        "11017": ["X", "X", "X"],
                        "11018": ["X", "X", "X"],
                        "Bedingung": ["", "", ""],
                    }
                ),
                id="11016 | 11017 | 11018: SG2 NAD 3055",
            ),
            pytest.param(
                [
                    CellParagraph(
                        text="ORDER\tBestellung\tX",
                        tabstop_positions=[Twips(693), Twips(3088)],
                        left_indent_length=Twips(64),
                    ),
                    CellParagraph(
                        text="S",
                        tabstop_positions=[],
                        left_indent_length=Twips(64),
                    ),
                ],
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": [""],
                        "Beschreibung": [""],
                        "17001": [""],
                        "Bedingung": [""],
                    }
                ),
                pd.DataFrame(
                    {
                        "Segment Gruppe": [""],
                        "Segment": [""],
                        "Datenelement": [""],
                        "Segment ID": [""],
                        "Codes und Qualifier": ["ORDERS"],
                        "Beschreibung": ["Bestellung"],
                        "17001": ["X"],
                        "Bedingung": [""],
                    }
                ),
                id="17001: - UNH 0065 ORDERS",
            ),
        ],
    )
    def test_body_cell_parse_with_multiple_lines(
        self,
        get_ahb_table_with_multiple_paragraphs: Any,
        body_cell_paragraphs: Any,
        empty_ahb_row: Any,
        expected_dataframe: Any,
    ) -> None:
        table = get_ahb_table_with_multiple_paragraphs(body_cell_paragraphs=body_cell_paragraphs)

        indicator_tabstop_positions: list[int] = [Twips(693), Twips(3088), Twips(4064), Twips(5026)]

        bc: BodyCell = BodyCell(
            table_cell=table.row_cells(0)[0],
            left_indent_position=Twips(64),
            indicator_tabstop_positions=indicator_tabstop_positions,
        )

        df = bc.parse(ahb_row_dataframe=empty_ahb_row)

        assert df.equals(expected_dataframe)

    NAME_IN_THREE_LINES = (
        CellParagraph(
            text="Versionsnummer der zugrundeliegenden BDEW-\tX",
            tabstop_positions=[Twips(3088)],
            left_indent_length=Twips(64),
        ),
        CellParagraph(text="Nachrichtenbeschrei", tabstop_positions=[], left_indent_length=Twips(64)),
        CellParagraph(text="bung", tabstop_positions=[], left_indent_length=Twips(64)),
        CellParagraph(
            text="Z38\tMesslokationsänderun\tX",
            tabstop_positions=[Twips(693), Twips(3088)],
            left_indent_length=Twips(64),
        ),
        CellParagraph(text="g vom NB", tabstop_positions=[], left_indent_length=Twips(693)),
    )

    def parse_name_in_three_lines(
        self, get_ahb_table_with_multiple_paragraphs: Any, line_breaks: LineBreaksOfFormat | None
    ) -> pd.DataFrame:
        table = get_ahb_table_with_multiple_paragraphs(body_cell_paragraphs=list(self.NAME_IN_THREE_LINES))
        body_cell = BodyCell(
            table_cell=table.row_cells(0)[0],
            left_indent_position=Twips(64),
            indicator_tabstop_positions=[Twips(693), Twips(3088)],
            line_breaks=line_breaks,
        )
        columns = ["Segment Gruppe", "Segment", "Datenelement", "Segment ID", "Codes und Qualifier", "Beschreibung"]
        return body_cell.parse(ahb_row_dataframe=pd.DataFrame({column: [""] for column in [*columns, "17001"]}))

    def test_line_breaks_of_a_name_get_their_default_without_a_decision(
        self, get_ahb_table_with_multiple_paragraphs: Any
    ) -> None:
        line_breaks = LineBreaksOfFormat(LineBreakResolver(), "ORDERS")

        df = self.parse_name_in_three_lines(get_ahb_table_with_multiple_paragraphs, line_breaks)

        # a line break is a space; in front of a known word ending ("g") it is nothing
        assert list(df["Codes und Qualifier"]) == [
            "Versionsnummer der zugrundeliegenden BDEW- Nachrichtenbeschrei bung",
            "Z38",
        ]
        assert list(df["Beschreibung"]) == ["", "Messlokationsänderung vom NB"]
        assert list(df["17001"]) == ["X", "X"]
        assert line_breaks.line_breaks.undecided == {
            (NAMES, ""): {
                "Versionsnummer der zugrundeliegenden BDEW-\nNachrichtenbeschrei\nbung": None,
                f"Messlokationsänderun{JOINED_BREAK}g vom NB": None,
            }
        }
        without_line_breaks = self.parse_name_in_three_lines(get_ahb_table_with_multiple_paragraphs, None)
        assert without_line_breaks.equals(df)

    def test_line_breaks_of_a_name_get_their_decisions(self, get_ahb_table_with_multiple_paragraphs: Any) -> None:
        decisions = LineBreakDecisions(document="AHB_ORDERS_1.1a.docx", sha256="abc")
        decisions.decide(NAMES, "", LineBreak("BDEW-", "Nachrichtenbeschrei", False), "join")
        decisions.decide(NAMES, "", LineBreak("Nachrichtenbeschrei", "bung", False), "join")
        decisions.decide(NAMES, "", LineBreak("Messlokationsänderun", "g", False), "space")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "ORDERS")

        df = self.parse_name_in_three_lines(get_ahb_table_with_multiple_paragraphs, line_breaks)

        assert list(df["Codes und Qualifier"]) == [
            "Versionsnummer der zugrundeliegenden BDEW-Nachrichtenbeschreibung",
            "Z38",
        ]
        assert list(df["Beschreibung"]) == ["", "Messlokationsänderun g vom NB"]
        assert not line_breaks.line_breaks.undecided
