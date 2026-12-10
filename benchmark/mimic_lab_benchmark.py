"""Benchmark: map real hospital lab dictionary entries (MIMIC-III demo D_LABITEMS) to LOINC.

Ground truth = LOINC_CODE assigned by the MIMIC team. Inputs the pipeline sees: LABEL, FLUID, CATEGORY
(like a legacy lab dictionary). Measures retrieval (is the right code among the tool candidates),
LLM choice accuracy, abstentions, and accuracy of the high-confidence (>=0.9) bucket that a human would bulk-confirm.

Usage (from ehds-bridge/backend):
  ../.venv/bin/python ../benchmark/mimic_lab_benchmark.py --labitems ../benchmark/data/D_LABITEMS.csv [--limit 150] [--mode mock|ollama]
LOINC display names for the candidate table come from benchmark/data/loinc_names.csv (built by fetch_loinc_names.py).
"""
import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
import config  # noqa: E402
import terminology  # noqa: E402
from llm import LLMClient  # noqa: E402

HERE = Path(__file__).resolve().parent


def load_bench_terminology(names_csv: Path):
    """Register the benchmark LOINC table (all GT codes + our curated subset) as system 'loinc-bench'."""
    rows = {r["code"]: r for r in terminology.load("loinc").values()}
    with open(names_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.setdefault(r["code"], {"code": r["code"], "display": r["display"], "synonyms": [], "unit": ""})
    terminology.SYSTEMS["loinc-bench"] = ("http://loinc.org", "loinc.csv")
    terminology.load.cache_clear()
    orig = terminology.load

    def patched(system):
        return rows if system == "loinc-bench" else orig(system)
    terminology.load = patched
    return rows


def specimen_hint(fluid: str, category: str) -> str:
    """Domain rule: lab dictionaries say 'Blood' for chemistry that LOINC names 'Serum or Plasma'."""
    f, c = fluid.lower(), category.lower()
    if f == "blood" and c == "chemistry":
        return "Serum or Plasma"
    if f == "blood" and c == "blood gas":
        return "Arterial blood"
    return fluid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labitems", default=str(HERE / "data" / "D_LABITEMS.csv"))
    ap.add_argument("--names", default=str(HERE / "data" / "loinc_names.csv"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--mode", default=config.LLM_MODE)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args()
    config.LLM_MODE = a.mode

    table = load_bench_terminology(Path(a.names))
    with open(a.labitems, encoding="utf-8") as f:
        items = [r for r in csv.DictReader(f)]
    items = [{k.lower(): v for k, v in r.items()} for r in items]
    gt_items = [r for r in items if r.get("loinc_code") and r["loinc_code"] in table]
    random.Random(a.seed).shuffle(gt_items)
    if a.limit:
        gt_items = gt_items[: a.limit]

    llm = LLMClient()
    llm.mode = a.mode
    res, t0 = [], time.time()
    for i, r in enumerate(gt_items, 1):
        query = f"{r['label']} {specimen_hint(r['fluid'], r['category'])}"
        cands = terminology.search_terminology("loinc-bench", query, k=a.k)
        in_cands = any(c["code"] == r["loinc_code"] for c in cands)
        ctx = {"source_table": "d_labitems", "source_column": "label", "source_value": r["label"],
               "fluid": r["fluid"], "category": r["category"]}
        try:
            d = llm.decide(ctx, "loinc", cands)
        except Exception as e:  # keep going on transient errors
            d = {"chosen_code": None, "confidence": 0, "needs_human": True, "reasoning": f"error: {e}"}
        chosen = d.get("chosen_code")
        guard_ok = chosen is None or chosen in {c["code"] for c in cands}
        if not guard_ok:
            chosen = None
        conf = float(d.get("confidence") or 0)
        auto = chosen is not None and conf >= 0.9 and not d.get("needs_human")
        res.append({"itemid": r["itemid"], "label": r["label"], "fluid": r["fluid"], "gt": r["loinc_code"],
                    "gt_display": table[r["loinc_code"]]["display"], "in_candidates": in_cands,
                    "chosen": chosen, "confidence": conf, "auto": auto, "guard_discarded": not guard_ok,
                    "correct": chosen == r["loinc_code"], "reasoning": d.get("reasoning")})
        if i % 25 == 0:
            print(f"{i}/{len(gt_items)} …", flush=True)

    n = len(res)
    answered = [x for x in res if x["chosen"]]
    autos = [x for x in res if x["auto"]]
    summary = {
        "dataset": "MIMIC-III demo v1.4 D_LABITEMS (items with LOINC ground truth)", "llm_mode": a.mode,
        "model": config.OLLAMA_MODEL if a.mode == "ollama" else "mock", "items": n, "candidate_table_size": len(table),
        "retrieval_recall_at_k": round(sum(x["in_candidates"] for x in res) / n, 3), "k": a.k,
        "answered_pct": round(len(answered) / n, 3),
        "accuracy_overall": round(sum(x["correct"] for x in res) / n, 3),
        "precision_when_answered": round(sum(x["correct"] for x in answered) / max(1, len(answered)), 3),
        "auto_bucket_pct": round(len(autos) / n, 3),
        "precision_auto_bucket": round(sum(x["correct"] for x in autos) / max(1, len(autos)), 3),
        "accuracy_when_gt_in_candidates": round(sum(x["correct"] for x in res if x["in_candidates"]) / max(1, sum(x["in_candidates"] for x in res)), 3),
        "guard_discards": sum(x["guard_discarded"] for x in res), "llm_calls": llm.calls,
        "seconds": round(time.time() - t0, 1),
    }
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    tag = f"mimic_{a.mode}_{n}"
    (out / f"{tag}_summary.json").write_text(json.dumps(summary, indent=2))
    with open(out / f"{tag}_items.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()))
        w.writeheader()
        w.writerows(res)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
