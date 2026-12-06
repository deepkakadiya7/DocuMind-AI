"""Runs the full pipeline on the labelled sample set and reports accuracy.

Usage: cd backend && python ../scripts/evaluate.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.pipeline import analyze_text  # noqa: E402
from app.ai.text_extraction import extract_text  # noqa: E402

gold = json.loads((ROOT / "samples" / "gold.json").read_text())
type_ok = field_ok = field_total = comp_ok = comp_total = 0
for name, g in gold.items():
    ext = extract_text(ROOT / "samples" / name)
    r = analyze_text(ext.text, ext.ocr_confidence)
    type_ok += r["doc_type"] == g["type"]
    got = {f["key"]: f["value"] for f in r["fields"]}
    misses = [k for k, v in g["fields"].items() if got.get(k, "").strip().lower() != v.lower()]
    field_ok += len(g["fields"]) - len(misses)
    field_total += len(g["fields"])
    if "compliance" in g:
        comp_total += 1
        comp_ok += r["compliance_status"] == g["compliance"]
    print(f"{name:26} {ext.method:15} type={r['doc_type']:16} fields {len(g['fields']) - len(misses)}/{len(g['fields'])}"
          + (f"  missed={misses}" if misses else ""))

print(f"\nDocument type accuracy : {type_ok}/{len(gold)}")
print(f"Field exact-match      : {field_ok}/{field_total} ({field_ok / field_total:.0%})")
print(f"Compliance verdicts    : {comp_ok}/{comp_total}")
