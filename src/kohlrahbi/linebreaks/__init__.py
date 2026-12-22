"""
Line breaks in condition texts.

A conditions cell of an AHB document can hold hard line breaks, and a table row can end in the middle of a text.
kohlrahbi turns a condition into running text, so it must decide for each break whether a space belongs there
("space", the break stands between two words) or not ("join", the break stands inside a word, a hyphenated
compound or an EDIFACT reference). The text alone does not tell.

The decisions are data: one file for each version of an AHB document holds them, bound to the content of that
document by its SHA-256. kohlrahbi applies the decisions of the file and uses a default for a break without a
decision, so its output never depends on a model. A model only proposes decisions for the breaks that have
none (``kohlrahbi linebreaks decide``); a person reviews the changed file before it is committed.

A new version of a document starts without decisions. ``decide`` first carries over the decisions that the file
of another version of the same document holds for the same condition and the same break, and asks the model only
for the rest.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from kohlrahbi.docxfilefinder import DocxFileFinder
from kohlrahbi.logger import logger

ROW_BREAK = "\x1e"
"""Marks, inside the raw text of a condition, the place where the text continues in the next table row."""

BREAK_SIGN = "⏎"
"""Stands for the break in the name of a line break, e.g. ``Messlokationsänderu⏎ng``."""

DEFAULT_DECISIONS_PATH = Path(__file__).parent / "decisions"
"""The directory with one decisions file for each version of an AHB document."""

Decision = Literal["join", "space"]


@dataclass(frozen=True)
class LineBreak:
    """A line break or row break between two parts of a condition text."""

    left: str
    """The text before the break, up to the last whitespace."""
    right: str
    """The text after the break, up to the next whitespace."""
    is_row_break: bool
    """True if the text continues in the next table row at this break."""

    @property
    def name(self) -> str:
        """The name of the break in a decisions file."""
        return f"{self.left}{BREAK_SIGN}{self.right}"

    @property
    def default(self) -> Decision:
        """
        The decision for a break that no decisions file covers: a space.
        Only a row break after a hyphen joins, e.g. "Messprodukt-" and "Position-Codes".
        """
        return "join" if self.is_row_break and self.left.endswith("-") else "space"


def split_at_line_breaks(raw_text: str) -> list[str | LineBreak]:
    """
    Splits the raw text of a condition into its parts: the texts without whitespace, a single space for each
    whitespace without a break, and a LineBreak for each whitespace that holds a line break or a row break.
    """
    parts = re.split(r"(\s+)", raw_text.strip())
    pieces: list[str | LineBreak] = []
    for index, part in enumerate(parts):
        if index % 2 == 0:
            pieces.append(part)
        elif "\n" in part or ROW_BREAK in part:
            pieces.append(LineBreak(left=parts[index - 1], right=parts[index + 1], is_row_break=ROW_BREAK in part))
        else:
            pieces.append(" ")
    return pieces


class LineBreaksOfCondition(BaseModel):
    """The decided line breaks of one condition, each by its name."""

    join: list[str] = Field(default_factory=list)
    space: list[str] = Field(default_factory=list)


class LineBreakDecisions(BaseModel):
    """The line break decisions for one version of an AHB document."""

    document: str
    """The file name of the AHB document."""
    sha256: str
    """The SHA-256 of the document file. The decisions hold only for this content."""
    conditions: dict[str, dict[str, LineBreaksOfCondition]] = Field(default_factory=dict)
    """The decisions by EDIFACT format and condition key."""

    def decision(self, edifact_format: str, condition_key: str, line_break: LineBreak) -> Decision | None:
        """Returns the decision for a line break of a condition, or None if the file has none."""
        of_condition = self.conditions.get(edifact_format, {}).get(condition_key)
        if of_condition is None:
            return None
        if line_break.name in of_condition.join:
            return "join"
        if line_break.name in of_condition.space:
            return "space"
        return None

    def decide(self, edifact_format: str, condition_key: str, line_break: LineBreak, decision: Decision) -> None:
        """Stores the decision for a line break of a condition."""
        of_condition = self.conditions.setdefault(edifact_format, {}).setdefault(condition_key, LineBreaksOfCondition())
        other, own = (
            (of_condition.space, of_condition.join)
            if decision == "join"
            else (
                of_condition.join,
                of_condition.space,
            )
        )
        if line_break.name in other:
            other.remove(line_break.name)
        if line_break.name not in own:
            own.append(line_break.name)

    def count(self, decision: Decision) -> int:
        """Returns the number of line breaks with this decision."""
        return sum(
            len(getattr(of_condition, decision))
            for of_format in self.conditions.values()
            for of_condition in of_format.values()
        )

    def save(self, decisions_path: Path) -> Path:
        """
        Writes the decisions to their file in the decisions directory and returns its path.
        The file is sorted, so that two runs with the same decisions write the same bytes.
        """
        conditions = {
            edifact_format: {
                key: {"join": sorted(of_condition.join), "space": sorted(of_condition.space)}
                for key, of_condition in sorted(of_format.items(), key=lambda item: int(item[0]))
            }
            for edifact_format, of_format in sorted(self.conditions.items())
        }
        content = {"document": self.document, "sha256": self.sha256, "conditions": conditions}
        file_path = decisions_file_of(Path(self.document), decisions_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return file_path


def decisions_file_of(document_path: Path, decisions_path: Path) -> Path:
    """Returns the path of the decisions file for an AHB document. Its name is the name of the document."""
    return decisions_path / f"{document_path.stem}.json"


def sha256_of(document_path: Path) -> str:
    """Returns the SHA-256 of a document file."""
    return hashlib.sha256(document_path.read_bytes()).hexdigest()


def load_decisions(document_path: Path, decisions_path: Path = DEFAULT_DECISIONS_PATH) -> LineBreakDecisions:
    """
    Loads the line break decisions for an AHB document.
    Returns empty decisions if the document has no decisions file, or if the file belongs to another content
    of the document: decisions hold for one version of a document only.
    """
    sha256 = sha256_of(document_path)
    file_path = decisions_file_of(document_path, decisions_path)
    if file_path.exists():
        decisions = LineBreakDecisions.model_validate_json(file_path.read_text(encoding="utf-8"))
        if decisions.sha256 == sha256:
            return decisions
        logger.warning(
            "The line break decisions in %s belong to another version of %s. kohlrahbi does not use them.",
            file_path,
            document_path.name,
        )
    return LineBreakDecisions(document=document_path.name, sha256=sha256)


_DATES_AND_ID_OF_DOCUMENT = re.compile(r"_(\d{8})_(\d{8})_(\d{8})_[a-z]{4}_(\d+)$")


def _age_of(document_name: str) -> tuple[int, int, int, int, str]:
    """
    Orders the versions of a document from old to new: by the start and the end of the validity, the date of
    publication and the id that the name of the document states, e.g.
    ``AHB_REMADV_1.0a_20260401_99991231_20260401_ooox_11951.docx``. A name without them is the oldest.
    """
    dates_and_id = _DATES_AND_ID_OF_DOCUMENT.search(Path(document_name).stem)
    valid_from, valid_until, published, document_id = (
        (int(number) for number in dates_and_id.groups()) if dates_and_id else (0, 0, 0, 0)
    )
    return valid_from, valid_until, published, document_id, document_name


def load_decisions_of_other_versions(
    decisions: LineBreakDecisions, decisions_path: Path = DEFAULT_DECISIONS_PATH
) -> list[LineBreakDecisions]:
    """
    Loads the decisions files of the other versions of the AHB document of ``decisions``, the newest version first.
    A file belongs to another version if it is for the same AHB (e.g. ``AHB_UTILMD_S``) and another content.
    """
    ahb_of = DocxFileFinder.get_first_part_of_ahb_docx_file_name
    other_versions: list[LineBreakDecisions] = []
    for file_path in sorted(decisions_path.glob("*.json")):
        other = LineBreakDecisions.model_validate_json(file_path.read_text(encoding="utf-8"))
        if other.sha256 != decisions.sha256 and ahb_of(Path(other.document)) == ahb_of(Path(decisions.document)):
            other_versions.append(other)
    return sorted(other_versions, key=lambda other: _age_of(other.document), reverse=True)


class LineBreakResolver:
    """
    Turns the raw texts of the conditions of one document into running text.
    It applies the decisions of the document, collects the raw texts that hold a break without a decision and
    the line breaks whose decision differs from their default.
    """

    def __init__(self, decisions: LineBreakDecisions | None = None) -> None:
        self.decisions = decisions
        self.undecided: dict[tuple[str, str], dict[str, None]] = {}
        """The raw texts with an undecided line break, by EDIFACT format and condition key, in document order."""
        self._differing_from_default: set[tuple[str, str, str]] = set()

    def to_running_text(self, edifact_format: str, condition_key: str, raw_text: str) -> str:
        """Returns the condition as running text: each line break becomes a space or nothing."""
        running_text: list[str] = []
        has_undecided_break = False
        for piece in split_at_line_breaks(raw_text):
            if isinstance(piece, LineBreak):
                decision = self._decision(edifact_format, condition_key, piece)
                if decision is None:
                    has_undecided_break = True
                    decision = piece.default
                elif decision != piece.default:
                    self._differing_from_default.add((edifact_format, condition_key, piece.name))
                running_text.append("" if decision == "join" else " ")
            else:
                running_text.append(piece)
        if has_undecided_break:
            self.undecided.setdefault((edifact_format, condition_key), {})[raw_text.strip()] = None
        return "".join(running_text)

    def mark_undecided(self, edifact_format: str, condition_key: str, raw_text: str) -> tuple[str, list[LineBreak]]:
        """
        Returns the condition as running text with a marker ⟦n⟧ in place of each undecided line break,
        and the undecided line breaks in the order of their markers.
        """
        marked_text: list[str] = []
        undecided: list[LineBreak] = []
        for piece in split_at_line_breaks(raw_text):
            if not isinstance(piece, LineBreak):
                marked_text.append(piece)
                continue
            decision = self._decision(edifact_format, condition_key, piece)
            if decision is None:
                undecided.append(piece)
                marked_text.append(f"⟦{len(undecided)}⟧")
            else:
                marked_text.append("" if decision == "join" else " ")
        return "".join(marked_text), undecided

    def carry_over(self, other_versions: list[LineBreakDecisions]) -> int:
        """
        Decides each undecided line break like the first of the other versions of the document that has a decision
        for the same condition and the same break. Returns the number of line breaks that it decided.
        """
        if self.decisions is None:
            return 0
        carried_over = 0
        for (edifact_format, condition_key, _), line_break in sorted(self._undecided_line_breaks().items()):
            decisions_of_other_versions = (
                other_version.decision(edifact_format, condition_key, line_break) for other_version in other_versions
            )
            decision = next((decision for decision in decisions_of_other_versions if decision is not None), None)
            if decision is not None:
                self.decisions.decide(edifact_format, condition_key, line_break, decision)
                carried_over += 1
        return carried_over

    def count_undecided(self) -> int:
        """Returns the number of distinct line breaks without a decision."""
        return len(self._undecided_line_breaks())

    def count_differing_from_default(self) -> int:
        """
        Returns the number of distinct line breaks whose decision differs from their default.
        Without these decisions the text of their condition would be another one.
        """
        return len(self._differing_from_default)

    def _undecided_line_breaks(self) -> dict[tuple[str, str, str], LineBreak]:
        """The line breaks without a decision, each by its EDIFACT format, its condition key and its name."""
        return {
            (edifact_format, condition_key, line_break.name): line_break
            for (edifact_format, condition_key), raw_texts in self.undecided.items()
            for raw_text in raw_texts
            for line_break in self.mark_undecided(edifact_format, condition_key, raw_text)[1]
        }

    def _decision(self, edifact_format: str, condition_key: str, line_break: LineBreak) -> Decision | None:
        if self.decisions is None:
            return None
        return self.decisions.decision(edifact_format, condition_key, line_break)


class LineBreaksOfFormat:  # pylint: disable=too-few-public-methods
    """The line breaks of the conditions of one EDIFACT format in one document."""

    def __init__(self, line_breaks: LineBreakResolver, edifact_format: str) -> None:
        self.line_breaks = line_breaks
        self.edifact_format = edifact_format

    def to_running_text(self, condition_key: str, raw_text: str) -> str:
        """Returns the condition as running text: each line break becomes a space or nothing."""
        return self.line_breaks.to_running_text(self.edifact_format, condition_key, raw_text)
