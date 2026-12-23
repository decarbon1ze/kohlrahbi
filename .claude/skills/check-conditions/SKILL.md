---
name: check-conditions
description: Measure how correct the condition texts are that kohlrahbi extracts from the AHB documents (conditions.json), and find the wrong ones. Use this skill whenever someone asks whether the conditions are correct, wants to check or review conditions, changes the condition parser (ahbcondtions.py) or adds an AI step to it and needs to know if the change helps or causes new issues, compares two parser versions or two models, or sees a condition text that looks cut off, glued, split or mixed with another condition. Trigger phrases include 'check the conditions', 'are the conditions correct', 'did the fix break anything', 'measure the condition parser', 'score the model', 'fishy conditions', 'Bedingungen prüfen'.
---

# Check conditions

Measure the condition texts of kohlrahbi against the AHB documents, list the suspicious ones with the reason, and
judge the ones that no script can decide.

The scripts give numbers that you can compare between two parser versions or two models. Your own judgement is
only for the suspects that have no label, and it goes into a file that a person can review.

## What makes a condition text wrong

kohlrahbi reads the conditions from the last column of the AHB tables. Four things go wrong there:

- **A text mentions another condition** ("… bei der die Bedingungen [266] ∧ [479] an der Segmentgruppe …"). A parser
  that starts a condition at every `[n]` cuts the text and can replace the text of the mentioned condition.
- **A text continues in the next table row**, because the document splits a row at a page break.
- **A table header row** reaches the conditions.
- **A line break of a narrow cell stands inside a word or a reference** ("Messlokationsänderu⏎ng", "A02:⏎E_0499").
  The parser cannot know whether a space belongs there. This is the part that needs a dictionary or a model.

The documents also have typos and state some conditions with two wordings. Those are document issues: report them,
do not count them against the parser.

## Setup

- `capture.py`, `scrape.py` and `ask_model.py` import kohlrahbi. Run them with the Python of the repository
  (`.venv/bin/python`) and `PYTHONPATH=src`, so that they test the working tree. To test another version, export
  it (`git archive <ref> src | tar -x -C <dir>`) and point `PYTHONPATH` at it.
- `ask_model.py` also needs the Pydantic AI package of the provider of the model, e.g.
  `uv pip install "pydantic-ai-slim[claude-agent]"` for a Claude subscription.
- The other scripts need only the standard library.
- Pass the mirror (`edi_energy_mirror`, with `edi_energy_de/FVxxxx/*.docx`) as an absolute path.
- Write all outputs to a work directory outside the repository.

## Workflow

Do the steps in this order. Steps 1 to 3 give the suspects, step 4 gives the score, step 5 checks a change.

### 1. Capture the parser input and output

```bash
PYTHONPATH=src .venv/bin/python .claude/skills/check-conditions/scripts/capture.py <mirror> <work>/capture.json FV2604 FV2610
```

The capture holds, for each format, the raw text of every conditions cell in document order and the conditions
that the parser derives from them. Capture two neighbouring format versions: step 4 needs both.

### 2. List the suspicious conditions

```bash
python .claude/skills/check-conditions/scripts/findings.py <work>/capture.json <kohlrahbi output dir> \
    src/kohlrahbi/conditions/allgemeine_festlegungen.py <work>/findings.csv [<work>/after.json]
```

The script reads the raw cells again on its own and compares. Each row of the CSV has the category, the reason,
the text of kohlrahbi, the expected text and the evidence. With the optional last argument (the conditions of a
changed parser, `{format version: {format: {key: text}}}`) it also states whether the change solves the row.
The kohlrahbi output directory (`<dir>/<FV>/<FORMAT>/flatahb/*.json`) is only needed to find conditions that an
AHB expression uses but that have no text; pass an empty directory if there is none.

