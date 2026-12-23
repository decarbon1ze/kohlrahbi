"""Capture kohlrahbi's parser input and output per format version and format: capture.py <mirror> <out.json> FV…

For every AHB document that kohlrahbi selects, the capture holds the raw texts of the conditions cells in
document order (the input of AhbConditions.collect_conditions), the condition texts of the package table,
and the conditions that kohlrahbi derives from them (the content of conditions.json).

kohlrahbi applies the line break decisions of its decisions directory, as `kohlrahbi conditions` does.
With the environment variable NO_DECISIONS=1 every line break gets its default instead. A kohlrahbi without
line break decisions (an older version on PYTHONPATH) is captured as it is.
"""
import json, os, sys
from pathlib import Path
import docx
from efoli import EdifactFormatVersion
from kohlrahbi.ahb import get_pruefi_to_file_mapping
from kohlrahbi.ahbtable.ahbcondtions import AhbConditions
from kohlrahbi.conditions import find_all_files_from_all_pruefis
from kohlrahbi.conditions.allgemeine_festlegungen import time_conditions
from kohlrahbi.read_functions import get_all_conditions_from_doc

mirror, out = Path(sys.argv[1]), Path(sys.argv[2])
captured: list[str] = []
original = AhbConditions.collect_conditions

def capturing(conditions_list, edifact_format, **kwargs):
    captured.extend(conditions_list)
    return original(conditions_list=conditions_list, edifact_format=edifact_format, **kwargs)

try:
    from kohlrahbi.linebreaks import LineBreakResolver, load_decisions
except ImportError:  # a kohlrahbi without line break decisions
    LineBreakResolver = None

def conditions_of(doc, edifact_format, path, resolvers):
    if LineBreakResolver is None:
        return get_all_conditions_from_doc(doc, edifact_format)
    if path not in resolvers:  # one resolver per document, as scrape_conditions does
        resolvers[path] = LineBreakResolver() if os.environ.get("NO_DECISIONS") else LineBreakResolver(load_decisions(path))
    return get_all_conditions_from_doc(doc, edifact_format, resolvers[path])

AhbConditions.collect_conditions = staticmethod(capturing)
result: dict = {}
resolvers: dict = {}
for fv_name in sys.argv[3:]:
    fv = EdifactFormatVersion(fv_name)
    files = find_all_files_from_all_pruefis(get_pruefi_to_file_mapping(mirror, fv))
    for edifact_format, names in sorted(files.items(), key=lambda kv: kv[0].value):
        collected, docs = AhbConditions(), []
        for name in names:
            captured.clear()
            path = mirror / "edi_energy_de" / fv.value / name
            doc = docx.Document(str(path))
            packages, cond = conditions_of(doc, edifact_format, path, resolvers)
            package_texts = []
            if packages and packages.table is not None:
                collected.include_condition_dict(packages.provide_conditions(edifact_format))
                package_texts = [t for t in packages.table["Bedingungen"] if t]
            collected.include_condition_dict(cond.conditions_dict)
            docs.append({"file": name, "cells": list(captured), "package_texts": package_texts})
        collected.include_condition_dict({edifact_format: time_conditions})
        result.setdefault(fv.value, {})[edifact_format.value] = {
            "docs": docs,
            "kohlrahbi": collected.conditions_dict.get(edifact_format, {}),
        }
        print(fv.value, edifact_format.value, names, sum(len(d["cells"]) for d in docs), "cells", file=sys.stderr)
out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
