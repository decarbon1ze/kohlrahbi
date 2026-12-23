"""
Line breaks in the texts of an AHB table: the condition texts, the names and the section names.

A cell of an AHB document can hold hard line breaks, and a table row can end in the middle of a text.
kohlrahbi turns each text into running text, so it must decide for each break whether a space belongs there
("space", the break stands between two words) or not ("join", the break stands inside a word, a hyphenated
compound or an EDIFACT reference). The text alone does not tell.

The decisions are data: one file for each version of an AHB document holds them, bound to the content of that
document by its SHA-256. kohlrahbi applies the decisions of the file and uses a default for a break without a
decision, so its output never depends on a model. A model only proposes decisions for the breaks that have
none (``kohlrahbi linebreaks decide``); a person reviews the changed file before it is committed.

A decision is "join" or "space". Most "space" decisions agree with the default: such a decision records that
the line break was checked and that the default is right. An undecided line break is another case: it has no
entry in the file, so nobody checked it. Its default can be wrong. A line break is undecided if no run asked
for it (e.g. a newer kohlrahbi finds it in the same document), if the run was stopped, or if its answer was
rejected.

A decision for a condition holds for the condition with this key in this EDIFACT format. A decision for a name
(the columns "Codes und Qualifier" and "Beschreibung") or for a section name (the free text of the column
"EDIFACT Struktur") holds for the whole document: the same break occurs in many tables, with the same answer.

A new version of a document starts without decisions. ``decide`` first carries over the decisions that the file
of another version of the same document holds for the same text and the same break, and asks the model only
for the rest.

``decide`` finds the documents that need this without reading them: it compares the SHA-256 of each document with
its decisions file and reads only the documents whose file is missing, belongs to another content or records
line breaks without a decision. The SHA-256 tells that a document did not change, not that its decisions are
complete: a newer kohlrahbi can find line breaks in the same document that the file does not know. So
``decide --recheck`` and ``status --recheck`` read every document.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, Field

from kohlrahbi.docxfilefinder import DocxFileFinder
from kohlrahbi.logger import logger

ROW_BREAK = "\x1e"
"""Marks, inside the raw text of a condition, the place where the text continues in the next table row."""

NAMES: Final = "names"
"""The scope of the line breaks in the names of an AHB table: the columns "Codes und Qualifier" and "Beschreibung"."""

SECTION_NAMES: Final = "section_names"
"""The scope of the line breaks in the section names: the free text of the column "EDIFACT Struktur"."""

Kind = Literal["conditions", "names", "section_names"]
"""The kind of the texts that a line break stands in."""

KINDS: tuple[Kind, ...] = ("conditions", NAMES, SECTION_NAMES)


def kind_of(scope: str) -> Kind:
    """
    Returns the kind of the texts of a scope.
    The scope of a line break is NAMES, SECTION_NAMES, or the EDIFACT format of the condition that it stands in.
    """
    if scope == NAMES:
        return "names"
    if scope == SECTION_NAMES:
        return "section_names"
    return "conditions"


BREAK_SIGN = "⏎"
"""Stands for the break in the name of a line break, e.g. ``Messlokationsänderu⏎ng``."""

DEFAULT_DECISIONS_PATH = Path(__file__).parent / "decisions"
"""The directory with one decisions file for each version of an AHB document."""

Decision = Literal["join", "space"]


@dataclass(frozen=True)
class LineBreak:
    """A line break or row break between two parts of a text."""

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
        The default is a guess and not a checked decision. A break whose default was checked and found right
        has a "space" (or "join") decision in the file.
        """
        if self.is_row_break and self.left.endswith("-"):
            return "join"
        return "space"


