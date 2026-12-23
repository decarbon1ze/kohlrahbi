import json
from pathlib import Path

import docx
import pytest
from efoli import EdifactFormat

from kohlrahbi.ahbtable.ahbcondtions import AhbConditions, parse_conditions_from_string


class TestAhbConditions:
    def test_dump_as_json(self, tmp_path: Path) -> None:
        test_condition_dict = AhbConditions(
            conditions_dict={
                EdifactFormat.PARTIN: {
                    "2": "Condition2",
                    "3": "Condition3",
                },
                EdifactFormat.COMDIS: {
                    "12": "Condition12",
                    "13": "Condition13",
                },
            }
        )
        expected_condition_dict = {
            "PARTIN": [
                {"condition_key": "2", "condition_text": "Condition2", "edifact_format": "PARTIN"},
                {"condition_key": "3", "condition_text": "Condition3", "edifact_format": "PARTIN"},
            ],
            "COMDIS": [
                {"condition_key": "12", "condition_text": "Condition12", "edifact_format": "COMDIS"},
                {"condition_key": "13", "condition_text": "Condition13", "edifact_format": "COMDIS"},
            ],
        }

        actual_output_dir = tmp_path / Path("actual-output/temp")

        test_condition_dict.dump_as_json(actual_output_dir)

        for edifact_format in ["PARTIN", "COMDIS"]:
            assert Path(actual_output_dir / edifact_format / "conditions.json").exists()
            with open(actual_output_dir / edifact_format / "conditions.json", encoding="utf-8") as file:
                actual_package_dict = json.load(file)
                assert actual_package_dict == expected_condition_dict[edifact_format]

    @pytest.mark.parametrize(
        "dict1, dict2, expected",
        [
            pytest.param(
                {"UTILMD": {"1": "Condition1"}},
                {"COMDIS": {"2": "Condition2"}},
                {"UTILMD": {"1": "Condition1"}, "COMDIS": {"2": "Condition2"}},
                id="two different formats",
            ),
            pytest.param(
                {"UTILMD": {"1": "Condition1"}},
                {"UTILMD": {"1": "longer Condition1"}},
                {"UTILMD": {"1": "longer Condition1"}},
                id="same but longer condition",
            ),
            pytest.param(
                {"UTILMD": {"1": "Condition1"}},
                {},
                {"UTILMD": {"1": "Condition1"}},
                id="one empty",
            ),
        ],
    )
    def test_include_condition_dict(self, dict1, dict2, expected) -> None:  # type: ignore[no-untyped-def]
        test_condition_dict = AhbConditions(conditions_dict=dict1)
        test_condition_dict.include_condition_dict(dict2)
        assert test_condition_dict.conditions_dict == expected

    @pytest.mark.parametrize(
        "conditions_text, expected",
        [
            pytest.param(
                "[8] Wenn für Datenclearing erforderlich\n"
                "[199] Wenn in der SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+E02 (SLP/SEP) vorhanden\n"
                "[2006] Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei der"
                " die Bedingung [199] an der"
                " Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID im nachfolgenden SEQ DE1050 anzugeben",
                {
                    "8": "Wenn für Datenclearing erforderlich",
                    "199": "Wenn in der SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+E02 (SLP/SEP) vorhanden",
                    "2006": "Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei"
                    " der die Bedingung [199] an"
                    " der Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID im"
                    " nachfolgenden SEQ DE1050 anzugeben",
                },
                id="a text mentions another condition after the word 'Bedingung' (UTILMD 55126)",
            ),
            pytest.param(
                "[266] Wenn im SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+Z36 (TEP m. Referenzmessung) vorhanden\n"
                "[479] Wenn SG4 STS+7++xxx+ZW3 (Transaktionsgrundergänzung Erzeugende Marktlokation) vorhanden\n"
                "[2010] Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei der"
                " die Bedingungen [266] ∧ [479]"
                " an der Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID im"
                " nachfolgenden SEQ DE1050 anzugeben",
                {
                    "266": "Wenn im SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+Z36 (TEP m. Referenzmessung) vorhanden",
                    "479": "Wenn SG4 STS+7++xxx+ZW3 (Transaktionsgrundergänzung Erzeugende Marktlokation) vorhanden",
                    "2010": "Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei"
                    " der die Bedingungen [266] ∧"
                    " [479] an der Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID"
                    " im nachfolgenden SEQ DE1050"
                    " anzugeben",
                },
                id="a text mentions an expression of conditions (UTILMD 55628)",
            ),
            pytest.param(
                "[5] Wenn SG4 vorhanden\n[7] Nur wenn ([5] ∨ [6]) ∧ [3] erfüllt ist\n[9] Wenn SG5 vorhanden",
                {"5": "Wenn SG4 vorhanden", "7": "Nur wenn ([5] ∨ [6]) ∧ [3] erfüllt ist", "9": "Wenn SG5 vorhanden"},
                id="a text mentions an expression with parentheses",
            ),
            pytest.param(
                "[3] Wenn SG4 vorhanden\n[4] Nur wenn die Bedingung [7] erfüllt ist\n[7] Wenn SG5 vorhanden",
                {"3": "Wenn SG4 vorhanden", "4": "Nur wenn die Bedingung [7] erfüllt ist", "7": "Wenn SG5 vorhanden"},
                id="a text mentions a condition with a higher number",
            ),
            pytest.param(
                "[127] wenn ein Korrekturgrund anzugeben ist [152] Wenn BGM+7"
                " (Prozessdatenbericht) vorhanden. [559] Hinweis:"
                " Ein Korrekturgrund ist anzugeben, wenn:\n1. ein vorläufiger Wert ersetzt wird",
                {
                    "127": "wenn ein Korrekturgrund anzugeben ist",
                    "152": "Wenn BGM+7 (Prozessdatenbericht) vorhanden.",
                    "559": "Hinweis: Ein Korrekturgrund ist anzugeben, wenn: 1. ein vorläufiger Wert ersetzt wird",
                },
                id="several definitions share one line (MSCONS)",
            ),
            pytest.param(
                "[84] IMD++Z14+Z07 vorhanden\n\n[76] Wenn in derselben SG29 ein Messprodukt vorhanden ist\n\n"
                "[79] Wenn eine andere SG29 vorhanden ist\n",
                {
                    "84": "IMD++Z14+Z07 vorhanden",
                    "76": "Wenn in derselben SG29 ein Messprodukt vorhanden ist",
                    "79": "Wenn eine andere SG29 vorhanden ist",
                },
                id="the definitions of a package are not in ascending order (ORDERS)",
            ),
        ],
    )
    def test_parse_conditions_from_string(self, conditions_text: str, expected: dict[str, str]) -> None:
        actual = parse_conditions_from_string(conditions_text, EdifactFormat.UTILMD, {EdifactFormat.UTILMD: {}})
        assert actual == {EdifactFormat.UTILMD: expected}

    @pytest.mark.parametrize(
        "conditions_list, expected",
        [
            pytest.param(
                [
                    "[479] Wenn SG4 STS+7++xxx+ZW3 (Transaktionsgrundergänzung Erzeugende Marktlokation) vorhanden\n"
                    "[480] Wenn SG4 STS+7++xxx+ZW4 (Transaktionsgrundergänzung Verbrauchende Marktlokation) vorhanden",
                    "[266] Wenn im SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+Z36 (TEP m. Referenzmessung) vorhanden\n"
                    "[479] Wenn SG4 STS+7++xxx+ZW3 (Transaktionsgrundergänzung Erzeugende Marktlokation) vorhanden\n"
                    "[2010] Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei"
                    " der die Bedingungen [266] ∧"
                    " [479] an der Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID"
                    " im nachfolgenden SEQ DE1050"
                    " anzugeben",
                ],
                {
                    "266": "Wenn im SG8 SEQ+Z01 das SG10 CCI+++ZA6 CAV+Z36 (TEP m. Referenzmessung) vorhanden",
                    "479": "Wenn SG4 STS+7++xxx+ZW3 (Transaktionsgrundergänzung Erzeugende Marktlokation) vorhanden",
                    "480": "Wenn SG4 STS+7++xxx+ZW4 (Transaktionsgrundergänzung Verbrauchende Marktlokation) vorhanden",
                    "2010": "Segmentgruppe ist genau einmal für jede SG8 SEQ+Z01 anzugeben, bei"
                    " der die Bedingungen [266] ∧"
                    " [479] an der Segmentgruppe erfüllt ist. Dabei ist die selbe Zeitraum-ID"
                    " im nachfolgenden SEQ DE1050"
                    " anzugeben",
                },
                id="a longer mention in another cell does not replace the text of a condition (UTILMD [479])",
            ),
            pytest.param(
                ["[516] Hinweis: Es gilt\n[517] Hinweis: Wenn in dieser", "SG5 in AJT DE4465 ein Code\nverwendet wird"],
                {"516": "Hinweis: Es gilt", "517": "Hinweis: Wenn in dieser SG5 in AJT DE4465 ein Code verwendet wird"},
                id="a text continues in the next table row (REMADV)",
            ),
            pytest.param(
                [
                    "[146] Wenn im DE3155 in\ndemselben COM der Code EM",
                    "vorhanden ist\n[147] Wenn im DE3155 in\ndemselben COM der Code TE vorhanden ist",
                    "[2] Wenn SG2 vorhanden",
                ],
                {
                    "146": "Wenn im DE3155 in demselben COM der Code EM vorhanden ist",
                    "147": "Wenn im DE3155 in demselben COM der Code TE vorhanden ist",
                    "2": "Wenn SG2 vorhanden",
                },
                id="the next table row ends a text and opens further definitions (IFTSTA)",
            ),
            pytest.param(
                [
                    "[2066] Diese SG28 ist so oft zu wiederholen, wie zu den unterschiedlichen Messprodukt-",
                    "Position-Codes",
                ],
                {
                    "2066": "Diese SG28 ist so oft zu wiederholen, wie zu den unterschiedlichen"
                    " Messprodukt-Position-Codes"
                },
                id="a hyphenated word continues in the next table row (REQOTE)",
            ),
            pytest.param(
                [
                    "[266] Wenn CAV+Z36 vorhanden\n[2018] Segmentgruppe ist genau einmal anzugeben, bei der die",
                    "Bedingungen [266] an der Segmentgruppe erfüllt ist\n[2061] Segmentgruppe"
                    " ist genau einmal anzugeben",
                ],
                {
                    "266": "Wenn CAV+Z36 vorhanden",
                    "2018": "Segmentgruppe ist genau einmal anzugeben, bei der die Bedingungen"
                    " [266] an der Segmentgruppe"
                    " erfüllt ist",
                    "2061": "Segmentgruppe ist genau einmal anzugeben",
                },
                id="a mention stands in the continuation of a text",
            ),
        ],
    )
    def test_collect_conditions(self, conditions_list: list[str], expected: dict[str, str]) -> None:
        actual = AhbConditions.collect_conditions(conditions_list=conditions_list, edifact_format=EdifactFormat.UTILMD)
        assert actual == {EdifactFormat.UTILMD: expected}

    @pytest.mark.parametrize(
        "first_cell_of_header_row",
        [
            pytest.param("EDIFACT Struktur", id="plain header"),
            pytest.param("\tEDIFACT Struktur", id="header with a leading tab (UTILMD AHB Strom 1.2a)"),
        ],
    )
    def test_from_docx_table_skips_header_rows(self, first_cell_of_header_row: str) -> None:
        """The last cell of a header row holds the Prüfidentifikatoren, not conditions."""
        table = docx.Document().add_table(rows=4, cols=3)
        rows_of_first_and_last_cell = [
            ("SG4 IDE", "[5] Wenn SG4\nSTS+E01 vorhanden\n[6] Innerhalb eines SG4 IDE müssen alle DE1131 der SG4"),
            (
                first_cell_of_header_row,
                "Beschreibung\tAnfrage an MSB\nKommunikation von\tLF an MSB\nPrüfidentifikator\t55162",
            ),
            ("SG4 STS", "STS+E01 den identischen Wert enthalten"),
            ("SG5 LOC", "[7] Wenn SG5 LOC+Z17 vorhanden"),
        ]
        for row, (first_cell, last_cell) in zip(table.rows, rows_of_first_and_last_cell, strict=True):
            row.cells[0].text = first_cell
            row.cells[-1].text = last_cell

        actual = AhbConditions.from_docx_table([table], EdifactFormat.UTILMD)

        assert actual.conditions_dict == {
            EdifactFormat.UTILMD: {
                "5": "Wenn SG4 STS+E01 vorhanden",
                "6": "Innerhalb eines SG4 IDE müssen alle DE1131 der SG4 STS+E01 den identischen Wert enthalten",
                "7": "Wenn SG5 LOC+Z17 vorhanden",
            }
        }
