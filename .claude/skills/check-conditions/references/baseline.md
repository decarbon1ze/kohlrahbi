# Reference values

The values hold for the format versions FV2604 and FV2610 of the mirror with the document versions of
October 2026. Labels: 499 condition texts of IFTSTA, INVOIC, ORDCHG, QUOTES and REQOTE with 1,499 line breaks,
of which 48 are joins.

## Condition texts

| Parser | Labelled texts equal to the FV2610 text |
|---|---|
| upstream `main` at a907e3c (splits at every `[n]`, joins cells without a space) | 435 of 499 (87.2 %) |
| with mentions, row breaks and header rows handled | 450 of 499 (90.2 %) |
| the same, with line break decisions that Claude Haiku 5.5 proposed and nobody reviewed | 493 of 499 (98.8 %) |

Without decisions, the texts that still differ have a line break inside a word or a reference.
The prompt of the model got two examples after a first run on these documents, so the last value is not from unseen data.

## Line-break decisions

| Decider | Breaks right | Joins found | Wrong joins | Texts fully right |
|---|---|---|---|---|
| a space at every break | 1,451 of 1,499 | 0 of 48 | 0 | 457 of 499 (91.6 %) |
| two fixed rules (hyphen before a capital, break inside a reference) | 1,474 | 25 | 2 | 476 (95.4 %) |
| Claude Haiku 5.5, 40 texts per call | 1,494 | 46 | 3 | 494 (99.0 %) |
| Claude Sonnet 5.5, 40 texts per call | 1,493 | 45 | 3 | 495 (99.2 %) |

The Sonnet run returned an answer with the wrong number of decisions for 27 texts; those texts count with the
default.

Both model rows come from an earlier `ask_model.py` that asked the local Claude CLI with its own copy of the
instructions. The script now asks through the Pydantic AI decider of kohlrahbi, with 10 texts per request.

## Findings

FV2604 and FV2610 together have 4,653 conditions and 121 findings. The parser with mentions, row breaks and
header rows handled solves 40 of them: 2 `replaced_by_fragment`, 12 `cut_off_at_mention` and 26
`glued_words_at_row_break`.
