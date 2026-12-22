# Judging a suspicious condition

A verdict says whether the text of kohlrahbi is the text of the document. It never improves the document.

## Evidence

Use these sources, in this order:

1. **The raw cells** in `capture.json` (`<FV>.<FORMAT>.docs[].cells`). Find the cells that define the number
   (`[n]` at the start of a line) and read every occurrence, with its line breaks. A condition usually occurs in
   many cells, and one clean occurrence settles the question.
2. **The same condition in the neighbouring format version**, if its characters are the same.
3. **The document itself**, read without kohlrahbi, when the two sources above disagree or are not enough.

Do not take a condition text from memory, and do not correct a text because the German reads better another way.
The documents contain typos; a typo that the document states is correct output.

## Verdicts

Write one row per judged condition to `verdicts.csv` with the columns
`format_version, format, condition_key, verdict, correct_text, reason`.

| Verdict | When | `correct_text` |
|---|---|---|
| `correct` | kohlrahbi's text equals the document's text | empty |
| `wrong_spacing` | the characters are right, a space is missing or stands inside a word or reference | the text with the spaces repaired |
| `wrong_content` | characters are missing, added or belong to another condition | the text of the document |
| `document_issue` | the document states it this way (typo, two wordings) | empty |
| `undecided` | the evidence does not settle it | empty |

Rules for `correct_text`:

- For `wrong_spacing`, change spaces only. After you remove all whitespace, `correct_text` and kohlrahbi's text
  must be equal. Check this before you write the row; a difference means the verdict is `wrong_content` or your
  correction is wrong.
- For `wrong_content`, copy the text from a cell and repair its line breaks. Name the cell in `reason`.
- A space belongs at a line break between two words. No space belongs inside a word
  ("Messlokationsänderu⏎ng"), inside a hyphenated compound ("Use-⏎Cases"), or inside an EDIFACT reference, an
  article number or a time ("A02:⏎E_0499", "1-03-⏎9-003", "0:⏎00"). A hyphen that stands for an omitted word
  part keeps its space ("Preis-⏎und Mengenangabe").

Prefer `undecided` to a guess. A wrong `correct_text` in the verdicts is worse than an open row, because the
verdicts are the reference for later runs.
