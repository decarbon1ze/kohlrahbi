"""Find suspicious condition texts in kohlrahbi's output.

usage: findings.py <capture.json> <flatahb output dir> <allgemeine_festlegungen.py> <out.csv> [<fixed.json>]

The reference is an independent reading of the raw conditions cells. A number in square brackets opens a
definition unless it is a mention: an operand of an expression ("[266] ∧ [479]"), or a number inside a line
that follows the word "Bedingung(en)" or breaks the ascending order of its cell. The text of a cell that starts
without a number continues the last definition of the cell before it.

With <fixed.json> ({format version: {format: {key: text}}}, the conditions of the fixed kohlrahbi), the CSV
also states for each finding whether the fix solves it.
"""

import ast
import collections
import csv
import glob
import json
import re
import sys

cap = json.load(open(sys.argv[1], encoding="utf-8"))
flat_dir, hard_path, out_path = sys.argv[2], sys.argv[3], sys.argv[4]
fixed = json.load(open(sys.argv[5], encoding="utf-8")) if len(sys.argv) > 5 else None
HARD = next(
    ast.literal_eval(n.value) for n in ast.parse(open(hard_path, encoding="utf-8").read()).body if isinstance(n, ast.Assign)
)

TOKEN = re.compile(r"\[(\d+)\]")
ROWBREAK = "\x00"  # marks the border between two table rows inside one condition text
LETTERS = "A-Za-zÄÖÜäöüß"
OPERATORS = "∧∨⊻"


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def nows(text):
    return re.sub(r"\s+", "", text)


def is_mention(cell, m, last):
    before, after = cell[: m.start()], cell[m.end() :]
    previous, following = before.rstrip(" \t\n(")[-1:], after.lstrip(" \t\n)")[:1]
    if (previous and previous in OPERATORS) or (following and following in OPERATORS):
        return True  # an operand of an expression
    line = before.split("\n")[-1]
    if not line.strip():
        return False  # at the start of a line: a definition
    return bool(re.search(r"Bedingung(en)?\s*$", line)) or (last is not None and int(m.group(1)) <= last)


def reference(cells):
    """[(key, raw text)] in document order; the raw text keeps line breaks and ROWBREAK markers."""
    entries, carried = [], None
    for cell in cells:
        toks = list(TOKEN.finditer(cell))
        starts_with_token = bool(toks) and cell[: toks[0].start()].strip() == ""
        last = None if starts_with_token else carried
        defs = []
        for m in toks:
            if not is_mention(cell, m, last):
                defs.append(m)
                last = int(m.group(1))
        head = cell[: defs[0].start()] if defs else cell
        if head.strip() and entries:
            # after a hyphen the continuation belongs to the same word ("Messprodukt-" + "Position-Codes")
            entries[-1][1] += head if entries[-1][1].rstrip().endswith("-") else ROWBREAK + head
        for i, m in enumerate(defs):
            end = defs[i + 1].start() if i + 1 < len(defs) else len(cell)
            entries.append([m.group(1), cell[m.end() : end]])
        if defs:
            carried = int(defs[-1].group(1))
    return entries


# vocabulary: words that stand inside a line, so that no line break or row break can have cut them
vocab = collections.Counter()
for fmts in cap.values():
    for data in fmts.values():
        for doc in data["docs"]:
            for cell in doc["cells"]:
                for text_line in cell.split("\n"):
                    vocab.update(re.findall(rf"[{LETTERS}]{{2,}}", text_line)[1:-1])


def split_words(raw):
    """Words that a line break or a row break cuts in two: [(first part, second part, reason)]."""
    hits = []
    for m in re.finditer(rf"([{LETTERS}]+)[ \t]*[\n{ROWBREAK}][ \t]*([a-zäöüß]+)", raw):
        a, b = m.group(1), m.group(2)
        line = raw[: m.end(1)].replace(ROWBREAK, "\n").split("\n")[-1].strip()
        if vocab[a + b] and (not vocab[a] or not vocab[b]) and vocab[a + b] >= max(vocab[a], vocab[b]):
            hits.append((a, b, "the joined word occurs unbroken elsewhere"))
        elif len(a) >= 14 and " " not in line and not vocab[b] and len(b) <= 3:
            hits.append((a, b, "a long fragment alone on its line, then a short rest"))
    for m in re.finditer(rf"([{LETTERS}]+-)[ \t]*[\n{ROWBREAK}][ \t]*([A-ZÄÖÜ][{LETTERS}]+)", raw):
        hits.append((m.group(1), m.group(2), "a hyphenated compound broken after its hyphen"))
    return hits


def split_references(raw):
    """EDIFACT references or numbers that a line break cuts after a '+' or ':' ("A02:⏎E_0499", "0:⏎00")."""
    pattern = rf"(?<![{LETTERS}])([A-Z0-9+:?_]*[A-Z0-9][+:])[ \t]*[\n{ROWBREAK}][ \t]*([A-Z0-9][\w?+:]*)"
    return sorted({(m.group(1), m.group(2)) for m in re.finditer(pattern, raw)})


