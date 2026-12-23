import json
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from efoli import EdifactFormat
from typer.testing import CliRunner

from kohlrahbi import ahb, app, read_functions
from kohlrahbi.ahbtable.ahbcondtions import AhbConditions
from kohlrahbi.ahbtable.ahbpackagetable import AhbPackageTable
from kohlrahbi.linebreaks import (
    NAMES,
    ROW_BREAK,
    SECTION_NAMES,
    DecisionsNotUpToDateError,
    LineBreak,
    LineBreakDecisions,
    LineBreakResolver,
    LineBreaksOfFormat,
    decisions_file_of,
    decisions_state_of,
    load_decisions,
    load_decisions_of_other_versions,
    require_up_to_date_decisions,
    sha256_of,
)
from kohlrahbi.linebreaks.deciders import PydanticAiDecider
from kohlrahbi.linebreaks.proposal import propose_decisions
from unittests import path_to_test_edi_energy_mirror_repo

RAW_TEXT = 'Wenn im Rahmen des Use-\nCases\n"Messlokationsänderu\nng vom NB an MSB"'


def decisions_with(joins: list[LineBreak] | None = None, spaces: list[LineBreak] | None = None) -> LineBreakDecisions:
    decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
    for line_break in joins or []:
        decisions.decide("IFTSTA", "155", line_break, "join")
    for line_break in spaces or []:
        decisions.decide("IFTSTA", "155", line_break, "space")
    return decisions


class FakeDecider:
    """Answers with the letters that a test gives it, one answer per request."""

    def __init__(self, answers: list[list[str | None]]) -> None:
        self.answers = answers
        self.requests: list[list[str]] = []

    def decide(self, marked_texts: list[str]) -> list[str | None]:
        self.requests.append(marked_texts)
        return self.answers[len(self.requests) - 1]


class TestLineBreakResolver:
    @pytest.mark.parametrize(
        "raw_text, expected",
        [
            pytest.param("Wenn SG4\nSTS+E01  vorhanden", "Wenn SG4 STS+E01 vorhanden", id="line break"),
            pytest.param(
                f"Hinweis: Wenn in dieser{ROW_BREAK}SG5 ein Code",
                "Hinweis: Wenn in dieser SG5 ein Code",
                id="row break",
            ),
            pytest.param(
                f"wie zu den Messprodukt-{ROW_BREAK}Position-Codes",
                "wie zu den Messprodukt-Position-Codes",
                id="row break after a hyphen",
            ),
            pytest.param("im Rahmen des Use-\nCases", "im Rahmen des Use- Cases", id="line break after a hyphen"),
        ],
    )
    def test_default_of_an_undecided_line_break(self, raw_text: str, expected: str) -> None:
        assert LineBreakResolver().to_running_text("IFTSTA", "155", raw_text) == expected

    def test_decisions_are_applied(self) -> None:
        decisions = decisions_with(
            joins=[LineBreak("Use-", "Cases", False), LineBreak('"Messlokationsänderu', "ng", False)],
            spaces=[LineBreak("Cases", '"Messlokationsänderu', False)],
        )
        line_breaks = LineBreakResolver(decisions)

        actual = line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)

        assert actual == 'Wenn im Rahmen des Use-Cases "Messlokationsänderung vom NB an MSB"'
        assert not line_breaks.undecided

    def test_decisions_that_differ_from_the_default_are_counted(self) -> None:
        decisions = decisions_with(
            joins=[LineBreak("Use-", "Cases", False), LineBreak("Messprodukt-", "Position-Codes", True)],
            spaces=[LineBreak("Cases", "der", False), LineBreak("Artikel-", "ID", True)],
        )
        line_breaks = LineBreakResolver(decisions)
        raw_text = f"Use-\nCases\nder Messprodukt-{ROW_BREAK}Position-Codes und Artikel-{ROW_BREAK}ID"

        for _ in range(2):  # the same line break counts once
            assert line_breaks.to_running_text("IFTSTA", "155", raw_text) == (
                "Use-Cases der Messprodukt-Position-Codes und Artikel- ID"
            )

        assert line_breaks.count_differing_from_default() == 2  # the join of Use-⏎Cases, the space of Artikel-⏎ID

    def test_decisions_hold_for_their_condition_only(self) -> None:
        line_breaks = LineBreakResolver(decisions_with(joins=[LineBreak("Use-", "Cases", False)]))
        assert line_breaks.to_running_text("IFTSTA", "537", "alle Use-\nCases") == "alle Use- Cases"
        assert line_breaks.to_running_text("INVOIC", "155", "alle Use-\nCases") == "alle Use- Cases"

    def test_undecided_line_breaks_are_collected_and_marked(self) -> None:
        line_breaks = LineBreakResolver(decisions_with(joins=[LineBreak("Use-", "Cases", False)]))

        line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)

        assert line_breaks.undecided == {("IFTSTA", "155"): {RAW_TEXT: None}}
        assert line_breaks.count_undecided() == 2
        marked_text, undecided = line_breaks.mark_undecided("IFTSTA", "155", RAW_TEXT)
        assert marked_text == 'Wenn im Rahmen des Use-Cases⟦1⟧"Messlokationsänderu⟦2⟧ng vom NB an MSB"'
        assert [line_break.name for line_break in undecided] == [
            'Cases⏎"Messlokationsänderu',
            '"Messlokationsänderu⏎ng',
        ]

    def test_collect_conditions_applies_decisions_at_a_row_break(self) -> None:
        decisions = LineBreakDecisions(document="AHB_INVOIC_1.0a.docx", sha256="abc")
        decisions.decide("INVOIC", "493", LineBreak("(Nachrichtenempfäng", "er)", True), "join")
        cells = ["[493] Wenn MP-ID in NAD+MR\n(Nachrichtenempfäng", "er) aus Sparte Gas"]

        actual = AhbConditions.collect_conditions(cells, EdifactFormat.INVOIC, LineBreakResolver(decisions))

        assert actual == {EdifactFormat.INVOIC: {"493": "Wenn MP-ID in NAD+MR (Nachrichtenempfänger) aus Sparte Gas"}}

    def test_package_table_applies_decisions_and_collects_undecided_line_breaks(self) -> None:
        decisions = LineBreakDecisions(document="AHB_UTILMD_S2.1.docx", sha256="abc")
        decisions.decide("UTILMDS", "432", LineBreak("PIA+5+", "9991000000078:Z11", False), "join")
        line_breaks = LineBreakResolver(decisions)
        conditions_of_package = (
            "[432] Wenn das PIA+5+\n9991000000078:Z11 vorhanden ist\n[435] Wenn eine andere\nSG8 vorhanden ist"
        )
        package_table = AhbPackageTable(table=pd.DataFrame({"Bedingungen": [conditions_of_package, ""]}))

        actual = package_table.provide_conditions(EdifactFormat.UTILMDS, line_breaks)

        assert actual == {
            EdifactFormat.UTILMDS: {
                "432": "Wenn das PIA+5+9991000000078:Z11 vorhanden ist",
                "435": "Wenn eine andere SG8 vorhanden ist",
            }
        }
        assert line_breaks.undecided == {("UTILMDS", "435"): {"Wenn eine andere\nSG8 vorhanden ist": None}}