def split_at_line_breaks(raw_text: str) -> list[str | LineBreak]:
    """
    Splits the raw text of a condition or a name into its parts: the texts without whitespace, a single space for
    each whitespace without a break, and a LineBreak for each whitespace that holds a line break or a row break.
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


def has_line_break(raw_text: str) -> bool:
    """Returns True if the raw text holds a line break between two of its parts."""
    return any(isinstance(piece, LineBreak) for piece in split_at_line_breaks(raw_text))


class DecidedLineBreaks(BaseModel):
    """The decided line breaks of one condition, or of the names or the section names, each by its name."""

    join: list[str] = Field(default_factory=list)
    space: list[str] = Field(default_factory=list)

    def sorted(self) -> dict[str, list[str]]:
        """The decisions as they stand in a decisions file."""
        return {"join": sorted(self.join), "space": sorted(self.space)}


class LineBreakDecisions(BaseModel):
    """The line break decisions for one version of an AHB document."""

    document: str
    """The file name of the AHB document."""
    sha256: str
    """The SHA-256 of the document file. The decisions hold only for this content."""
    undecided: int = 0
    """
    The number of line breaks of the document that had no decision when a run wrote the file, e.g. because the
    run was stopped or an answer did not fit its text. A file with undecided line breaks is incomplete.
    Undecided does not mean that the default was confirmed: a confirmed default is a decision of the file.
    """
    conditions: dict[str, dict[str, DecidedLineBreaks]] = Field(default_factory=dict)
    """The decisions for the condition texts, by EDIFACT format and condition key."""
    names: DecidedLineBreaks = Field(default_factory=DecidedLineBreaks)
    """The decisions for the names of the document."""
    section_names: DecidedLineBreaks = Field(default_factory=DecidedLineBreaks)
    """The decisions for the section names of the document."""

    def _decided(self, scope: str, condition_key: str) -> DecidedLineBreaks | None:
        """The decided line breaks of a condition, of the names or of the section names."""
        if scope == NAMES:
            return self.names
        if scope == SECTION_NAMES:
            return self.section_names
        return self.conditions.get(scope, {}).get(condition_key)

    def decision(self, scope: str, condition_key: str, line_break: LineBreak) -> Decision | None:
        """
        Returns the decision for a line break, or None if the file has none.
        ``scope`` is the EDIFACT format of the condition with ``condition_key``.
        For a name it is NAMES or SECTION_NAMES, and ``condition_key`` is empty.
        """
        decided = self._decided(scope, condition_key)
        if decided is None:
            return None
        if line_break.name in decided.join:
            return "join"
        if line_break.name in decided.space:
            return "space"
        return None

    def decide(self, scope: str, condition_key: str, line_break: LineBreak, decision: Decision) -> None:
        """Stores the decision for a line break of a condition or a name, see ``decision``."""
        decided = self._decided(scope, condition_key)
        if decided is None:
            decided = self.conditions.setdefault(scope, {}).setdefault(condition_key, DecidedLineBreaks())
        other, own = (decided.space, decided.join) if decision == "join" else (decided.join, decided.space)
        if line_break.name in other:
            other.remove(line_break.name)
        if line_break.name not in own:
            own.append(line_break.name)

    def count(self, decision: Decision, kind: Kind | None = None) -> int:
        """Returns the number of line breaks with this decision, in the texts of one kind or in all texts."""
        decided_of_kind: dict[Kind, list[DecidedLineBreaks]] = {
            "conditions": [
                of_condition for of_format in self.conditions.values() for of_condition in of_format.values()
            ],
            "names": [self.names],
            "section_names": [self.section_names],
        }
        return sum(
            len(getattr(decided, decision))
            for kind_of_texts, all_decided in decided_of_kind.items()
            if kind in (None, kind_of_texts)
            for decided in all_decided
        )

    def save(self, decisions_path: Path) -> Path:
        """
        Writes the decisions to their file in the decisions directory and returns its path.
        The file is sorted, so that two runs with the same decisions write the same bytes.
        It states the names and the section names only if it has a decision for them, and the number of
        undecided line breaks only if there are some.
        """
        conditions = {
            edifact_format: {
                key: of_condition.sorted()
                for key, of_condition in sorted(of_format.items(), key=lambda item: int(item[0]))
            }
            for edifact_format, of_format in sorted(self.conditions.items())
        }
        content: dict[str, object] = {"document": self.document, "sha256": self.sha256}
        if self.undecided:
            content["undecided"] = self.undecided
        content["conditions"] = conditions
        for scope, decided in ((NAMES, self.names), (SECTION_NAMES, self.section_names)):
            if decided.join or decided.space:
                content[scope] = decided.sorted()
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


DecisionsState = Literal["up to date", "incomplete", "outdated", "missing"]
"""How the decisions file of an AHB document fits the document, see ``decisions_state_of``."""


def decisions_state_of(
    document_path: Path,
    decisions_path: Path = DEFAULT_DECISIONS_PATH,
    line_breaks: "LineBreakResolver | None" = None,
) -> DecisionsState:
    """
    Compares an AHB document with its decisions file:

    - "missing": the document has no decisions file.
    - "outdated": the SHA-256 of the file differs from the document, so it belongs to another content.
    - "incomplete": the file belongs to the document, but line breaks have no decision.
    - "up to date": the file belongs to the document, and no line break is undecided.

    Without ``line_breaks`` the function does not read the content of the document: it trusts the number of
    undecided line breaks that the file records. This number is from the run that wrote the file, so a document
    can have undecided line breaks that the file does not know, e.g. the ones that a newer kohlrahbi finds.
    ``line_breaks`` is the resolver that read the whole document with the decisions of the file. With it the
    function counts the line breaks that the document has now.
    """
    file_path = decisions_file_of(document_path, decisions_path)
    if not file_path.exists():
        return "missing"
    decisions = LineBreakDecisions.model_validate_json(file_path.read_text(encoding="utf-8"))
    if decisions.sha256 != sha256_of(document_path):
        return "outdated"
    undecided = decisions.undecided if line_breaks is None else line_breaks.count_undecided()
    return "incomplete" if undecided else "up to date"


class DecisionsNotUpToDateError(Exception):
    """
    The decisions file of an AHB document that kohlrahbi shall read is missing, outdated or incomplete.
    ``states`` holds each of these documents with the state of its decisions file.
    """

    def __init__(self, states: dict[Path, DecisionsState]) -> None:
        self.states = states
        documents = "\n".join(f"  - {document_path.name}: {state}" for document_path, state in states.items())
        super().__init__(
            f"The line break decisions of {len(states)} AHB documents are not up to date:\n{documents}\n"
            "'kohlrahbi linebreaks decide' decides their line breaks."
        )


def require_up_to_date_decisions(document_paths: Iterable[Path], decisions_path: Path = DEFAULT_DECISIONS_PATH) -> None:
    """
    Raises a DecisionsNotUpToDateError if the decisions file of one of the AHB documents is missing, outdated
    or incomplete, see ``decisions_state_of``. The line breaks of such a document would get their default
    instead of a decision, so kohlrahbi does not read it.
    The function does not read the content of the documents, and it skips a document that does not exist.
    """
    states = {
        document_path: decisions_state_of(document_path, decisions_path)
        for document_path in sorted(set(document_paths))
        if document_path.exists()
    }
    not_up_to_date: dict[Path, DecisionsState] = {
        document_path: state for document_path, state in states.items() if state != "up to date"
    }
    if not_up_to_date:
        raise DecisionsNotUpToDateError(not_up_to_date)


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
    Turns the raw texts of one document into running text: its conditions, its names and its section names.
    It applies the decisions of the document, collects the raw texts that hold a break without a decision and
    the line breaks whose decision differs from their default.
    """

    def __init__(self, decisions: LineBreakDecisions | None = None) -> None:
        self.decisions = decisions
        self.undecided: dict[tuple[str, str], dict[str, None]] = {}
        """
        The raw texts with an undecided line break, in document order: the conditions by EDIFACT format and
        condition key, the names by NAMES or SECTION_NAMES and an empty key.
        """
        self._differing_from_default: set[tuple[str, str, str]] = set()
        self._raw_texts: dict[tuple[str, str, str], str] = {}
        """The raw text of each text that has a line break, by scope, condition key and running text."""

    def to_running_text(self, scope: str, condition_key: str, raw_text: str) -> str:
        """
        Returns the text as running text: each line break becomes a space or nothing.
        ``scope`` is the EDIFACT format of the condition with ``condition_key``.
        For a name it is NAMES or SECTION_NAMES, and ``condition_key`` is empty.
        """
        running_text: list[str] = []
        has_line_break_in_text = has_undecided_break = False
        for piece in split_at_line_breaks(raw_text):
            if isinstance(piece, LineBreak):
                has_line_break_in_text = True
                decision = self._decision(scope, condition_key, piece)
                if decision is None:
                    has_undecided_break = True
                    decision = piece.default
                elif decision != piece.default:
                    self._differing_from_default.add((scope, condition_key, piece.name))
                running_text.append("" if decision == "join" else " ")
            else:
                running_text.append(piece)
        if has_undecided_break:
            self.undecided.setdefault((scope, condition_key), {})[raw_text.strip()] = None
        if has_line_break_in_text:
            self._raw_texts[(scope, condition_key, "".join(running_text))] = raw_text.strip()
        return "".join(running_text)

    def raw_text_of(self, scope: str, condition_key: str, running_text: str) -> str:
        """
        Returns the raw text of a text that ``to_running_text`` returned, with its line breaks.
        A text that holds it as one of its parts then has the same line breaks, whatever their decisions are:
        the name of a line break never depends on the decision for another one.
        Returns the running text itself if it has no line break.
        """
        return self._raw_texts.get((scope, condition_key, running_text), running_text)

    def mark_undecided(self, scope: str, condition_key: str, raw_text: str) -> tuple[str, list[LineBreak]]:
        """
        Returns the text as running text with a marker ⟦n⟧ in place of each undecided line break,
        and the undecided line breaks in the order of their markers.
        """
        marked_text: list[str] = []
        undecided: list[LineBreak] = []
        for piece in split_at_line_breaks(raw_text):
            if not isinstance(piece, LineBreak):
                marked_text.append(piece)
                continue
            decision = self._decision(scope, condition_key, piece)
            if decision is None:
                undecided.append(piece)
                marked_text.append(f"⟦{len(undecided)}⟧")
            else:
                marked_text.append("" if decision == "join" else " ")
        return "".join(marked_text), undecided

    def carry_over(self, other_versions: list[LineBreakDecisions]) -> int:
        """
        Decides each undecided line break like the first of the other versions of the document that has a decision
        for the same text and the same break. Returns the number of line breaks that it decided.
        """
        if self.decisions is None:
            return 0
        carried_over = 0
        for (scope, condition_key, _), line_break in sorted(self._undecided_line_breaks().items()):
            decisions_of_other_versions = (
                other_version.decision(scope, condition_key, line_break) for other_version in other_versions
            )
            decision = next((decision for decision in decisions_of_other_versions if decision is not None), None)
            if decision is not None:
                self.decisions.decide(scope, condition_key, line_break, decision)
                carried_over += 1
        return carried_over

    def save_decisions(self, decisions_path: Path) -> Path:
        """
        Writes the decisions of the document to their file and returns its path.
        The file records how many line breaks of the texts that the resolver read have no decision, so it tells
        whether the decisions of the document are complete. Call it after the resolver read the whole document.
        """
        if self.decisions is None:
            raise ValueError("The resolver has no decisions to save.")
        self.decisions.undecided = self.count_undecided()
        return self.decisions.save(decisions_path)

    def count_undecided(self, kind: Kind | None = None) -> int:
        """
        Returns the number of distinct line breaks without a decision, in the texts of one kind or in all texts.
        Nobody checked these line breaks. A line break whose default was confirmed has a decision and does not count.
        """
        return sum(1 for scope, _, _ in self._undecided_line_breaks() if kind in (None, kind_of(scope)))

    def count_differing_from_default(self, kind: Kind | None = None) -> int:
        """
        Returns the number of distinct line breaks whose decision differs from their default, in the texts of one
        kind or in all texts. Without these decisions their text would be another one.
        """
        return sum(1 for scope, _, _ in self._differing_from_default if kind in (None, kind_of(scope)))

    def _undecided_line_breaks(self) -> dict[tuple[str, str, str], LineBreak]:
        """The line breaks without a decision, each by its scope, its condition key and its name."""
        return {
            (scope, condition_key, line_break.name): line_break
            for (scope, condition_key), raw_texts in self.undecided.items()
            for raw_text in raw_texts
            for line_break in self.mark_undecided(scope, condition_key, raw_text)[1]
        }

    def _decision(self, scope: str, condition_key: str, line_break: LineBreak) -> Decision | None:
        if self.decisions is None:
            return None
        return self.decisions.decision(scope, condition_key, line_break)


