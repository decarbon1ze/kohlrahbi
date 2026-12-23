"""Build a labelled set of line-break decisions: labels.py <capture.json> <out.json> [<older FV> <newer FV>]

A condition text of an old-layout AHB document (FV2604) holds hard line breaks and row breaks. The parser cannot
know whether a break stands between two words ("space") or inside a word or reference ("join").
The same condition in the new-layout document of the next format version (FV2610) has no hard line breaks.
Where both texts have the same characters, the FV2610 text gives the label of every break of the FV2604 text.
"""

import collections
import json
import re
import sys

cap = json.load(open(sys.argv[1], encoding="utf-8"))
TOKEN = re.compile(r"\[(\d+)\]")
ROWBREAK = "\x00"
OPERATORS = "∧∨⊻"


def nows(text):
    return re.sub(r"[\s\x00]+", "", text)


def is_mention(cell, m, last):
    before, after = cell[: m.start()], cell[m.end() :]
    previous, following = before.rstrip(" \t\n(")[-1:], after.lstrip(" \t\n)")[:1]
    if (previous and previous in OPERATORS) or (following and following in OPERATORS):
        return True
    line = before.split("\n")[-1]
    if not line.strip():
        return False
    return bool(re.search(r"Bedingung(en)?\s*$", line)) or (last is not None and int(m.group(1)) <= last)


def reference(cells):
    entries, carried = [], None
    for cell in cells:
        toks = list(TOKEN.finditer(cell))
        last = None if (toks and cell[: toks[0].start()].strip() == "") else carried
        defs = []
        for m in toks:
            if not is_mention(cell, m, last):
                defs.append(m)
                last = int(m.group(1))
        head = cell[: defs[0].start()] if defs else cell
        if head.strip() and entries:
            entries[-1][1] += ROWBREAK + head
        for i, m in enumerate(defs):
            end = defs[i + 1].start() if i + 1 < len(defs) else len(cell)
            entries.append([m.group(1), cell[m.end() : end]])
        if defs:
            carried = int(defs[-1].group(1))
    return entries


def gaps(raw):
    """content index -> the whitespace between the content characters index-1 and index"""
    result, index, gap = {}, 0, ""
    for ch in raw.strip():
        if ch.isspace() or ch == ROWBREAK:
            gap += ch
        else:
            if gap:
                result[index] = gap
                gap = ""
            index += 1
    return result


def raws_by_key(fv, fmt):
    found = collections.defaultdict(collections.Counter)
    for doc in cap[fv][fmt]["docs"]:
        for key, raw in reference(doc["cells"]):
            found[key][raw] += 1
    return found


old_fv, new_fv = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else sorted(cap)[-2:]
items, stats = [], collections.Counter()
for fmt in sorted(set(cap[old_fv]) & set(cap[new_fv])):
    if [d["file"] for d in cap[old_fv][fmt]["docs"]] == [d["file"] for d in cap[new_fv][fmt]["docs"]]:
        stats["formats skipped: same document in both versions"] += 1
        continue
    old_raws, new_raws = raws_by_key(old_fv, fmt), raws_by_key(new_fv, fmt)
    for key, raws in old_raws.items():
        new_by_content = {nows(r): r for r in new_raws.get(key, {})}
        seen = set()
        for raw in raws:
            if ("\n" not in raw.strip() and ROWBREAK not in raw) or raw.strip() in seen:
                continue
            seen.add(raw.strip())
            truth_raw = new_by_content.get(nows(raw))
            if truth_raw is None:
                stats["texts without a counterpart with the same characters"] += 1
                continue
            truth_gaps, content = gaps(truth_raw), nows(raw)
            breaks = []
            for index, gap in sorted(gaps(raw).items()):
                if "\n" not in gap and ROWBREAK not in gap:
                    continue
                truth_gap = truth_gaps.get(index, "")
                if "\n" in truth_gap or ROWBREAK in truth_gap:
                    stats["breaks without a label: the newer text breaks there too"] += 1
                    continue
                breaks.append(
                    {
                        "index": index,
                        "kind": "row" if ROWBREAK in gap else "line",
                        "truth": "space" if truth_gap else "join",
                        "left": content[max(0, index - 30) : index],
                        "right": content[index : index + 30],
                    }
                )
            if breaks:
                items.append({"format": fmt, "key": key, "raw": raw.strip(), "truth_text": " ".join(truth_raw.split()), "breaks": breaks})

n = collections.Counter(b["truth"] for it in items for b in it["breaks"])
kinds = collections.Counter((b["kind"], b["truth"]) for it in items for b in it["breaks"])
json.dump({"older": old_fv, "newer": new_fv, "items": items}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
print(len(items), "condition texts with labelled breaks;", dict(n))
print("by kind:", {f"{k}/{t}": v for (k, t), v in sorted(kinds.items())})
print(dict(stats))
print("formats:", dict(collections.Counter(it["format"] for it in items)))
for it in [i for i in items if any(b["truth"] == "join" for b in i["breaks"])][:6]:
    b = next(b for b in it["breaks"] if b["truth"] == "join")
    print(f"  join example {it['format']} [{it['key']}]: …{b['left'][-18:]}|{b['right'][:18]}…")
