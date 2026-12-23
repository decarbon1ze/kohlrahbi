"""Ask a model for the line-break decisions: ask_model.py <labels.json> <model> <out.json> [<texts per request>]

The model is a Pydantic AI model, e.g. claude-agent:claude-opus-5-5, and gets the instructions of
`kohlrahbi linebreaks decide` (kohlrahbi.linebreaks.deciders). Run the script with the Python of the repository
and PYTHONPATH=src, like capture.py; the package of the provider must be installed.

The model never returns text. For every marker ⟦k⟧ it returns "S" (a space belongs there) or "J" (join, no
space). The caller applies the decisions, so the model cannot change a character of a condition.
"""

import json
import sys
import time

from kohlrahbi.linebreaks.deciders import PydanticAiDecider

items = json.load(open(sys.argv[1], encoding="utf-8"))["items"]
model, out_path = sys.argv[2], sys.argv[3]
BATCH = int(sys.argv[4]) if len(sys.argv) > 4 else 10  # 10 is the default of `kohlrahbi linebreaks decide`
ROWBREAK = "\x00"


def marked(item):
    """The raw text with a marker in place of each labelled break; other whitespace becomes one space."""
    wanted = {b["index"] for b in item["breaks"]}
    out, index, gap, k = [], 0, "", 0
    for ch in item["raw"]:
        if ch.isspace() or ch == ROWBREAK:
            gap += ch
            continue
        if gap:
            if index in wanted:
                k += 1
                out.append(f"⟦{k}⟧")
            else:
                out.append(" ")
            gap = ""
        out.append(ch)
        index += 1
    return "".join(out), k


prepared = []
for n, item in enumerate(items):
    text, count = marked(item)
    assert count == len(item["breaks"]), (item["format"], item["key"], count, len(item["breaks"]))
    prepared.append((f"t{n}", text, count))
batches = [prepared[i : i + BATCH] for i in range(0, len(prepared), BATCH)]

decider = PydanticAiDecider(model)
decisions, invalid, started = {}, 0, time.time()
for number, batch in enumerate(batches, start=1):
    answers = decider.decide([text for _, text, _ in batch])
    for (tid, _, count), answer in zip(batch, answers):
        value = (answer or "").upper()
        if len(value) == count and set(value) <= {"S", "J"}:
            decisions[tid] = value
        else:
            invalid += 1  # the guard: an answer that does not fit the markers is not used
    print(f"request {number} of {len(batches)}", flush=True)
json.dump(
    {
        "model": model,
        "decisions": decisions,
        "invalid_texts": invalid,
        "seconds": time.time() - started,
        "calls": len(batches),
    },
    open(out_path, "w", encoding="utf-8"),
)
print(model, "texts answered:", len(decisions), "rejected by the guard:", invalid, "calls:", len(batches))
