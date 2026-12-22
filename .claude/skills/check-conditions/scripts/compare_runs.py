"""Compare two scrape.py runs and classify every difference: compare_runs.py <before dir> <after dir> [v]

Use it after a change to the parser: a condition that is lost, new, or changed in an unexplained way is a new issue.
"""
import collections, difflib, json, re, sys
from pathlib import Path
old_dir, new_dir = Path(sys.argv[1]), Path(sys.argv[2])
verbose = len(sys.argv) > 3
nows = lambda s: re.sub(r"\s+", "", s)
HEADER = re.compile(r"Beschreibung|Prüfidentifikator|Kommunikation von")
grand = collections.Counter()
for old_file in sorted(old_dir.glob("FV*.json")):
    fv = old_file.stem
    old, new = json.loads(old_file.read_text(encoding="utf-8")), json.loads((new_dir / old_file.name).read_text(encoding="utf-8"))
    kinds, total, shown = collections.Counter(), 0, 0
    for fmt in sorted(set(old) | set(new)):
        o, n = old.get(fmt, {}), new.get(fmt, {})
        for key in sorted(set(o) | set(n)):
            total += 1
            a, b = o.get(key), n.get(key)
            if a == b:
                continue
            if b is None:
                kind = "LOST: no text after the fix"
            elif a is None:
                kind = "NEW: no text before the fix"
            elif nows(a) == nows(b):
                joins = []
                for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                    if tag != "equal":
                        joins.append((b[:j1].split(" ")[-1], b[j2:].split(" ")[0]) if tag == "insert" else ("?", "?"))
                kind = "space added after a hyphen" if any(l.endswith("-") or l == "?" for l, _ in joins) else "space added at a row break"
            elif HEADER.search(a) and not HEADER.search(b):
                kind = "table header removed"
            elif re.search(r"\[\d+\]", b) and b.startswith(a):
                kind = "text completed after a mention"
            elif re.search(r"\[\d+\]", b):
                kind = "OTHER, text now holds a number in brackets"
            elif len(b) < len(a):
                kind = "OTHER, text got shorter"
            else:
                kind = "OTHER"
            kinds[kind] += 1
            if verbose and (kind.startswith(("OTHER", "LOST", "NEW")) or kind == "space added after a hyphen") and shown < 40:
                shown += 1
                print(f"   {fv} {fmt} [{key}] {kind}\n      before: {str(a)[:260]!r}\n      after : {str(b)[:260]!r}")
    grand.update(kinds)
    print(f"{fv}: {total} conditions, {sum(kinds.values())} changed: " + (", ".join(f"{n} {k}" for k, n in kinds.most_common()) or "-"))
print("ALL:", dict(grand))