class TestLineBreakDecisions:
    def test_a_new_decision_replaces_the_old_one(self) -> None:
        line_break = LineBreak("Use-", "Cases", False)
        decisions = decisions_with(spaces=[line_break])
        decisions.decide("IFTSTA", "155", line_break, "join")
        assert decisions.decision("IFTSTA", "155", line_break) == "join"
        assert decisions.count("join") == 1 and decisions.count("space") == 0

    def test_decisions_file_is_sorted_and_bound_to_the_document_version(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.docx"
        document_path.write_bytes(b"first version")
        decisions = load_decisions(document_path, tmp_path / "decisions")
        decisions.decide("IFTSTA", "960", LineBreak("Netzlokations-", "ID", False), "join")
        decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        decisions.decide("IFTSTA", "155", LineBreak("Cases", "der", False), "space")

        file_path = decisions.save(tmp_path / "decisions")

        assert file_path == decisions_file_of(document_path, tmp_path / "decisions")
        assert file_path.name == "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.json"
        assert json.loads(file_path.read_text(encoding="utf-8")) == {
            "document": document_path.name,
            "sha256": sha256_of(document_path),
            "conditions": {
                "IFTSTA": {
                    "155": {"join": ["Use-⏎Cases"], "space": ["Cases⏎der"]},
                    "960": {"join": ["Netzlokations-⏎ID"], "space": []},
                }
            },
        }
        assert load_decisions(document_path, tmp_path / "decisions") == decisions

    def test_decisions_of_another_document_version_are_not_used(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"first version")
        decisions = load_decisions(document_path, tmp_path)
        decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        decisions.save(tmp_path)

        document_path.write_bytes(b"second version")

        reloaded = load_decisions(document_path, tmp_path)
        assert reloaded.conditions == {}
        assert reloaded.sha256 == sha256_of(document_path)


class TestNames:
    """The line breaks in the names and the section names of an AHB table."""

    RAW_NAME = "Versionsnummer der\nzugrundeliegenden BDEW-\nNachrichtenbeschrei\nbung"

    @pytest.mark.parametrize(
        "raw_name, expected",
        [
            pytest.param("Nachrichten-\nReferenznummer", "Nachrichten- Referenznummer", id="line break"),
            pytest.param("Gültigkeit, Beginndatu\nm", "Gültigkeit, Beginndatu m", id="line break inside a word"),
            pytest.param("Ad- \n hoc-Steuerkanal", "Ad- hoc-Steuerkanal", id="spaces at the line break"),
        ],
    )
    def test_default_of_an_undecided_line_break(self, raw_name: str, expected: str) -> None:
        assert LineBreakResolver().to_running_text(NAMES, "", raw_name) == expected

    def test_decisions_for_names_hold_for_the_whole_document(self) -> None:
        decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
        decisions.decide(NAMES, "", LineBreak("BDEW-", "Nachrichtenbeschrei", False), "join")
        decisions.decide(NAMES, "", LineBreak("Nachrichtenbeschrei", "bung", False), "join")
        decisions.decide(NAMES, "", LineBreak("der", "zugrundeliegenden", False), "space")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")

        for _ in range(2):  # the name stands in many tables of the document
            assert line_breaks.name_to_running_text(self.RAW_NAME) == (
                "Versionsnummer der zugrundeliegenden BDEW-Nachrichtenbeschreibung"
            )

        assert not line_breaks.line_breaks.undecided
        assert line_breaks.line_breaks.count_differing_from_default("names") == 2
        assert line_breaks.line_breaks.count_differing_from_default("conditions") == 0

    def test_names_section_names_and_conditions_have_their_own_decisions(self) -> None:
        decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
        decisions.decide(NAMES, "", LineBreak("Nachrichten-", "Referenznummer", False), "join")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")
        raw_text = "Nachrichten-\nReferenznummer"

        assert line_breaks.name_to_running_text(raw_text) == "Nachrichten-Referenznummer"
        assert line_breaks.section_name_to_running_text(raw_text) == "Nachrichten- Referenznummer"
        assert line_breaks.to_running_text("155", raw_text) == "Nachrichten- Referenznummer"
        assert line_breaks.line_breaks.undecided == {
            (SECTION_NAMES, ""): {raw_text: None},
            ("IFTSTA", "155"): {raw_text: None},
        }
        assert line_breaks.line_breaks.count_undecided("section_names") == 1
        assert line_breaks.line_breaks.count_undecided("names") == 0
        assert line_breaks.line_breaks.count_undecided() == 2

    def test_a_name_that_continues_in_the_next_row_keeps_its_line_breaks(self) -> None:
        decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
        decisions.decide(NAMES, "", LineBreak("Dokumenten-/", "Nachrichtenausstell", False), "join")
        decisions.decide(NAMES, "", LineBreak("Nachrichtenausstell", "er", False), "join")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")
        name = line_breaks.name_to_running_text("Dokumenten-/\nNachrichtenausstell")
        assert name == "Dokumenten-/Nachrichtenausstell"

        # the name of the line break is Nachrichtenausstell⏎er, also after the join in front of it
        name = line_breaks.continue_name(name, "er bzw.")
        assert name == "Dokumenten-/Nachrichtenaussteller bzw."
        assert line_breaks.continue_name(name, "-absender") == "Dokumenten-/Nachrichtenaussteller bzw. -absender"
        assert line_breaks.line_breaks.undecided == {
            (NAMES, ""): {"Dokumenten-/\nNachrichtenausstell\ner bzw.\n-absender": None}
        }
        assert line_breaks.line_breaks.count_undecided("names") == 1  # bzw.⏎-absender

    def test_a_section_name_that_continues_in_the_next_row_keeps_its_line_breaks(self) -> None:
        decisions = LineBreakDecisions(document="AHB_IFTSTA_2.0h.docx", sha256="abc")
        decisions.decide(SECTION_NAMES, "", LineBreak("Ad-", "hoc-", False), "join")
        decisions.decide(SECTION_NAMES, "", LineBreak("hoc-", "Steuerkanal", False), "join")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "IFTSTA")
        section_name = line_breaks.section_name_to_running_text("Erforderliches Produkt Ad-\nhoc-")

        assert line_breaks.continue_section_name(section_name, "Steuerkanal") == (
            "Erforderliches Produkt Ad-hoc-Steuerkanal"
        )
        assert line_breaks.continue_section_name("Nachrichten-", "Endesegment") == "Nachrichten- Endesegment"
        assert LineBreaksOfFormat.without_decisions().continue_name("Messlokationsänderun", "g vom NB") == (
            "Messlokationsänderun g vom NB"
        )

    def test_the_name_of_a_line_break_does_not_depend_on_the_decisions_in_the_next_row(self) -> None:
        """The first run of ``decide`` sees both line breaks, so its decisions leave none undecided."""
        decisions = LineBreakDecisions(document="AHB_QUOTES_1.1.docx", sha256="abc")
        decisions.decide(SECTION_NAMES, "", LineBreak("Leistungskurvendefinitione", "n", False), "join")
        decisions.decide(SECTION_NAMES, "", LineBreak("Produkt", "Leistungskurvendefinitione", False), "space")
        decisions.decide(NAMES, "", LineBreak("Messlokationsänderu", "ng", False), "join")
        decisions.decide(NAMES, "", LineBreak("der", "Messlokationsänderu", False), "space")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(decisions), "QUOTES")
        next_row_of_section_name = line_breaks.section_name_to_running_text("Leistungskurvendefinitione\nn")
        next_row_of_name = line_breaks.name_to_running_text("Messlokationsänderu\nng")
        assert next_row_of_section_name == "Leistungskurvendefinitionen"
        assert next_row_of_name == "Messlokationsänderung"

        # the names of the line breaks are Produkt⏎Leistungskurvendefinitione and der⏎Messlokationsänderu,
        # also after the joins behind them
        assert line_breaks.continue_section_name("Produkt", next_row_of_section_name) == (
            "Produkt Leistungskurvendefinitionen"
        )
        assert line_breaks.continue_name("Grund der", next_row_of_name) == "Grund der Messlokationsänderung"
        assert line_breaks.line_breaks.count_undecided() == 0

    def test_decisions_file_states_names_and_section_names(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.docx"
        document_path.write_bytes(b"content")
        decisions = load_decisions(document_path, tmp_path)
        decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        decisions.decide(NAMES, "", LineBreak("Nachrichten-", "Referenznummer", False), "join")
        decisions.decide(NAMES, "", LineBreak("Multimodaler", "Statusbericht", False), "space")
        decisions.decide(NAMES, "", LineBreak("BDEW-", "Nachrichtenbeschreibung", False), "join")

        content = json.loads(decisions.save(tmp_path).read_text(encoding="utf-8"))

        assert content["names"] == {
            "join": ["BDEW-⏎Nachrichtenbeschreibung", "Nachrichten-⏎Referenznummer"],
            "space": ["Multimodaler⏎Statusbericht"],
        }
        assert "section_names" not in content  # the file has no decision for a section name
        reloaded = load_decisions(document_path, tmp_path)
        assert reloaded.decision(NAMES, "", LineBreak("Multimodaler", "Statusbericht", False)) == "space"
        assert (reloaded.count("join"), reloaded.count("join", "names"), reloaded.count("join", "conditions")) == (
            3,
            2,
            1,
        )
        assert (reloaded.count("space", "names"), reloaded.count("space", "section_names")) == (1, 0)

    def test_a_decisions_file_without_names_is_valid(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        content = {"document": document_path.name, "sha256": sha256_of(document_path), "conditions": {}}
        decisions_file_of(document_path, tmp_path).write_text(json.dumps(content), encoding="utf-8")

        decisions = load_decisions(document_path, tmp_path)

        assert decisions.decision(NAMES, "", LineBreak("Nachrichten-", "Referenznummer", False)) is None
        assert decisions.count("join") == 0

    def test_answers_become_decisions(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(load_decisions(document_path, tmp_path)), "IFTSTA")
        line_breaks.name_to_running_text(self.RAW_NAME)
        line_breaks.name_to_running_text("Nachrichten-\nReferenznummer")
        line_breaks.name_to_running_text("Nachrichten-\nReferenznummer")  # the same name of another table
        line_breaks.section_name_to_running_text("Sendungspositionseinzelhei\nten")
        decider = FakeDecider([["SJJ", "J", "J"]])

        proposal = propose_decisions({document_path: line_breaks.line_breaks}, decider, tmp_path)

        assert decider.requests == [
            [
                "Versionsnummer der⟦1⟧zugrundeliegenden BDEW-⟦2⟧Nachrichtenbeschrei⟦3⟧bung",
                "Nachrichten-⟦1⟧Referenznummer",
                "Sendungspositionseinzelhei⟦1⟧ten",
            ]
        ]
        assert (proposal.joins, proposal.spaces, proposal.conflicts) == (4, 1, 0)
        reloaded = LineBreaksOfFormat(LineBreakResolver(load_decisions(document_path, tmp_path)), "IFTSTA")
        assert reloaded.name_to_running_text(self.RAW_NAME) == (
            "Versionsnummer der zugrundeliegenden BDEW-Nachrichtenbeschreibung"
        )
        assert (
            reloaded.section_name_to_running_text("Sendungspositionseinzelhei\nten") == "Sendungspositionseinzelheiten"
        )
        assert not reloaded.line_breaks.undecided

    def test_two_different_answers_for_one_line_break_leave_it_undecided(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        line_breaks = LineBreaksOfFormat(LineBreakResolver(load_decisions(document_path, tmp_path)), "IFTSTA")
        line_breaks.name_to_running_text("Status-\nmeldung an\nden NB")
        line_breaks.name_to_running_text("Status-\nmeldung an den\nLF")  # the same line break in another name

        proposal = propose_decisions({document_path: line_breaks.line_breaks}, FakeDecider([["JS", "SS"]]), tmp_path)

        assert (proposal.joins, proposal.spaces, proposal.conflicts) == (0, 2, 1)
        assert line_breaks.line_breaks.decisions is not None
        assert "Status-⏎meldung" not in line_breaks.line_breaks.decisions.names.space

    def test_decisions_of_another_version_are_carried_over(self, tmp_path: Path) -> None:
        old_document = tmp_path / "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.docx"
        new_document = tmp_path / "AHB_IFTSTA_2.1_20261001_99991231_20261001_ooox_12162.docx"
        old_document.write_bytes(b"old")
        new_document.write_bytes(b"new")
        old_decisions = load_decisions(old_document, tmp_path)
        old_decisions.decide(NAMES, "", LineBreak("Nachrichten-", "Referenznummer", False), "join")
        old_decisions.save(tmp_path)
        line_breaks = LineBreaksOfFormat(LineBreakResolver(load_decisions(new_document, tmp_path)), "IFTSTA")
        line_breaks.name_to_running_text("Nachrichten-\nReferenznummer")
        line_breaks.section_name_to_running_text("Nachrichten-\nReferenznummer")  # no name: it is asked
        decider = FakeDecider([["S"]])

        proposal = propose_decisions({new_document: line_breaks.line_breaks}, decider, tmp_path)

        assert (proposal.carried_over, proposal.joins, proposal.spaces) == (1, 0, 1)
        assert decider.requests == [["Nachrichten-⟦1⟧Referenznummer"]]
        new_decisions = load_decisions(new_document, tmp_path)
        assert new_decisions.names.join == ["Nachrichten-⏎Referenznummer"]
        assert new_decisions.section_names.space == ["Nachrichten-⏎Referenznummer"]


class TestLineBreaksOfAhbTables:
    DOCUMENT = path_to_test_edi_energy_mirror_repo / "docx_files" / "UTILMD-11042-test.docx"

    def test_line_breaks_of_names_and_section_names_are_collected(self) -> None:
        line_breaks = LineBreakResolver()

        ahb.read_line_breaks_of_ahb_tables(self.DOCUMENT, ["11042"], line_breaks)

        names = line_breaks.undecided[(NAMES, "")]
        assert "Netzanschluss-\nStammdaten" in names
        assert "Versionsnummer der\nzugrundeliegenden\nBDEW-\nNachrichtenbeschreibun\ng" in names
        assert "Datum zum geplanten\nLeistungsbeginn" in line_breaks.undecided[(SECTION_NAMES, "")]
        assert line_breaks.count_undecided("names") > 0 and line_breaks.count_undecided("section_names") > 0

    def test_a_table_is_read_once_for_all_its_pruefidentifikatoren(self, monkeypatch: pytest.MonkeyPatch) -> None:
        read_pruefis: list[str] = []

        def get_ahb_table_and_remember(**arguments: Any) -> Any:
            read_pruefis.append(arguments["pruefi"])
            return read_functions.get_ahb_table(**arguments)

        monkeypatch.setattr(ahb, "get_ahb_table", get_ahb_table_and_remember)

        ahb.read_line_breaks_of_ahb_tables(self.DOCUMENT, ["11042", "11043", "11044"], LineBreakResolver())

        assert read_pruefis == ["11042"]  # the three Prüfidentifikatoren share one table


class TestProposeDecisions:
    def line_breaks_of_document(self, tmp_path: Path) -> dict[Path, LineBreakResolver]:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        line_breaks = LineBreakResolver(load_decisions(document_path, tmp_path))
        line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)
        line_breaks.to_running_text("IFTSTA", "144", "Wenn RFF+Z45 in\ndieser SG15")
        return {document_path: line_breaks}

    def test_answers_become_decisions(self, tmp_path: Path) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)
        decider = FakeDecider([["JSJ", "s"]])

        proposal = propose_decisions(line_breaks_of_document, decider, tmp_path)

        assert (proposal.joins, proposal.spaces, proposal.rejected_texts, proposal.conflicts) == (2, 2, 0, 0)
        assert decider.requests == [
            [
                'Wenn im Rahmen des Use-⟦1⟧Cases⟦2⟧"Messlokationsänderu⟦3⟧ng vom NB an MSB"',
                "Wenn RFF+Z45 in⟦1⟧dieser SG15",
            ]
        ]
        (document_path,) = line_breaks_of_document
        reloaded = LineBreakResolver(load_decisions(document_path, tmp_path))
        assert reloaded.to_running_text("IFTSTA", "155", RAW_TEXT) == (
            'Wenn im Rahmen des Use-Cases "Messlokationsänderung vom NB an MSB"'
        )
        assert not reloaded.undecided

    @pytest.mark.parametrize(
        "answer",
        [
            pytest.param("JS", id="too few letters"),
            pytest.param("JSJJ", id="too many letters"),
            pytest.param("JXJ", id="unknown letter"),
            pytest.param('Use-Cases "Messlokationsänderung', id="a text instead of letters"),
            pytest.param(None, id="no answer"),
        ],
    )
    def test_an_answer_that_does_not_fit_its_text_is_rejected(self, tmp_path: Path, answer: str | None) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)
        decider = FakeDecider([[answer, "S"], [answer]])  # the same answer when the text is asked again

        proposal = propose_decisions(line_breaks_of_document, decider, tmp_path)

        assert (proposal.joins, proposal.spaces, proposal.rejected_texts) == (0, 1, 1)
        assert len(decider.requests) == 2
        (line_breaks,) = line_breaks_of_document.values()
        assert line_breaks.decisions is not None and "155" not in line_breaks.decisions.conditions["IFTSTA"]

    def test_a_rejected_text_is_asked_again_in_a_request_of_its_own(self, tmp_path: Path) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)
        decider = FakeDecider([["JS", "S"], ["JSJ"]])

        proposal = propose_decisions(line_breaks_of_document, decider, tmp_path)

        assert (proposal.joins, proposal.spaces, proposal.rejected_texts) == (2, 2, 0)
        assert decider.requests[1] == ['Wenn im Rahmen des Use-⟦1⟧Cases⟦2⟧"Messlokationsänderu⟦3⟧ng vom NB an MSB"']

    @pytest.mark.parametrize(
        "retry_rounds, expected_requests",
        [
            pytest.param(0, 1, id="no retry"),
            pytest.param(1, 3, id="the cap of the rounds"),
            pytest.param(3, 4, id="a round in which no answer fit"),
        ],
    )
    def test_the_retry_stops(self, tmp_path: Path, retry_rounds: int, expected_requests: int) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)
        # round 1 decides the second text, round 2 decides nothing
        decider = FakeDecider([["JS", "X"], ["JS"], ["S"], ["JS"]])

        proposal = propose_decisions(line_breaks_of_document, decider, tmp_path, retry_rounds=retry_rounds)

        assert len(decider.requests) == expected_requests
        assert proposal.rejected_texts == (2 if retry_rounds == 0 else 1)

    def test_the_retry_stops_at_a_request_without_an_answer(self, tmp_path: Path) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)
        decider = FakeDecider([[None, None], [None]])

        proposal = propose_decisions(line_breaks_of_document, decider, tmp_path)

        assert len(decider.requests) == 2  # the second text is not asked again
        assert (proposal.joins, proposal.spaces, proposal.rejected_texts) == (0, 0, 2)

    def test_two_different_answers_for_one_line_break_leave_it_undecided(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        line_breaks = LineBreakResolver(load_decisions(document_path, tmp_path))
        line_breaks.to_running_text("IFTSTA", "155", "des Use-\nCases\nder")
        line_breaks.to_running_text("IFTSTA", "155", "des Use-\nCases der Anwendungshilfe\ngilt")

        proposal = propose_decisions({document_path: line_breaks}, FakeDecider([["JS", "SS"]]), tmp_path)

        assert (proposal.joins, proposal.spaces, proposal.conflicts) == (0, 2, 1)

    def test_the_answers_so_far_are_saved_if_a_request_raises(self, tmp_path: Path) -> None:
        line_breaks_of_document = self.line_breaks_of_document(tmp_path)

        class StoppedDecider(FakeDecider):
            def decide(self, marked_texts: list[str]) -> list[str | None]:
                if self.requests:
                    raise KeyboardInterrupt
                return super().decide(marked_texts)

        with pytest.raises(KeyboardInterrupt):
            propose_decisions(line_breaks_of_document, StoppedDecider([["JSJ"]]), tmp_path, batch_size=1)

        (document_path,) = line_breaks_of_document
        saved = load_decisions(document_path, tmp_path)
        assert (saved.count("join"), saved.count("space")) == (2, 1)
        assert "144" not in saved.conditions["IFTSTA"]


class TestCarryOver:
    OLD_DOCUMENT = "AHB_IFTSTA_2.0h_20251001_20260930_20250623_xoxx_11744.docx"
    NEW_DOCUMENT = "AHB_IFTSTA_2.1_20261001_99991231_20261001_ooox_12162.docx"

    def decisions_of(self, tmp_path: Path, document: str, content: bytes = b"") -> LineBreakDecisions:
        """The decisions for a document in tmp_path; the content of the document defaults to its name."""
        document_path = tmp_path / document
        document_path.write_bytes(content or document.encode())
        return load_decisions(document_path, tmp_path)

    def test_decisions_of_another_version_are_carried_over(self, tmp_path: Path) -> None:
        old_decisions = self.decisions_of(tmp_path, self.OLD_DOCUMENT)
        old_decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        old_decisions.decide("IFTSTA", "155", LineBreak("Cases", '"Messlokationsänderu', False), "space")
        old_decisions.decide("IFTSTA", "999", LineBreak('"Messlokationsänderu', "ng", False), "join")
        old_decisions.save(tmp_path)
        line_breaks = LineBreakResolver(self.decisions_of(tmp_path, self.NEW_DOCUMENT))
        line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)
        decider = FakeDecider([["J"]])

        proposal = propose_decisions({tmp_path / self.NEW_DOCUMENT: line_breaks}, decider, tmp_path)

        assert (proposal.carried_over, proposal.joins, proposal.spaces) == (2, 1, 0)
        # the decision of condition 999 is for another condition: the model decides this line break of 155
        assert decider.requests == [['Wenn im Rahmen des Use-Cases "Messlokationsänderu⟦1⟧ng vom NB an MSB"']]
        assert proposal.files == [decisions_file_of(tmp_path / self.NEW_DOCUMENT, tmp_path)]
        reloaded = LineBreakResolver(load_decisions(tmp_path / self.NEW_DOCUMENT, tmp_path))
        assert reloaded.to_running_text("IFTSTA", "155", RAW_TEXT) == (
            'Wenn im Rahmen des Use-Cases "Messlokationsänderung vom NB an MSB"'
        )
        assert load_decisions(tmp_path / self.OLD_DOCUMENT, tmp_path) == old_decisions

    def test_the_model_is_not_asked_if_every_line_break_is_carried_over(self, tmp_path: Path) -> None:
        old_decisions = self.decisions_of(tmp_path, self.OLD_DOCUMENT)
        old_decisions.decide("IFTSTA", "144", LineBreak("in", "dieser", False), "space")
        old_decisions.save(tmp_path)
        line_breaks = LineBreakResolver(self.decisions_of(tmp_path, self.NEW_DOCUMENT))
        line_breaks.to_running_text("IFTSTA", "144", "Wenn RFF+Z45 in\ndieser SG15")
        decider = FakeDecider([])

        proposal = propose_decisions({tmp_path / self.NEW_DOCUMENT: line_breaks}, decider, tmp_path)

        assert (proposal.carried_over, proposal.joins, proposal.spaces) == (1, 0, 0)
        assert not decider.requests
        assert load_decisions(tmp_path / self.NEW_DOCUMENT, tmp_path).count("space") == 1

    def test_a_replaced_document_keeps_the_decisions_that_still_fit(self, tmp_path: Path) -> None:
        decisions = self.decisions_of(tmp_path, self.OLD_DOCUMENT, b"first content")
        decisions.decide("IFTSTA", "155", LineBreak("Use-", "Cases", False), "join")
        decisions.save(tmp_path)
        line_breaks = LineBreakResolver(self.decisions_of(tmp_path, self.OLD_DOCUMENT, b"second content"))
        line_breaks.to_running_text("IFTSTA", "155", "alle Use-\nCases")

        proposal = propose_decisions({tmp_path / self.OLD_DOCUMENT: line_breaks}, FakeDecider([]), tmp_path)

        assert proposal.carried_over == 1
        reloaded = load_decisions(tmp_path / self.OLD_DOCUMENT, tmp_path)
        assert reloaded.sha256 == sha256_of(tmp_path / self.OLD_DOCUMENT) and reloaded.count("join") == 1

    def test_other_versions_are_of_the_same_ahb_and_the_newest_is_first(self, tmp_path: Path) -> None:
        documents = [
            "AHB_UTILMD_S2.1_20250606_20260930_20250606_ooox_11157.docx",
            "AHB_UTILMD_S2.1_20260629_20260930_20260629_xoxx_12271.docx",
            "AHB_UTILMD_S2.2_20261001_99991231_20260629_xoxx_12273.docx",
            "AHB_UTILMD_G1.2_20261001_99991231_20260806_xoxx_12303.docx",
            "AHB_IFTSTA_2.1_20261001_99991231_20261001_ooox_12162.docx",
        ]
        for document in documents:
            self.decisions_of(tmp_path, document).save(tmp_path)

        other_versions = load_decisions_of_other_versions(self.decisions_of(tmp_path, documents[2]), tmp_path)

        assert [decisions.document for decisions in other_versions] == [documents[1], documents[0]]

    def test_the_newest_other_version_with_a_decision_wins(self, tmp_path: Path) -> None:
        line_break = LineBreak("Use-", "Cases", False)
        oldest = self.decisions_of(tmp_path, "AHB_IFTSTA_2.0g_20250606_20250930_20250606_ooox_11108.docx")
        oldest.decide("IFTSTA", "155", line_break, "space")
        oldest.decide("IFTSTA", "155", LineBreak("Cases", "der", False), "space")
        older = self.decisions_of(tmp_path, self.OLD_DOCUMENT)
        older.decide("IFTSTA", "155", line_break, "join")
        line_breaks = LineBreakResolver(self.decisions_of(tmp_path, self.NEW_DOCUMENT))
        line_breaks.to_running_text("IFTSTA", "155", "des Use-\nCases\nder Anwendungshilfe")

        assert line_breaks.carry_over([older, oldest]) == 2

        assert line_breaks.to_running_text("IFTSTA", "155", "des Use-\nCases\nder Anwendungshilfe") == (
            "des Use-Cases der Anwendungshilfe"
        )
        assert line_breaks.count_undecided() == 0


