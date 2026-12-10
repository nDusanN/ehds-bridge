"""Deterministic dosage parser: Serbian free-text dosing -> FHIR Dosage.

Pure functions. Unparseable text returns ok=False and goes to human review.
Dosage.text always keeps the original text.
"""
import re

UNIT_WORDS = {
    "tbl": ("tablet", "{tbl}"), "tab": ("tablet", "{tbl}"), "tableta": ("tablet", "{tbl}"),
    "kaps": ("capsule", "{caps}"), "caps": ("capsule", "{caps}"), "kapsula": ("capsule", "{caps}"),
}
DEFAULT_UNIT = ("unit", "1")
WHEN = ["MORN", "NOON", "EVE", "NIGHT"]
NUM = r"(\d+(?:[.,]\d+)?|1/2)"


def _num(s: str) -> float:
    if s == "1/2":
        return 0.5
    v = float(s.replace(",", "."))
    return int(v) if v.is_integer() else v


def _qty(value, unit_word: str | None) -> dict:
    name, code = UNIT_WORDS.get(unit_word or "", DEFAULT_UNIT)
    return {"value": value, "unit": name, "system": "http://unitsofmeasure.org", "code": code}


def normalize_dosage_text(text: str) -> str:
    t = (text or "").strip().lower()
    t = re.sub(r"(?<=\d)\s*[×x*]\s*(?=\d)", "x", t)       # 2×1, 2 x 1, 2*1 -> 2x1
    t = re.sub(r"\s*-\s*", "-", t)
    t = re.sub(r"\.$", "", t)
    return re.sub(r"\s+", " ", t)


def parse_dosage(text: str) -> dict:
    """Return {ok, dosage: [FHIR Dosage...], summary, normalized} or {ok: False, reason}."""
    original = text
    t = normalize_dosage_text(text)
    unit_re = r"(?:\s*(tbl|tab|tableta|kaps|caps|kapsula)\.?)?"

    # as needed: "po potrebi", "p.p.", "prn", optional dose: "po potrebi 1 tbl"
    m = re.fullmatch(r"(?:po potrebi|p\.?\s?p\.?|prn)(?:\s+" + NUM + unit_re + r")?", t)
    if m:
        d = {"text": original, "asNeededBoolean": True}
        summary = "as needed"
        if m.group(1):
            d["doseAndRate"] = [{"doseQuantity": _qty(_num(m.group(1)), m.group(2))}]
            summary = f"{_num(m.group(1))} {_qty(1, m.group(2))['unit']} as needed"
        return {"ok": True, "dosage": [d], "summary": summary, "normalized": t}

    # frequency x dose: "2x1", "3x1 tbl", "1x1/2"
    m = re.fullmatch(r"(\d+)x" + NUM + unit_re + r"(?:\s+dnevno)?", t)
    if m:
        freq, dose, unit = int(m.group(1)), _num(m.group(2)), m.group(3)
        q = _qty(dose, unit)
        d = {"text": original,
             "timing": {"repeat": {"frequency": freq, "period": 1, "periodUnit": "d"}},
             "doseAndRate": [{"doseQuantity": q}]}
        return {"ok": True, "dosage": [d], "normalized": t,
                "summary": f"{dose} {q['unit']}, {freq} time{'s' if freq != 1 else ''} per day"}

    # morning-noon-evening(-night): "1-0-1", "0-0-1 tbl", "1-1-1-1"
    m = re.fullmatch(NUM + r"-" + NUM + r"-" + NUM + r"(?:-" + NUM + r")?" + unit_re, t)
    if m:
        doses = [m.group(i) for i in range(1, 5)]
        unit = m.group(5)
        slots = [(WHEN[i] if not (i == 2 and doses[3] is None) else "EVE", _num(v))
                 for i, v in enumerate(doses) if v is not None]
        # 3 positions = morning, noon, evening
        if doses[3] is None:
            slots = list(zip(["MORN", "NOON", "EVE"], [_num(v) for v in doses[:3]]))
        active = [(w, v) for w, v in slots if v]
        if not active:
            return {"ok": False, "reason": "all doses are zero", "normalized": t}
        by_dose: dict = {}
        for w, v in active:
            by_dose.setdefault(v, []).append(w)
        dosages = []
        for v, whens in by_dose.items():
            dosages.append({"text": original,
                            "timing": {"repeat": {"frequency": len(whens), "period": 1, "periodUnit": "d", "when": whens}},
                            "doseAndRate": [{"doseQuantity": _qty(v, unit)}]})
        names = {"MORN": "morning", "NOON": "noon", "EVE": "evening", "NIGHT": "night"}
        summary = "; ".join(f"{v} {_qty(1, unit)['unit']} " + " and ".join(names[w] for w in ws)
                            for v, ws in by_dose.items())
        return {"ok": True, "dosage": dosages, "summary": summary, "normalized": t}

    return {"ok": False, "reason": f"cannot determine frequency/dose from '{original}'", "normalized": t}


def dosage_from_payload(payload: dict, original: str) -> list[dict]:
    """Human-confirmed structured dosage (from the review UI) -> FHIR Dosage list."""
    if payload.get("text_only"):
        return [{"text": original}]
    d: dict = {"text": original}
    if payload.get("as_needed"):
        d["asNeededBoolean"] = True
    if payload.get("frequency"):
        d["timing"] = {"repeat": {"frequency": int(payload["frequency"]), "period": float(payload.get("period") or 1),
                                  "periodUnit": payload.get("period_unit") or "d"}}
    if payload.get("dose"):
        d["doseAndRate"] = [{"doseQuantity": _qty(_num(str(payload["dose"])), payload.get("unit") or None)}]
    return [d]


def summarize_payload(payload: dict) -> str:
    if payload.get("text_only"):
        return "text only (no structured dosage)"
    parts = []
    if payload.get("dose"):
        parts.append(f"{payload['dose']} {_qty(1, payload.get('unit'))['unit']}")
    if payload.get("frequency"):
        unit = {"d": "day", "wk": "week", "h": "hour"}.get(payload.get("period_unit") or "d", payload.get("period_unit"))
        n = int(payload["frequency"])
        parts.append(f"{'once' if n == 1 else ('twice' if n == 2 else f'{n} times')} per {unit}")
    if payload.get("as_needed"):
        parts.append("as needed")
    return ", ".join(parts) or "empty"
