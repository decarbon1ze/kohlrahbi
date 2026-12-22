"""Scrape the conditions of several format versions with the kohlrahbi on PYTHONPATH: scrape.py <mirror> <out dir> FV…

Writes <out dir>/<FV>.json ({format: {key: text}}). Pass the mirror as an absolute path.
"""
import json, sys, traceback
from pathlib import Path
from efoli import EdifactFormatVersion
from kohlrahbi.conditions import scrape_conditions

mirror, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
for fv in sys.argv[3:]:
    target = out_dir / fv
    try:
        target.mkdir(parents=True, exist_ok=True)
        scrape_conditions(basic_input_path=mirror, output_path=target, format_version=EdifactFormatVersion(fv))
        result = {
            p.parent.name: {c["condition_key"]: c["condition_text"] for c in json.loads(p.read_text(encoding="utf-8"))}
            for p in sorted(target.glob("*/conditions.json"))
        }
        (out_dir / f"{fv}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        print("OK", fv, len(result), "formats", sum(len(v) for v in result.values()), "conditions", flush=True)
    except Exception as error:  # one broken format version must not stop the others
        print("FAILED", fv, type(error).__name__, str(error)[:200], flush=True)