DOCUMENT_IN_MIRROR = "AHB_UTILMD_S2.1_20261001_99991231_20261001_ooox_12345.docx"


@pytest.fixture
def mirror_path(tmp_path: Path) -> Path:
    """A mirror with one AHB document that stands in two format versions."""
    for format_version in ("FV2604", "FV2610"):
        directory = tmp_path / "mirror" / "edi_energy_de" / format_version
        directory.mkdir(parents=True)
        shutil.copy(TestLineBreaksOfAhbTables.DOCUMENT, directory / DOCUMENT_IN_MIRROR)
    return tmp_path / "mirror"


def invoke(command: str, mirror_path: Path, *arguments: str) -> Any:
    """Runs ``kohlrahbi linebreaks <command>`` on the mirror, with a decisions directory next to it."""
    decisions_path = mirror_path.parent / "decisions"
    return CliRunner().invoke(
        app, ["linebreaks", command, "-eemp", str(mirror_path), "--decisions-path", str(decisions_path), *arguments]
    )


def no_document_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(document_path: Path, _: LineBreakResolver) -> None:
        raise AssertionError(f"{document_path.name} is read")

    monkeypatch.setattr("kohlrahbi.conditions.read_line_breaks_of_document", read)


class TestDeciders:
    MODEL = ("--model", "claude-agent:claude-opus-5-5")

    def test_decide_stops_before_it_reads_a_document_if_pydantic_ai_is_missing(
        self, monkeypatch: pytest.MonkeyPatch, mirror_path: Path
    ) -> None:
        monkeypatch.setitem(sys.modules, "pydantic_ai", None)  # the import of pydantic_ai fails
        no_document_is_read(monkeypatch)

        result = invoke("decide", mirror_path, *self.MODEL)

        assert result.exit_code == 1
        assert "kohlrahbi[ai]" in result.output

    def test_decide_names_the_package_that_a_model_needs(
        self, monkeypatch: pytest.MonkeyPatch, mirror_path: Path
    ) -> None:
        def package_is_missing(_: str) -> None:
            raise ImportError(
                'Please install the `claude-agent-sdk` package: `pip install "pydantic-ai-slim[claude-agent]"`'
            )

        monkeypatch.setattr("kohlrahbi.linebreaks.deciders.PydanticAiDecider", package_is_missing)

        result = invoke("decide", mirror_path, *self.MODEL)

        assert result.exit_code == 1
        assert "pydantic-ai-slim[claude-agent]" in result.output

    def test_pydantic_ai_decider_returns_the_typed_answer(self) -> None:
        messages = pytest.importorskip("pydantic_ai.messages")
        function = pytest.importorskip("pydantic_ai.models.function")
        prompts: list[str] = []

        def answer(requests: Any, info: Any) -> Any:
            prompts.append(requests[-1].parts[-1].content)
            tool_call = messages.ToolCallPart(info.output_tools[0].name, {"decisions": ["SJ", "S"]})
            return messages.ModelResponse(parts=[tool_call])

        assert PydanticAiDecider(function.FunctionModel(answer)).decide(["a⟦1⟧b⟦2⟧c", "d⟦1⟧e"]) == ["SJ", "S"]
        assert prompts[0].endswith("t1 (2 markers): a⟦1⟧b⟦2⟧c\nt2 (1 marker): d⟦1⟧e")

    def test_pydantic_ai_decider_returns_no_answer_if_the_count_of_the_answers_is_wrong(self) -> None:
        messages = pytest.importorskip("pydantic_ai.messages")
        function = pytest.importorskip("pydantic_ai.models.function")

        def answer(_: object, info: Any) -> Any:
            tool_call = messages.ToolCallPart(info.output_tools[0].name, {"decisions": ["SJ"]})
            return messages.ModelResponse(parts=[tool_call])

        assert PydanticAiDecider(function.FunctionModel(answer)).decide(["a⟦1⟧b⟦2⟧c", "d⟦1⟧e"]) == [None, None]

    def test_pydantic_ai_decider_returns_no_answer_if_the_request_fails(self) -> None:
        function = pytest.importorskip("pydantic_ai.models.function")

        def failing_request(_: object, __: Any) -> Any:
            raise ConnectionError("no route to the provider")

        assert PydanticAiDecider(function.FunctionModel(failing_request)).decide(["a⟦1⟧b", "d⟦1⟧e"]) == [None, None]