| Category | Meaning | Whose defect |
|---|---|---|
| `replaced_by_fragment` | the text is the rest of another condition that mentions this number | parser |
| `cut_off_at_mention` | the text ends where it mentions another condition | parser |
| `glued_words_at_row_break` | no space where the text continues in the next row | parser |
| `damaged_wording_won` | of several occurrences the parser keeps the one with a split word | parser |
| `word_split_by_line_break`, `reference_split_by_line_break` | a space inside a word or reference | document layout |
| `spacing_differs_between_versions` | same characters, different spaces in the other format version | one of the two |
| `several_wordings_in_document`, `typo_in_document` | the document itself is inconsistent | document |
| `no_definition_in_document`, `missing_in_kohlrahbi`, `used_but_undefined` | a condition without source or without text | parser |

### 3. Judge the suspects that have no label

Judge every row whose category is not a document issue and for which step 4 gives no label. Read
`references/judging.md` first: it states what counts as evidence and which verdicts exist. Write the verdicts to
`<work>/verdicts.csv`.

### 4. Score against the newer layout

The documents of the newer layout have no hard line breaks. Where a condition has the same characters in both
format versions, the newer text tells for every line break of the older text whether a space belongs there.

```bash
python .claude/skills/check-conditions/scripts/labels.py <work>/capture.json <work>/labels.json
python .claude/skills/check-conditions/scripts/score.py <work>/labels.json --conditions <work>/capture.json
```

`score.py` prints two baselines (a space at every break, and two fixed rules) and, for each `--conditions`
source, the share of labelled texts that equal the newer text. This share is the main number: compare it before
and after a change.

To measure a model on the same labels, let it decide the breaks and score its answer:

```bash
PYTHONPATH=src .venv/bin/python .claude/skills/check-conditions/scripts/ask_model.py <work>/labels.json claude-agent:claude-opus-5-5 <work>/model.json
python .claude/skills/check-conditions/scripts/score.py <work>/labels.json --decisions <work>/model.json
```

`ask_model.py` asks the model the way `kohlrahbi linebreaks decide` does: the same Pydantic AI decider, the same
instructions and 10 texts per request (a fourth argument sets another number). The model is any Pydantic AI
model; `claude-agent:<model>` uses the Claude subscription of the user. The model returns only one letter per
break, space or join, so it cannot change a character of a condition; an answer that does not fit the breaks is
not used.
Watch two numbers: the joins found, and the wrong joins. A wrong join damages a text that was right before.

### 5. Check a change for new issues

```bash
PYTHONPATH=<before>/src .venv/bin/python .claude/skills/check-conditions/scripts/scrape.py <mirror> <work>/before FV2504 FV2510 FV2604 FV2610
PYTHONPATH=src          .venv/bin/python .claude/skills/check-conditions/scripts/scrape.py <mirror> <work>/after  FV2504 FV2510 FV2604 FV2610
python .claude/skills/check-conditions/scripts/compare_runs.py <work>/before <work>/after v
```

Run it over more format versions than the one you fixed: older documents have other layouts. `compare_runs.py`
classifies every changed condition. A condition that is lost or new, and every change of the kind `OTHER`, needs
a look. Also examine each place where a space was added: a row break inside a word makes a new wrong space.

### 6. Report

State these facts, each with its number:

1. The share of labelled texts that equal the newer text, before and after.
2. The findings per category, and how many the change solves.
3. The conditions that the change makes worse, each with the text before and after.
4. The verdicts of step 3, with the count of rows that you could not decide.
5. What you did not check (format versions, formats without a newer counterpart).

`references/baseline.md` holds the numbers of a known state to compare with.

## Limits

- The labels cover only formats whose older and newer documents differ and whose texts have the same characters.
  A format with one document for both versions has no labels.
- The script that finds suspects and the parser can share a wrong assumption. For a second opinion that does not
  read the tables with python-docx, compare with the text of the document itself, for example with the
  `bdew-specs` skill of the mako repository.
- The label of a break is wrong where the newer document itself has an error. Check a surprising label in the
  document before you count it.
