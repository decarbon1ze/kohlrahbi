from typing import Any

import pandas as pd
import pytest
from docx.shared import Twips

from kohlrahbi.docxtablecells import BedingungCell
from kohlrahbi.linebreaks import LineBreak, LineBreakDecisions, LineBreakResolver, LineBreaksOfFormat
from unittests.cellparagraph import CellParagraph


class TestBedingungCell:
    @pytest.mark.parametrize(
        ["bedingung_cell_paragraph", "expected_dataframe"],
        [
            pytest.param(
                [
                    CellParagraph(
                        text="[494] Das hier genannte\nDatum muss der\nZeitpunkt sein, zu dem\ndas Dokument erstellt\nwurde, oder ein\nZeitpunkt, der davor liegt\n\n[931] Format: ZZZ = +00",
                        tabstop_positions=None,
                        left_indent_length=Twips(48),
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
                        "Bedingung": [
                            "[494] Das hier genannte Datum muss der Zeitpunkt sein, zu dem das Dokument erstellt wurde, oder ein Zeitpunkt, der davor liegt\n[931] Format: ZZZ = +00"
                        ],
                    }
                ),
                id="11016 | 11017 | 11018: Nachrichten-Kopfsegment",
            ),
        ],
    )
    def test_edifact_struktur_cell_parser(
        self, get_ahb_table_with_multiple_paragraphs: Any, bedingung_cell_paragraph: Any, expected_dataframe: Any
    ) -> None:
        table = get_ahb_table_with_multiple_paragraphs(body_cell_paragraphs=bedingung_cell_paragraph)

        bc: BedingungCell = BedingungCell(table_cell=table.row_cells(0)[0])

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
        "bedingung, expected",
        [
            pytest.param(
                "[494] Das hier genannte\nDatum muss der Zeitpunkt sein\n\n[931] Format: ZZZ = +00",
                "[494] Das hier genannte Datum muss der Zeitpunkt sein\n[931] Format: ZZZ = +00",
                id="each Bedingung in a line of its own",
            ),
            pytest.param(
                "[2010] Segmentgruppe ist genau einmal\nanzugeben, bei der die Bedingungen [266] ∧ [479]\n"
                "an der Segmentgruppe erfüllt ist.\n[2011] Segment ist einmal anzugeben",
                "[2010] Segmentgruppe ist genau einmal anzugeben, bei der die Bedingungen [266] ∧ [479] "
                "an der Segmentgruppe erfüllt ist.\n[2011] Segment ist einmal anzugeben",
                id="a mentioned Bedingung starts no line",
            ),
            pytest.param(
                "[68] Es sind nur die Artikel-ID erlaubt, die im  Kapitel 3 stehen ",
                "[68] Es sind nur die Artikel-ID erlaubt, die im Kapitel 3 stehen",
                id="whitespace is normalized",
            ),
            pytest.param(
                "vorhanden ist\n[931] Format: ZZZ = +00",
                "vorhanden ist [931] Format: ZZZ = +00",
                id="text before the first Bedingung continues the row before",
            ),
            pytest.param("", "", id="empty cell"),
        ],
    )
    def test_beautify_bedingungen(self, bedingung: str, expected: str) -> None:
        assert BedingungCell.beautify_bedingungen(bedingung) == expected

    def test_beautify_bedingungen_applies_the_line_break_decisions(self) -> None:
        decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
        decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        decisions.decide("IFTSTA", "155", LineBreak('"Messlokationsänderu', "ng", False), "join")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")
        bedingung = '[155] Wenn im Rahmen des Use-\nCases\n"Messlokationsänderu\nng vom NB an MSB"\n[156] Use-\nCases'

        actual = BedingungCell.beautify_bedingungen(bedingung, line_breaks)

        assert actual == ('[155] Wenn im Rahmen des Use-Cases "Messlokationsänderung vom NB an MSB"\n[156] Use- Cases')