class AlwaysSpaceDecider:
    """Decides every line break as a space."""

    def __init__(self) -> None:
        self.requests = 0

    def decide(self, marked_texts: list[str]) -> list[str | None]:
        self.requests += 1
        return ["S" * marked_text.count("⟦") for marked_text in marked_texts]


class TestDecisionsState:
    def test_state_of_the_decisions_file_of_a_document(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"first version")
        assert decisions_state_of(document_path, tmp_path) == "missing"

        line_breaks = LineBreakResolver(load_decisions(document_path, tmp_path))
        line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)
        line_breaks.save_decisions(tmp_path)
        assert decisions_state_of(document_path, tmp_path) == "incomplete"
        assert json.loads(decisions_file_of(document_path, tmp_path).read_text(encoding="utf-8"))["undecided"] == 3

        propose_decisions({document_path: line_breaks}, FakeDecider([["JSJ"]]), tmp_path)
        assert decisions_state_of(document_path, tmp_path) == "up to date"
        assert "undecided" not in json.loads(decisions_file_of(document_path, tmp_path).read_text(encoding="utf-8"))

        document_path.write_bytes(b"second version")
        assert decisions_state_of(document_path, tmp_path) == "outdated"

    def test_a_text_without_a_fitting_answer_leaves_the_file_incomplete(self, tmp_path: Path) -> None:
        document_path = tmp_path / "AHB_IFTSTA_2.0h.docx"
        document_path.write_bytes(b"content")
        line_breaks = LineBreakResolver(load_decisions(document_path, tmp_path))
        line_breaks.to_running_text("IFTSTA", "155", RAW_TEXT)

        propose_decisions({document_path: line_breaks}, FakeDecider([[None]]), tmp_path, retry_rounds=0)

        assert decisions_state_of(document_path, tmp_path) == "incomplete"
        assert load_decisions(document_path, tmp_path).undecided == 3


