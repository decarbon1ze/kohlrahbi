"""
Proposes decisions for the line breaks that have none.

A line break that another version of the document has a decision for gets that decision.
A decider (usually a model) answers for each undecided line break of a text with "S" (space) or "J" (join).
A text is a condition, a name or a section name. The decider never returns text, so it cannot change a character
of a text. An answer that does not fit the line breaks of its text is rejected. The decider is asked for such a
text again, in a request of its own. If no answer fits, the line breaks stay undecided.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from kohlrahbi.linebreaks import LineBreak, LineBreakDecisions, LineBreakResolver, load_decisions_of_other_versions
from kohlrahbi.logger import logger


class LineBreakDecider(Protocol):  # pylint: disable=too-few-public-methods
    """Decides the undecided line breaks of condition texts, names and section names."""

    def decide(self, marked_texts: list[str]) -> list[str | None]:
        """
        Takes texts in which a marker ⟦n⟧ stands for each undecided line break.
        Returns for each text one letter per marker, in marker order: "S" for a space, "J" for a join.
        Returns None for each text of a request that gave no answer.
        """


@dataclass
class Proposal:
    """The result of a run that proposes line break decisions."""

    carried_over: int = 0
    """The line breaks that got the decision of another version of their document."""
    joins: int = 0
    """The line breaks that the decider joined."""
    spaces: int = 0
    """The line breaks that the decider decided as a space."""
    rejected_texts: int = 0
    """The texts that got no answer that fits their line breaks, also not when they were asked again."""
    conflicts: int = 0
    """The line breaks that got different answers in two texts. They stay undecided."""
    files: list[Path] = field(default_factory=list)
    """The decisions files that the run wrote."""


@dataclass(frozen=True)
class _Question:
    scope: str
    """The EDIFACT format of the condition, or NAMES or SECTION_NAMES."""
    condition_key: str
    marked_text: str
    line_breaks: list[LineBreak]


def _questions(line_breaks: LineBreakResolver) -> list[_Question]:
    """One question for each raw text that holds an undecided line break which no earlier question covers."""
    questions: list[_Question] = []
    covered: set[tuple[str, str, str]] = set()
    for (scope, condition_key), raw_texts in line_breaks.undecided.items():
        for raw_text in raw_texts:
            marked_text, undecided = line_breaks.mark_undecided(scope, condition_key, raw_text)
            names = {(scope, condition_key, line_break.name) for line_break in undecided}
            if names - covered:
                covered |= names
                questions.append(_Question(scope, condition_key, marked_text, undecided))
    return questions


def _is_valid(answer: str | None, question: _Question) -> bool:
    return answer is not None and len(answer) == len(question.line_breaks) and set(answer) <= {"S", "J"}


_Answers = dict[tuple[str, str, str], tuple[LineBreak, set[str]]]
"""A line break and the letters that the decider answered for it, by scope, condition key and name of the break."""


@dataclass(frozen=True)
class _Rejection:
    """A text whose answer did not fit its line breaks."""

    question: _Question
    letters: str | None
    """The answer. None if the request gave no answer."""


def _ask(decider: LineBreakDecider, batch: list[_Question], answers: _Answers) -> list[_Rejection]:
    """
    Asks the decider for the line breaks of one batch of texts and collects the answers that fit their text.
    Returns the texts whose answer did not fit.
    """
    letters_of_texts = decider.decide([question.marked_text for question in batch])
    if len(letters_of_texts) != len(batch):
        letters_of_texts = [None] * len(batch)
    rejections: list[_Rejection] = []
    for question, letters in zip(batch, letters_of_texts, strict=True):
        if letters is None or not _is_valid(letters.upper(), question):
            rejections.append(_Rejection(question, letters))
            continue
        for line_break, letter in zip(question.line_breaks, letters.upper(), strict=True):
            place = (question.scope, question.condition_key, line_break.name)
            answers.setdefault(place, (line_break, set()))[1].add(letter)
    return rejections


def _ask_again(
    decider: LineBreakDecider,
    rejections: list[_Rejection],
    answers: _Answers,
    rounds: int,
    on_batch: Callable[[], None] | None,
) -> list[_Rejection]:
    """
    Asks for each rejected text again in a request of its own, for at most ``rounds`` rounds.
    Stops after a round in which no answer fit.
    Stops also at a request that gave no answer: then the provider fails, and more requests do not help.
    Returns the texts that are still rejected.
    """
    for _ in range(rounds):
        if not rejections:
            break
        still_rejected: list[_Rejection] = []
        for position, rejection in enumerate(rejections):
            rejected_again = _ask(decider, [rejection.question], answers)
            still_rejected += rejected_again
            if on_batch is not None:
                on_batch()
            if rejected_again and rejected_again[0].letters is None:
                return still_rejected + rejections[position + 1 :]
        if len(still_rejected) == len(rejections):
            return still_rejected
        rejections = still_rejected
    return rejections


def _apply(answers: _Answers, decisions: LineBreakDecisions, proposal: Proposal) -> None:
    """Stores the answers as decisions. A line break with two different answers stays undecided."""
    for (scope, condition_key, _), (line_break, letters_of_break) in answers.items():
        if len(letters_of_break) > 1:
            proposal.conflicts += 1
            continue
        is_join = letters_of_break == {"J"}
        decisions.decide(scope, condition_key, line_break, "join" if is_join else "space")
        proposal.joins += is_join
        proposal.spaces += not is_join


def propose_decisions(
    line_breaks_of_document: dict[Path, LineBreakResolver],
    decider: LineBreakDecider,
    decisions_path: Path,
    *,
    batch_size: int = 10,
    retry_rounds: int = 3,
    on_batch: Callable[[], None] | None = None,
) -> Proposal:
    """
    Decides the undecided line breaks of each document and writes the decisions files.
    A line break gets the decision that another version of its document has for it in ``decisions_path``.
    The decider is asked for the line breaks that are left, ``batch_size`` texts per request.
    A text whose answer does not fit is asked again in a request of its own, for at most ``retry_rounds`` rounds.
    If a request raises an error or the user stops the run, the decisions file of the current document still
    gets the answers so far, so the next run asks only for the rest.
    The resolver of each document has read the whole document, see ``read_line_breaks_of_document``.
    A document without an undecided line break gets no file. ``on_batch`` is invoked after each request.
    """
    proposal = Proposal()
    for line_breaks in line_breaks_of_document.values():
        decisions = line_breaks.decisions
        if decisions is None or not line_breaks.count_undecided():
            continue
        proposal.carried_over += line_breaks.carry_over(load_decisions_of_other_versions(decisions, decisions_path))
        questions = _questions(line_breaks)
        answers: _Answers = {}
        try:
            rejections: list[_Rejection] = []
            for start in range(0, len(questions), batch_size):
                rejections += _ask(decider, questions[start : start + batch_size], answers)
                if on_batch is not None:
                    on_batch()
            for rejection in _ask_again(decider, rejections, answers, retry_rounds, on_batch):
                proposal.rejected_texts += 1
                logger.warning(
                    "The answer %r does not fit the text %r.", rejection.letters, rejection.question.marked_text
                )
        finally:
            _apply(answers, decisions, proposal)
            proposal.files.append(line_breaks.save_decisions(decisions_path))
    return proposal