def referenced_keys(fv, fmt):
    keys = collections.Counter()
    for path in glob.glob(f"{flat_dir}/{fv}/{fmt}/flatahb/*.json"):
        for line in json.load(open(path, encoding="utf-8"))["lines"]:
            keys.update(TOKEN.findall(line.get("ahb_expression") or ""))
    return keys


rows = []


def add(fv, fmt, key, category, why, kohl, expected, evidence=""):
    rows.append(
        dict(
            format_version=fv,
            format=fmt,
            condition_key=key,
            category=category,
            why=why,
            kohlrahbi_text=kohl or "",
            expected_text=expected or "",
            evidence=evidence,
        )
    )


for fv, fmts in cap.items():
    for fmt, data in fmts.items():
        kohl = data["kohlrahbi"]
        raw_occurrences = collections.defaultdict(collections.Counter)
        for doc in data["docs"]:
            for key, raw in reference(doc["cells"]):
                raw_occurrences[key][raw] += 1
            for text in doc["package_texts"]:
                for key, raw in reference([text]):
                    raw_occurrences[key][raw] += 1
        wordings_of, expected = {}, {}
        for key, raws in raw_occurrences.items():
            wordings = collections.Counter()
            for raw, n in raws.items():
                wordings[squash(raw.replace(ROWBREAK, " "))] += n
            wordings_of[key] = wordings
            expected[key] = max(wordings, key=lambda w: (wordings[w], len(w)))
        for key in sorted(set(kohl) | set(expected), key=lambda k: (not k.isdigit(), int(k) if k.isdigit() else 0)):
            if not key.isdigit():
                continue
            k_text, e_text = kohl.get(key), expected.get(key)
            if e_text is None:
                if key in HARD and squash(HARD[key]) == squash(k_text):
                    continue  # a fixed text of the Allgemeine Festlegungen that kohlrahbi adds to every format
                add(fv, fmt, key, "no_definition_in_document", "kohlrahbi has a text, but no cell defines this number", k_text, "")
                continue
            raws, wordings = raw_occurrences[key], wordings_of[key]
            if k_text is None:
                add(fv, fmt, key, "missing_in_kohlrahbi", "a cell defines this number, but kohlrahbi has no text", "", e_text)
            elif k_text != e_text:
                if nows(k_text) == nows(e_text) and len(k_text) > len(e_text):
                    broken = [w for w in k_text.split() if w not in e_text.split()]
                    add(
                        fv, fmt, key, "damaged_wording_won",
                        "one occurrence in the document has a word split by a line break; kohlrahbi keeps the longest"
                        " wording, and the extra space makes the damaged one the longest",
                        k_text, e_text, "split: " + " ".join(broken) + " | " + " | ".join(f"{n}x {w}" for w, n in wordings.most_common()),
                    )
                elif nows(k_text) == nows(e_text):
                    glued = [w for w in k_text.split() if w not in e_text.split()]
                    add(
                        fv, fmt, key, "glued_words_at_row_break",
                        "the text continues in the next table row; kohlrahbi joins the two parts without a space",
                        k_text, e_text, "glued: " + ", ".join(glued),
                    )
                elif e_text.startswith(k_text):
                    add(
                        fv, fmt, key, "cut_off_at_mention",
                        "the text mentions another condition; kohlrahbi ends the text at that number",
                        k_text, e_text, "lost: " + e_text[len(k_text) :].strip(),
                    )
                elif nows(k_text) in {nows(w) for w in wordings}:
                    add(
                        fv, fmt, key, "rarer_wording_won",
                        "the document states several wordings; kohlrahbi keeps the longest, not the most frequent",
                        k_text, e_text, " | ".join(f"{n}x {w}" for w, n in wordings.most_common()),
                    )
                else:
                    source = [k for k, e in expected.items() if k != key and nows(k_text) in nows(e)]
                    add(
                        fv, fmt, key, "replaced_by_fragment",
                        "kohlrahbi's text is no wording of this condition; it is the rest of another condition that"
                        " mentions this number, and it wins because it is longer than the real text"
                        if source
                        else "kohlrahbi's text matches no wording of this condition in the document",
                        k_text, e_text, ("fragment of [" + "], [".join(source) + "]") if source else "",
                    )
            # findings that hold whatever kohlrahbi does with mentions and row breaks
            contents = collections.Counter()
            for w, n in wordings.items():
                contents[nows(w)] += n
            if len(contents) > 1:
                add(
                    fv, fmt, key, "several_wordings_in_document",
                    "the document states this condition with different contents; kohlrahbi keeps the longest wording",
                    k_text, e_text, " | ".join(f"{n}x {w}" for w, n in wordings.most_common()),
                )
            best_raw = max((r for r in raws if squash(r.replace(ROWBREAK, " ")) == e_text), key=lambda r: raws[r])
            cuts = split_words(best_raw)
            if cuts:
                joined = e_text
                for a, b, _ in cuts:
                    joined = joined.replace(f"{a} {b}", a + b)
                add(
                    fv, fmt, key, "word_split_by_line_break",
                    "the document breaks a word at a line end or row end; the text has a space inside the word",
                    k_text, joined, "split: " + ", ".join(sorted({f"{a}|{b} ({why})" for a, b, why in cuts})),
                )
            refs = split_references(best_raw)
            if refs:
                joined = e_text
                for a, b in refs:
                    joined = joined.replace(f"{a} {b}", a + b)
                add(
                    fv, fmt, key, "reference_split_by_line_break",
                    "the document breaks an EDIFACT reference or a number at a line end; the text has a space inside it",
                    k_text, joined, "split: " + ", ".join(f"{a}|{b}" for a, b in refs),
                )
            odd = sorted({f"U+{ord(c):04X}" for c in (k_text or "") if ord(c) < 32 or c in "­​‌‍﻿ "})
            if odd:
                add(fv, fmt, key, "odd_characters", "the text holds control or invisible characters", k_text, e_text, ", ".join(odd))
            shape = []
            if e_text.count("(") != e_text.count(")"):
                shape.append("unbalanced parentheses")
            if (e_text.count('"') + e_text.count("„") + e_text.count("“") + e_text.count("”")) % 2:
                shape.append("unbalanced quotation marks")
            if len(e_text) < 8:
                shape.append("very short text")
            if re.search(r"(^|\s)(und|oder|der|die|das|dem|den|des|in|im|von|bei|für|,)$", e_text):
                shape.append("ends with a dangling word")
            if shape:
                add(
                    fv, fmt, key, "typo_in_document",
                    "; ".join(shape) + ": the document itself states the text this way, and kohlrahbi copies it",
                    k_text, e_text,
                )
        used = referenced_keys(fv, fmt)
        for key in sorted((k for k in used if k not in kohl), key=int):
            add(
                fv, fmt, key, "used_but_undefined",
                "an AHB expression uses this number, but kohlrahbi has no text for it",
                "", expected.get(key, ""), f"used in {used[key]} line(s) of the flat AHBs",
            )

