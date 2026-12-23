"""
Test the table_header module.
"""

import pytest

from kohlrahbi.table_header import create_mapping_of_tabstop_positions, join_hyphenated_words


@pytest.mark.parametrize(
    "initial, current, expected",
    [
        pytest.param([10, 20, 30], [15, 25, 35], {15: 10, 25: 20, 35: 30}, id="normal_operation"),
        pytest.param([], [], {}, id="empty_lists"),
        pytest.param([10, 20], [12, 22, 32], {12: 10, 22: 20, 32: 20}, id="unequal_lengths"),
        pytest.param([10, 20, 30], [10, 20, 30], {10: 10, 20: 20, 30: 30}, id="identical_lists"),
    ],
)
def test_create_mapping(initial: list[int], current: list[int], expected: dict[int, int]) -> None:
    """
    Test the create_mapping_of_tabstop_positions function.
    """
    assert create_mapping_of_tabstop_positions(initial, current) == expected


@pytest.mark.parametrize(
    "initial, current",
    [
        pytest.param([float("inf"), 200, 300], [float("inf"), 2, 3], id="no_possible_match"),
    ],
)
def test_create_mapping_error(initial: list[int], current: list[int]) -> None:
    """
    Test the create_mapping_of_tabstop_positions function with an error.

    The error is a bit artificial and should not occur in real life.
    """
    with pytest.raises(ValueError):
        create_mapping_of_tabstop_positions(initial, current)


@pytest.mark.parametrize(
    "text, expected",
    [
        pytest.param("Bestätigung Verpflicht-ungsanfrage", "Bestätigung Verpflichtungsanfrage", id="hyphen in a word"),
        pytest.param("Status- meldung", "Statusmeldung", id="hyphen at the end of a line"),
        pytest.param(
            "Anforder. Liefer- anten- clearing- liste", "Anforder. Lieferantenclearingliste", id="several hyphens"
        ),
        pytest.param(
            "Stornierung Sperr-/Entsperr- auftrag",
            "Stornierung Sperr-/Entsperrauftrag",
            id="hyphen before a slash stays",
        ),
        pytest.param("iMS-Ersteinbau-zust.", "iMS-Ersteinbauzust.", id="hyphen after a capital letter stays"),
        pytest.param("EEG-Überführungs-ZR", "EEG-Überführungs-ZR", id="hyphen before a capital letter stays"),
        pytest.param("An- und Abmeldung", "An- und Abmeldung", id="omitted part of a word before und"),
        pytest.param("Trennung von Positions- u. Summenteil", "Trennung von Positions- u. Summenteil", id="before u."),
        pytest.param("Strom- bzw. Gasrechnung", "Strom- bzw. Gasrechnung", id="omitted part of a word before bzw."),
        pytest.param("Bestellungsantwort / -mitteilung", "Bestellungsantwort / -mitteilung", id="hyphen after a space"),
        pytest.param("LF an NB", "LF an NB", id="no hyphen"),
    ],
)
def test_join_hyphenated_words(text: str, expected: str) -> None:
    assert join_hyphenated_words(text) == expected
