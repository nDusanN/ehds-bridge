"""Fetch LOINC display names for the ground-truth codes from HL7's public terminology server (tx.fhir.org).

Only LOINC codes are sent (no patient data). Output: benchmark/data/loinc_names.csv
"""
import csv
import sys
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
labitems = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "data" / "D_LABITEMS.csv")
codes = sorted({(r.get("loinc_code") or r.get("LOINC_CODE")) for r in csv.DictReader(open(labitems, encoding="utf-8")) if (r.get("loinc_code") or r.get("LOINC_CODE"))})
out = HERE / "data" / "loinc_names.csv"
done = {}
if out.exists():
    done = {r["code"]: r["display"] for r in csv.DictReader(open(out, encoding="utf-8"))}
with httpx.Client(timeout=30, headers={"Accept": "application/fhir+json", "User-Agent": "ehds-bridge-benchmark"}) as c:
    for i, code in enumerate(codes, 1):
        if code in done:
            continue
        try:
            r = c.get("https://tx.fhir.org/r4/CodeSystem/$lookup", params={"system": "http://loinc.org", "code": code})
            params = r.json().get("parameter", []) if r.status_code == 200 else []
            disp = next((p.get("valueString") for p in params if p.get("name") == "display"), None)
        except httpx.HTTPError:
            disp = None
        if disp:
            done[code] = disp
        if i % 50 == 0:
            print(f"{i}/{len(codes)}", flush=True)
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["code", "display"])
    for k, v in sorted(done.items()):
        w.writerow([k, v])
print(f"{len(done)}/{len(codes)} LOINC names -> {out}")
