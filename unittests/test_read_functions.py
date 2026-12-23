from pathlib import Path

import docx
import pytest
from docx import Document
from docx.text.paragraph import Paragraph
from efoli import EdifactFormat, EdifactFormatVersion

from kohlrahbi.ahb import get_pruefi_to_file_mapping
from kohlrahbi.ahbtable.ahbcondtions import AhbConditions
from kohlrahbi.ahbtable.ahbpackagetable import AhbPackageTable
from kohlrahbi.conditions import find_all_files_from_all_pruefis
from kohlrahbi.read_functions import get_all_conditions_from_doc, is_item_package_heading
from unittests import test_formats


def create_heading_paragraph(text: str, style: str) -> Paragraph:
    paragraph = Document().add_paragraph(text)
    paragraph.style = style
    return paragraph


@pytest.mark.snapshot
class TestReadFunctions:
    @pytest.mark.parametrize(
        "item, style_name, expected_boolean",
        [
            pytest.param(
                create_heading_paragraph("Übersicht der Pakete in der UTILMD", "Heading 1"),
                "Heading 1",
                True,
                id="heading1_valid",
            ),
            pytest.param(
                create_heading_paragraph("Übersicht der Pakete in der UTILMD", "Heading 2"),
                "Heading 2",
                True,
                id="heading2_valid",
            ),
            pytest.param(
                create_heading_paragraph("Übersicht der Pakete in der UTILMD", "Heading 3"),
                "Heading 3",
                False,
                id="invalid_style",
            ),
            pytest.param(
                create_heading_paragraph("Übersicht der Pakete in der IFSTA", "Heading 2"),
                "Heading 2",
                False,
                id="invalid_edifact_format",
            ),
            pytest.param(
                Document().add_table(rows=1, cols=1),
                "Heading 2",
                False,
                id="table_invalid",
            ),
        ],
    )
    def test_is_package_item_heading(
        self, item: Paragraph | docx.table.Table | None, style_name: str, expected_boolean: bool
    ) -> None:
        assert is_item_package_heading(item, style_name, EdifactFormat.UTILMD) == expected_boolean

    @pytest.mark.parametrize(
        "edifact_format, heading, style_name, expected_boolean",
        [
            pytest.param(EdifactFormat.UTILMDS, "Übersicht der Pakete in der UTILMD", "Heading 1", True, id="strom_h1"),
            pytest.param(EdifactFormat.UTILMDS, "Übersicht der Pakete in der UTILMD", "Heading 2", True, id="strom_h2"),
            pytest.param(EdifactFormat.UTILMDG, "Übersicht der Pakete in der UTILMD", "Heading 1", True, id="gas"),
            pytest.param(EdifactFormat.UTILMDW, "Übersicht der Pakete in der UTILMD", "Heading 1", True, id="wasser"),
            pytest.param(
                EdifactFormat.UTILMDS, "Übersicht der Pakete in der UTILTS", "Heading 1", False, id="strom_other_format"
            ),
            pytest.param(
                EdifactFormat.UTILTS, "Übersicht der Pakete in der UTILMD", "Heading 1", False, id="other_format_utilmd"
            ),
        ],
    )
    def test_is_package_item_heading_of_utilmd_variants(
        self, edifact_format: EdifactFormat, heading: str, style_name: str, expected_boolean: bool
    ) -> None:
        """The documents for UTILMD Strom, Gas and Wasser name the message UTILMD in the heading."""
        item = create_heading_paragraph(heading, style_name)
        assert is_item_package_heading(item, style_name, edifact_format) == expected_boolean

    @pytest.mark.parametrize(
        "edifact_format",
        [
            pytest.param(
                format,
                id=str(format),
            )
            for format in test_formats
        ],
    )
    def test_get_all_conditions_from_doc(self, edifact_format: EdifactFormat, tmp_path: Path, snapshot: object) -> None:

        edi_repo_path = Path(str(Path(__file__).parents[1] / "edi_energy_mirror"))
        pruefi_to_file_mapping = get_pruefi_to_file_mapping(edi_repo_path, EdifactFormatVersion.FV2404)

        collected_conditions: AhbConditions = AhbConditions()
        collected_packages: AhbPackageTable = AhbPackageTable()
        all_format_files = find_all_files_from_all_pruefis(pruefi_to_file_mapping)

        files = all_format_files.get(edifact_format)
        assert files is not None

        for file in files:
            doc = docx.Document(str(edi_repo_path / "edi_energy_de/FV2404" / Path(file)))
            assert doc
            packages, cond_table = get_all_conditions_from_doc(doc, edifact_format)
            assert packages is not None
            if packages.table is not None:
                collected_conditions.include_condition_dict(packages.provide_conditions(edifact_format))
            collected_conditions.include_condition_dict(cond_table.conditions_dict)
            collected_packages.include_package_dict(packages.package_dict)
        assert collected_conditions == snapshot
        # mypy narrows `snapshot`'s type from `object` to `AhbConditions` after the assert above,
        # then flags this unrelated comparison as non-overlapping - a false positive, not a real bug.
        assert collected_packages == snapshot  # type: ignore[comparison-overlap]
