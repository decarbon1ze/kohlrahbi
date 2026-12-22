"""Score condition texts and line-break decisions against the labels.

usage: score.py <labels.json> [--conditions <capture.json | scrape json | kohlrahbi output dir>]... [--decisions <ask_model result>]...

--conditions  condition texts of the older format version. The score is the share of labelled texts that equal
              the text of the newer document. A capture.json holds the texts of the parser that made the capture;
              a scrape json (<FV>.json of scrape.py) or an output directory (<dir>/<FORMAT>/conditions.json)
              holds the texts of any other run.
--decisions   line-break decisions of a model (ask_model.py). The score counts right breaks, found joins and
              wrong joins. A text that the guard rejected counts with the default, a space at every break.
"""

import json
import re
import sys
from pathlib import Path

labels = json.load(open(sys.argv[1], encoding="utf-8"))
items, older = labels["items"], labels["older"]


def rules(b):
    """Two fixed rules as a baseline: a hyphenated compound, and a break inside an EDIFACT reference."""
    left, right = b["left"], b["right"]
    if left.endswith("-") and right[:1].isupper():
        return "J"
    if re.search(r"[A-Z0-9][+:/]$", left) and re.match(r"[A-Z0-9]", right):
        return "J"
    return "S"


def load_conditions(path):
    p = Path(path)
    if p.is_dir():
        return {
            f.parent.name: {c["condition_key"]: c["condition_text"] for c in json.loads(f.read_text(encoding="utf-8"))}
            for f in p.glob("*/conditions.json")
        }
    data = json.loads(p.read_text(encoding="utf-8"))
    if older in data:  # a capture.json
        return {fmt: d["kohlrahbi"] for fmt, d in data[older].items()}
    return data


def score_conditions(name, conditions):
    equal, wrong = 0, []
    for it in items:
        text = conditions.get(it["format"], {}).get(it["key"])
        if text == it["truth_text"]:
            equal += 1
        else:
            wrong.append(f"{it['format']}[{it['key']}]")
    print(f"{name}: {equal}/{len(items)} labelled texts equal the {labels['newer']} text ({100 * equal / len(items):.1f}%)")
    print("   different:", ", ".join(wrong[:40]) + (" …" if len(wrong) > 40 else ""))


def score_decisions(name, decide, extra=""):
    tp = fp = fn = tn = texts_ok = 0
    wrong = []
    for n, it in enumerate(items):
        ok = True
        for k, b in enumerate(it["breaks"]):
            d, t = decide(n, k, b), ("J" if b["truth"] == "join" else "S")
            tp += d == "J" and t == "J"
            fp += d == "J" and t == "S"
            fn += d == "S" and t == "J"
            tn += d == "S" and t == "S"
            if d != t:
                ok = False
                wrong.append(f"{it['format']}[{it['key']}] want {t}: {b['left'][-16:]}|{b['right'][:14]}")
        texts_ok += ok
    total = tp + fp + fn + tn
    print(
        f"{name}: breaks right {tp + tn}/{total} ({100 * (tp + tn) / total:.1f}%), joins found {tp}/{tp + fn}, "
        f"wrong joins {fp}, texts fully right {texts_ok}/{len(items)} ({100 * texts_ok / len(items):.1f}%) {extra}"
    )
    return wrong


args = sys.argv[2:]
score_decisions("baseline, a space at every break", lambda n, k, b: "S")
score_decisions("baseline, two fixed rules", lambda n, k, b: rules(b))
for flag, path in zip(args[::2], args[1::2]):
    if flag == "--conditions":
        score_conditions(f"conditions {path}", load_conditions(path))
    elif flag == "--decisions":
        r = json.load(open(path, encoding="utf-8"))
        dec = r["decisions"]
        extra = f"| {r['calls']} calls, {r['seconds']:.0f} s, {r['invalid_texts']} texts rejected by the guard"
        wrong = score_decisions(f"model {r['model']}", lambda n, k, b: dec.get(f"t{n}", "S" * 999)[k], extra)
        print("   errors:", "; ".join(wrong[:20]))
    else:
        raise SystemExit(f"unknown argument {flag}")