class LineBreaksOfFormat:
    """The line breaks of one document, for the AHB tables and the conditions of one EDIFACT format."""

    def __init__(self, line_breaks: LineBreakResolver, edifact_format: str) -> None:
        self.line_breaks = line_breaks
        self.edifact_format = edifact_format

    @classmethod
    def without_decisions(cls) -> "LineBreaksOfFormat":
        """Line breaks that all get their default."""
        return cls(LineBreakResolver(), "")

    def to_running_text(self, condition_key: str, raw_text: str) -> str:
        """Returns the condition as running text: each line break becomes a space or nothing."""
        return self.line_breaks.to_running_text(self.edifact_format, condition_key, raw_text)

    def raw_condition_text(self, condition_key: str, running_text: str) -> str:
        """Returns the raw text of a condition that ``to_running_text`` returned, with its line breaks."""
        return self.line_breaks.raw_text_of(self.edifact_format, condition_key, running_text)

    def name_to_running_text(self, raw_text: str) -> str:
        """Returns the name of a data element, a code or a segment group as running text."""
        return self.line_breaks.to_running_text(NAMES, "", raw_text)

    def continue_name(self, name: str, next_line: str) -> str:
        """
        Returns a name together with the line that continues it in the next table row, as running text.
        ``name`` and ``next_line`` are texts that ``name_to_running_text`` or this method returned.
        """
        raw_name, raw_next_line = (self.line_breaks.raw_text_of(NAMES, "", text) for text in (name, next_line))
        return self.name_to_running_text(f"{raw_name}\n{raw_next_line}")

    def section_name_to_running_text(self, raw_text: str) -> str:
        """Returns the section name as running text."""
        return self.line_breaks.to_running_text(SECTION_NAMES, "", raw_text)

    def continue_section_name(self, section_name: str, next_line: str) -> str:
        """
        Returns a section name together with the line that continues it in the next table row, as running text.
        ``section_name`` and ``next_line`` are texts that ``section_name_to_running_text`` or this method returned.
        """
        raw_section_name, raw_next_line = (
            self.line_breaks.raw_text_of(SECTION_NAMES, "", text) for text in (section_name, next_line)
        )
        return self.section_name_to_running_text(f"{raw_section_name}\n{raw_next_line}")