# the same condition in both format versions: same characters, different spaces
flagged = {(r["format_version"], r["format"], r["condition_key"]) for r in rows}
versions = sorted(cap)
if len(versions) == 2:
    old, new = versions
    for fmt in sorted(set(cap[old]) & set(cap[new])):
        for key in sorted(set(cap[old][fmt]["kohlrahbi"]) & set(cap[new][fmt]["kohlrahbi"])):
            a, b = cap[old][fmt]["kohlrahbi"][key], cap[new][fmt]["kohlrahbi"][key]
            if not key.isdigit() or a == b or nows(a) != nows(b):
                continue
            if (old, fmt, key) in flagged or (new, fmt, key) in flagged:
                continue  # a finding above explains the difference
            for fv, mine, other, other_fv in ((old, a, b, new), (new, b, a, old)):
                diff = [w for w in mine.split() if w not in other.split()]
                add(
                    fv, fmt, key, "spacing_differs_between_versions",
                    f"the text has the same characters as in {other_fv} but different spaces, so one of the two is damaged",
                    mine, other, "differs: " + ", ".join(diff[:8]),
                )

# numbers in brackets that the parser does not see as a condition number
loose = collections.Counter()
for fv, fmts in cap.items():
    for fmt, data in fmts.items():
        for doc in data["docs"]:
            for cell in doc["cells"] + doc["package_texts"]:
                for m in re.finditer(r"\[\s*\d+\s*[A-Za-z]*\s*\]|\[UB\d+\]", cell):
                    if not TOKEN.fullmatch(m.group(0)):
                        loose[(fv, fmt, m.group(0))] += 1
print("bracket tokens that are no plain condition number:", dict(loose))

cols = ["format_version", "format", "condition_key", "category", "why", "kohlrahbi_text", "expected_text", "evidence"]
if fixed is not None:
    cols += ["text_after_fix", "solved_by_fix"]
    for r in rows:
        after = fixed.get(r["format_version"], {}).get(r["format"], {}).get(r["condition_key"], "")
        r["text_after_fix"] = after
        if r["category"] in ("typo_in_document", "several_wordings_in_document"):
            r["solved_by_fix"] = "no (the document states it this way)"
        elif after == r["expected_text"]:
            r["solved_by_fix"] = "yes"
        elif after == r["kohlrahbi_text"]:
            r["solved_by_fix"] = "no (unchanged)"
        else:
            r["solved_by_fix"] = "partly (changed, but not the expected text)"

with open(out_path, "w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=cols)
    writer.writeheader()
    writer.writerows(rows)
print(len(rows), "rows ->", out_path)
summary = collections.Counter((r["category"], r["format_version"], r.get("solved_by_fix", "")) for r in rows)
for (cat, fv, solved), n in sorted(summary.items()):
    print(f"  {cat:34} {fv}  {n:3}  {solved}")