class NotAsked:
    def decide(self, marked_texts: list[str]) -> list[str | None]:
        raise AssertionError(f"the model is asked for {marked_texts}")


def use(decider: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kohlrahbi.linebreaks.deciders.PydanticAiDecider", lambda _: decider)


def no_model_is_needed(monkeypatch: pytest.MonkeyPatch) -> None:
    def create_decider(_: str) -> None:
        raise AssertionError("the command asks for a model")

    monkeypatch.setattr("kohlrahbi.linebreaks.deciders.PydanticAiDecider", create_decider)


def save_decisions_without_a_decision(mirror_path: Path) -> Path:
    """
    Writes a decisions file that fits the checksum of the document and states no undecided line break,
    although the document has some: like a file from before kohlrahbi found these line breaks.
    """
    document_path = mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR
    LineBreakDecisions(document=DOCUMENT_IN_MIRROR, sha256=sha256_of(document_path)).save(
        mirror_path.parent / "decisions"
    )
    return document_path


class TestStatus:
    """``kohlrahbi linebreaks status`` on a mirror with one AHB document in two format versions."""

    def test_the_deviating_documents_are_listed_without_reading_a_document(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        no_document_is_read(monkeypatch)

        result = invoke("status", mirror_path)

        assert result.exit_code == 0, result.output
        assert "missing" in result.output
        assert "FV2604, FV2610" in result.output  # the document of two format versions is one document
        assert "1 of 1 AHB documents deviate" in result.output
        assert not (mirror_path.parent / "decisions").exists()
        assert invoke("status", mirror_path, "--fail-on-deviation").exit_code == 1

    def test_only_the_given_format_versions_are_checked(self, mirror_path: Path) -> None:
        result = invoke("status", mirror_path, "--format-version", "FV2610")
        assert "FV2604" not in result.output and "FV2610" in result.output

        result = invoke("status", mirror_path, "--format-version", "FV2510")
        assert result.exit_code == 1
        assert "does not exist" in result.output

    def test_recheck_reads_the_documents_and_counts_their_line_breaks(self, mirror_path: Path) -> None:
        result = invoke("status", mirror_path, "--recheck")

        assert result.exit_code == 0, result.output
        assert "section names" in result.output and "missing" in result.output
        assert "1 of 1 AHB documents deviate" in result.output
        assert not (mirror_path.parent / "decisions").exists()  # status writes no file
        # --fail-on-undecided reads the documents too
        assert invoke("status", mirror_path, "--fail-on-undecided").exit_code == 1

    def test_only_recheck_finds_the_undecided_line_breaks_of_a_file_that_looks_complete(
        self, mirror_path: Path
    ) -> None:
        document_path = save_decisions_without_a_decision(mirror_path)
        assert decisions_state_of(document_path, mirror_path.parent / "decisions") == "up to date"

        result = invoke("status", mirror_path, "--fail-on-deviation")
        assert result.exit_code == 0, result.output
        assert "are up to date" in result.output and "reads no document" in result.output

        result = invoke("status", mirror_path, "--recheck", "--fail-on-deviation")
        assert result.exit_code == 1
        assert "incomplete" in result.output
        assert "decide --recheck" in result.output


class TestDecide:
    """``kohlrahbi linebreaks decide`` on a mirror with one AHB document in two format versions."""

    MODEL = ("--model", "claude-agent:claude-opus-5-5")

    def test_a_deviating_document_gets_its_decisions_and_is_not_read_again(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        decider = AlwaysSpaceDecider()
        use(decider, monkeypatch)
        document_path = mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR
        decisions_path = mirror_path.parent / "decisions"

        result = invoke("decide", mirror_path, *self.MODEL)

        assert result.exit_code == 0, result.output
        assert decisions_state_of(document_path, decisions_path) == "up to date"
        decisions = load_decisions(document_path, decisions_path)
        assert decisions.count("space") > 0 and decisions.count("join") == 0
        assert decider.requests > 0
        assert decisions_file_of(document_path, decisions_path).name in result.output.replace("\n", "")
        assert invoke("status", mirror_path, "--fail-on-undecided", "--fail-on-deviation").exit_code == 0

        no_model_is_needed(monkeypatch)
        no_document_is_read(monkeypatch)
        result = invoke("decide", mirror_path, *self.MODEL)
        assert result.exit_code == 0
        assert "up to date" in result.output

    def test_only_the_documents_of_the_given_format_versions_are_decided(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use(AlwaysSpaceDecider(), monkeypatch)
        other_document = "AHB_IFTSTA_2.1_20261001_99991231_20261001_ooox_12162.docx"
        shutil.copy(TestLineBreaksOfAhbTables.DOCUMENT, mirror_path / "edi_energy_de" / "FV2604" / other_document)

        result = invoke("decide", mirror_path, *self.MODEL, "--format-version", "FV2610")

        assert result.exit_code == 0, result.output
        decisions_path = mirror_path.parent / "decisions"
        assert [path.stem for path in decisions_path.iterdir()] == [Path(DOCUMENT_IN_MIRROR).stem]

    def test_only_recheck_decides_the_line_breaks_of_a_file_that_looks_complete(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document_path = save_decisions_without_a_decision(mirror_path)
        decisions_path = mirror_path.parent / "decisions"
        no_model_is_needed(monkeypatch)
        assert invoke("decide", mirror_path, *self.MODEL).exit_code == 0
        assert load_decisions(document_path, decisions_path).count("space") == 0

        use(AlwaysSpaceDecider(), monkeypatch)
        result = invoke("decide", mirror_path, *self.MODEL, "--recheck")

        assert result.exit_code == 0, result.output
        assert load_decisions(document_path, decisions_path).count("space") > 0
        assert invoke("status", mirror_path, "--recheck", "--fail-on-deviation").exit_code == 0

    def test_recheck_does_not_change_a_file_that_is_complete(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use(AlwaysSpaceDecider(), monkeypatch)
        assert invoke("decide", mirror_path, *self.MODEL).exit_code == 0
        document_path = mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR
        file_path = decisions_file_of(document_path, mirror_path.parent / "decisions")
        content = file_path.read_bytes()

        use(NotAsked(), monkeypatch)
        result = invoke("decide", mirror_path, *self.MODEL, "--recheck")

        assert result.exit_code == 0, result.output
        assert "No decisions file changed" in result.output
        assert file_path.read_bytes() == content

    def test_a_document_without_line_breaks_gets_a_file_and_is_not_read_again(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use(NotAsked(), monkeypatch)
        monkeypatch.setattr("kohlrahbi.conditions.read_line_breaks_of_document", lambda *_: None)
        document_path = mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR

        result = invoke("decide", mirror_path, *self.MODEL)

        assert result.exit_code == 0, result.output
        assert decisions_state_of(document_path, mirror_path.parent / "decisions") == "up to date"
        no_document_is_read(monkeypatch)
        assert invoke("decide", mirror_path, *self.MODEL).exit_code == 0

    def test_a_changed_document_keeps_the_decisions_that_still_fit(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        use(AlwaysSpaceDecider(), monkeypatch)
        decisions_path = mirror_path.parent / "decisions"
        assert invoke("decide", mirror_path, *self.MODEL).exit_code == 0
        document_paths = [
            mirror_path / "edi_energy_de" / version / DOCUMENT_IN_MIRROR for version in ("FV2604", "FV2610")
        ]
        before = load_decisions(document_paths[0], decisions_path)
        for document_path in document_paths:  # the same document with another checksum
            with zipfile.ZipFile(document_path, "a") as archive:
                archive.writestr("customXml/note.txt", "a new version")
        assert decisions_state_of(document_paths[0], decisions_path) == "outdated"
        assert "outdated" in invoke("status", mirror_path).output

        use(NotAsked(), monkeypatch)  # the old file decides each line break
        result = invoke("decide", mirror_path, *self.MODEL)

        assert result.exit_code == 0, result.output
        after = load_decisions(document_paths[0], decisions_path)
        assert after.sha256 != before.sha256 and after.sha256 == sha256_of(document_paths[0])
        assert after.model_dump(exclude={"sha256"}) == before.model_dump(exclude={"sha256"})

    def test_a_document_with_undecided_line_breaks_stays_incomplete(
        self, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class NoAnswer:
            def decide(self, marked_texts: list[str]) -> list[str | None]:
                return [None] * len(marked_texts)

        use(NoAnswer(), monkeypatch)
        document_path = mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR

        result = invoke("decide", mirror_path, *self.MODEL, "--batch-size", "1000")

        assert result.exit_code == 0, result.output
        assert "stay undecided" in result.output
        assert decisions_state_of(document_path, mirror_path.parent / "decisions") == "incomplete"
        assert invoke("status", mirror_path, "--fail-on-deviation").exit_code == 1


class TestDocumentsWithoutUpToDateDecisions:
    """kohlrahbi does not read a document whose decisions file is missing, outdated or incomplete."""

    PRUEFI = "11042"

    @staticmethod
    def document_and_decisions_path(mirror_path: Path) -> tuple[Path, Path]:
        decisions_path = mirror_path.parent / "decisions"
        decisions_path.mkdir(exist_ok=True)
        return mirror_path / "edi_energy_de" / "FV2610" / DOCUMENT_IN_MIRROR, decisions_path

    def invoke(self, command: str, mirror_path: Path, monkeypatch: pytest.MonkeyPatch, *arguments: str) -> Any:
        """Runs ``kohlrahbi <command>`` for FV2610 on the mirror, with the output directory next to it."""
        _, decisions_path = self.document_and_decisions_path(mirror_path)
        for module in ("kohlrahbi.ahb", "kohlrahbi.conditions"):
            monkeypatch.setattr(
                f"{module}.get_pruefi_to_file_mapping", lambda *_, **__: {self.PRUEFI: DOCUMENT_IN_MIRROR}
            )
        mirror_and_output = ["-eemp", str(mirror_path), "--output-path", str(mirror_path.parent / "output")]
        decisions = ["--line-break-decisions-path", str(decisions_path)]
        return CliRunner().invoke(
            app, [command, "--format-version", "FV2610", "-y", *mirror_and_output, *decisions, *arguments]
        )

    def test_each_state_but_up_to_date_raises_an_error(self, mirror_path: Path) -> None:
        document_path, decisions_path = self.document_and_decisions_path(mirror_path)

        def state_in_error() -> str:
            with pytest.raises(DecisionsNotUpToDateError) as error:
                require_up_to_date_decisions([document_path], decisions_path)
            assert DOCUMENT_IN_MIRROR in str(error.value) and "linebreaks decide" in str(error.value)
            return error.value.states[document_path]

        assert state_in_error() == "missing"
        decisions = LineBreakDecisions(document=DOCUMENT_IN_MIRROR, sha256=sha256_of(document_path), undecided=2)
        decisions.save(decisions_path)
        assert state_in_error() == "incomplete"
        decisions.undecided = 0
        decisions.save(decisions_path)
        require_up_to_date_decisions([document_path], decisions_path)  # up to date
        with zipfile.ZipFile(document_path, "a") as archive:
            archive.writestr("customXml/note.txt", "a new version")
        assert state_in_error() == "outdated"

    def test_a_document_that_does_not_exist_is_skipped(self, tmp_path: Path) -> None:
        require_up_to_date_decisions([tmp_path / "AHB_IFTSTA_2.0h.docx"], tmp_path)

    @pytest.mark.parametrize(
        "command, arguments",
        [
            pytest.param("ahb", ["--pruefis", PRUEFI, "--file-type", "csv"], id="ahb"),
            pytest.param("conditions", [], id="conditions"),
        ],
    )
    def test_command_stops_before_it_reads_a_document(
        self, command: str, arguments: list[str], mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def read(path: str) -> None:
            raise AssertionError(f"{Path(path).name} is read")

        monkeypatch.setattr("docx.Document", read)

        result = self.invoke(command, mirror_path, monkeypatch, *arguments)

        assert result.exit_code == 1, result.output
        output = "".join(result.output.split())  # a narrow terminal breaks the lines
        assert f"{DOCUMENT_IN_MIRROR}:missing" in output and "kohlrahbilinebreaksdecide" in output
        assert not [path for path in (mirror_path.parent / "output").rglob("*") if path.is_file()]

    @pytest.mark.parametrize(
        "command, arguments, written_file",
        [
            pytest.param("ahb", ["--pruefis", PRUEFI, "--file-type", "csv"], f"{PRUEFI}.csv", id="ahb"),
            pytest.param("conditions", [], "conditions.json", id="conditions"),
        ],
    )
    def test_command_reads_a_document_with_up_to_date_decisions(
        self, command: str, arguments: list[str], written_file: str, mirror_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        document_path, decisions_path = self.document_and_decisions_path(mirror_path)
        LineBreakDecisions(document=DOCUMENT_IN_MIRROR, sha256=sha256_of(document_path)).save(decisions_path)

        result = self.invoke(command, mirror_path, monkeypatch, *arguments)

        assert result.exit_code == 0, result.output
        assert list((mirror_path.parent / "output").rglob(written_file))
