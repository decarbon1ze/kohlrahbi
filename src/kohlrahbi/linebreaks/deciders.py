"""
The model that proposes line break decisions.

``PydanticAiDecider`` asks a model of Pydantic AI. The name of the model selects the provider:

- ``claude-agent:<model>`` uses the Claude subscription of the user through their Claude Code login,
  e.g. ``claude-agent:claude-opus-5-5``. It needs no API key.
- every other provider needs its credentials, e.g. ``anthropic:claude-opus-5-5``, ``openai:gpt-5`` or
  ``ollama:llama3.3``.

Each one needs the extra ``kohlrahbi[ai]`` and the package of the provider
(e.g. ``pydantic-ai-slim[claude-agent]``; ``pydantic-ai`` holds all of them).
"""

import importlib
import re

from pydantic import BaseModel

from kohlrahbi.logger import logger

INSTRUCTIONS = """You repair line breaks in German texts from BDEW application handbooks (AHB) for EDIFACT
market communication. The texts come from narrow table cells of a Word document: texts of conditions, and
names of segments, data elements and codes.
Each marker ⟦n⟧ stands for a line break of the cell.
For each marker decide what belongs there in running text:
- "S": a space. The break stands between two words or tokens. This is the usual case.
- "J": nothing (join). The break stands inside one word, inside a hyphenated compound,
  or inside one EDIFACT reference, code or number.
Answer "J" only if you are sure that both sides are parts of one token. A wrong join damages a correct text,
so answer "S" if you are in doubt.

Examples:
- "in der⟦1⟧Rolle LF" -> S
- "Rechnungs⟦1⟧nummer" -> J (one word)
- "Use-⟦1⟧Cases" -> J (hyphenated compound)
- "Preis-⟦1⟧und Mengenangabe" -> S (the hyphen stands for an omitted word part)
- "STS+Z37+Z32+A01:⟦1⟧E_0501" -> J (one reference)
- "DTM+137⟦1⟧(Nachrichtendatum)" -> S
- "in diesem AJT⟦1⟧DE1082 = E_0264" -> S (a segment and a data element are two tokens)
- "RFF+Z13⟦1⟧nicht vorhanden" -> S (a reference and a word are two tokens)
- "Versionsnummer der zugrundeliegenden BDEW-⟦1⟧Nachrichtenbeschrei⟦2⟧bung" -> JJ (a compound, then one word)
- "GPKE /⟦1⟧Bearbeitungsstandsmeldun⟦2⟧g" -> SJ (the letter ends the word)
- "Multimodaler⟦1⟧Statusbericht" -> S
- "Datum/⟦1⟧Uhrzeit/Zeitspanne" -> J (the slash joins the alternatives of one name)
- "Steuernummer,⟦1⟧Umsatzsteuernummer" -> S
"""

_LIST_ANSWER = """
Each text states the number of its markers.
Return one string for each text, in the order of the texts.
Each string has exactly one letter per marker of its text, in marker order.
"""


_MARKER = re.compile(r"⟦\d+⟧")


def _numbered(marked_texts: list[str]) -> str:
    """The texts, each with its number and the number of its markers, e.g. "t1 (2 markers): a⟦1⟧b⟦2⟧c"."""
    lines = []
    for number, text in enumerate(marked_texts, start=1):
        markers = len(_MARKER.findall(text))
        lines.append(f"t{number} ({markers} marker{'s' if markers != 1 else ''}): {text}")
    return "\nTexts:\n" + "\n".join(lines)


class _Answers(BaseModel):
    decisions: list[str]


class PydanticAiDecider:  # pylint: disable=too-few-public-methods
    """Asks a model of Pydantic AI. The name selects the provider, e.g. ``claude-agent:claude-opus-5-5``."""

    def __init__(self, model: str) -> None:
        try:
            agent_class = importlib.import_module("pydantic_ai").Agent  # an optional dependency
        except ImportError as import_error:
            raise ImportError(
                f"The model '{model}' needs Pydantic AI. Install the extra 'kohlrahbi[ai]' and the package of the "
                "provider, e.g. 'pydantic-ai-slim[claude-agent]'."
            ) from import_error
        self._agent = agent_class(model, output_type=_Answers, instructions=INSTRUCTIONS + _LIST_ANSWER)

    def decide(self, marked_texts: list[str]) -> list[str | None]:
        """
        Returns the letters for each text, or None for each text if the request failed or the count of the
        answers is wrong.
        """
        try:
            decisions = self._agent.run_sync(_numbered(marked_texts)).output.decisions
        except Exception as error:  # pylint: disable=broad-exception-caught
            # Each provider raises its own errors. One failed request must not end the run.
            logger.warning("The model gave no answer: %s", error)
            return [None] * len(marked_texts)
        if len(decisions) != len(marked_texts):
            return [None] * len(marked_texts)
        return list(decisions)
