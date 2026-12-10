"""Local curated terminology subsets (CSV) with fuzzy/keyword search.

Production would call a real terminology server instead
(Snowstorm for SNOMED CT; HAPI FHIR $lookup/$translate for LOINC/ATC/ICD-10).
"""
import csv
from difflib import SequenceMatcher
from functools import lru_cache

from config import TERMINOLOGY_DIR
from text_utils import fold, tokens

SYSTEMS = {
    "loinc": ("http://loinc.org", "loinc.csv"),
    "atc": ("http://www.whocc.no/atc", "atc.csv"),
    "icd10": ("http://hl7.org/fhir/sid/icd-10", "icd10.csv"),
    "snomed": ("http://snomed.info/sct", "snomed.csv"),
    "ips-absent-unknown": ("http://hl7.org/fhir/uv/ips/CodeSystem/absent-unknown-uv-ips", "ips-absent-unknown.csv"),
}
URI_TO_KEY = {uri: k for k, (uri, _) in SYSTEMS.items()}
LABEL = {"loinc": "LOINC", "atc": "ATC", "icd10": "ICD-10", "snomed": "SNOMED CT", "ips-absent-unknown": "IPS absent/unknown"}


def system_key(system: str) -> str:
    s = (system or "").strip()
    if s in SYSTEMS:
        return s
    if s in URI_TO_KEY:
        return URI_TO_KEY[s]
    low = fold(s).replace("-", "").replace(" ", "")
    for k in SYSTEMS:
        if low == k.replace("-", ""):
            return k
    if low in ("snomedct", "sct"):
        return "snomed"
    raise ValueError(f"Unknown code system: {system}")


def system_uri(system: str) -> str:
    return SYSTEMS[system_key(system)][0]


@lru_cache(maxsize=None)
def load(system: str) -> dict[str, dict]:
    key = system_key(system)
    with open(TERMINOLOGY_DIR / SYSTEMS[key][1], encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        r["synonyms"] = [s for s in (r.get("synonyms") or "").split("|") if s]
        out[r["code"]] = r
    return out


def lookup_code(system: str, code: str) -> dict:
    """Validate that a code exists in its system; return display."""
    key = system_key(system)
    row = load(key).get((code or "").strip())
    if not row:
        return {"system": SYSTEMS[key][0], "code": code, "found": False}
    return {"system": SYSTEMS[key][0], "code": row["code"], "display": row["display"],
            "unit": row.get("unit") or None, "found": True}


def _score(query: str, row: dict, unit: str | None) -> float:
    q = fold(query)
    qt = tokens(query)
    best = 0.0
    for term in [row["display"], row["code"], *row["synonyms"]]:
        t = fold(term)
        tt = tokens(term)
        jacc = len(qt & tt) / len(qt | tt) if qt and tt else 0.0
        cover = len(qt & tt) / len(tt) if tt else 0.0
        qcov = len(qt & tt) / len(qt) if qt else 0.0          # how much of the query the term explains
        ratio = SequenceMatcher(None, q, t).ratio()
        exact = 1.0 if q == t or any(x == t for x in qt) else 0.0
        best = max(best, exact * 0.95, 0.5 * jacc + 0.3 * cover + 0.2 * ratio, ratio * 0.8,
                   0.55 * qcov + 0.25 * cover + 0.2 * ratio)
    if unit and row.get("unit"):
        if fold(unit) == fold(row["unit"]):
            best += 0.05
        elif best > 0:
            best -= 0.03
    return round(min(best, 1.0), 3)


def search_terminology(system: str, text: str, k: int = 8, unit: str | None = None) -> list[dict]:
    """Return up to k candidate codes for free text, best first. Only codes from the local tables."""
    key = system_key(system)
    uri = SYSTEMS[key][0]
    scored = []
    for row in load(key).values():
        s = _score(text, row, unit)
        if s >= 0.35:
            scored.append({"system": uri, "code": row["code"], "display": row["display"],
                           "unit": row.get("unit") or None, "score": s})
    scored.sort(key=lambda c: (-c["score"], c["code"]))
    import vector_index
    if vector_index.enabled():
        rows = load(key)
        try:
            vec = vector_index.search(key, rows, text, k=max(k, 20))
        except Exception:  # embedding service down -> lexical only
            return scored[:k]
        by_code = {c["code"]: c for c in scored}
        merged = vector_index.rrf([c["code"] for c in scored[: max(k, 20)]], [c for c, _ in vec])
        out = []
        for code in merged[:k]:
            c = by_code.get(code) or {"system": uri, "code": code, "display": rows[code]["display"],
                                      "unit": rows[code].get("unit") or None, "score": 0.0}
            c = dict(c, vector=round(dict(vec).get(code, 0.0), 3))
            out.append(c)
        return out
    return scored[:k]
