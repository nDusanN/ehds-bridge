"""UCUM-style unit normalisation and conversion from a small table."""
from text_utils import fold

# local spelling -> UCUM code
UNIT_ALIASES = {
    "%": "%", "mmol/l": "mmol/L", "mg/dl": "mg/dL", "umol/l": "umol/L", "µmol/l": "umol/L",
    "mmol/mol": "mmol/mol", "g/l": "g/L", "g/dl": "g/dL", "mg/l": "mg/L", "u/l": "U/L",
    "10*3/ul": "10*3/uL", "10^9/l": "10*9/L", "miu/l": "m[IU]/L", "m[iu]/l": "m[IU]/L",
    "ml/min/{1.73_m2}": "mL/min/{1.73_m2}", "{tbl}": "{tbl}", "1": "1", "mg": "mg", "mcg": "ug", "ug": "ug",
}
KNOWN_UCUM = set(UNIT_ALIASES.values())

# (analyte, from, to) -> factor ; analyte None = analyte independent
FACTORS = {
    ("glucose", "mg/dL", "mmol/L"): 1 / 18.016,
    ("glucose", "mmol/L", "mg/dL"): 18.016,
    ("creatinine", "mg/dL", "umol/L"): 88.42,
    ("creatinine", "umol/L", "mg/dL"): 1 / 88.42,
    ("cholesterol", "mg/dL", "mmol/L"): 1 / 38.67,
    ("cholesterol", "mmol/L", "mg/dL"): 38.67,
    (None, "g/dL", "g/L"): 10.0,
    (None, "g/L", "g/dL"): 0.1,
}
ANALYTE_BY_LOINC = {
    "2339-0": "glucose", "2345-7": "glucose", "15074-8": "glucose", "14749-6": "glucose",
    "2160-0": "creatinine", "14682-9": "creatinine", "2093-3": "cholesterol", "14647-2": "cholesterol",
    "4548-4": "hba1c", "17856-6": "hba1c", "59261-8": "hba1c",
}


def to_ucum(unit: str | None) -> str | None:
    if unit is None:
        return None
    return UNIT_ALIASES.get(fold(unit).replace(" ", ""))


def convert_unit(value: float, from_unit: str, to_unit: str, analyte: str | None = None) -> dict:
    f, t = to_ucum(from_unit), to_ucum(to_unit)
    if f is None or t is None:
        return {"ok": False, "error": f"unknown unit: {from_unit if f is None else to_unit}"}
    if f == t:
        return {"ok": True, "value": value, "unit": t, "factor": 1.0}
    if analyte == "hba1c" and (f, t) == ("%", "mmol/mol"):
        return {"ok": True, "value": round((value - 2.15) * 10.929, 1), "unit": t, "formula": "IFCC=(NGSP-2.15)*10.929"}
    if analyte == "hba1c" and (f, t) == ("mmol/mol", "%"):
        return {"ok": True, "value": round(value / 10.929 + 2.15, 1), "unit": t, "formula": "NGSP=IFCC/10.929+2.15"}
    factor = FACTORS.get((analyte, f, t)) or FACTORS.get((None, f, t))
    if factor is None:
        return {"ok": False, "error": f"no conversion {f} -> {t} for {analyte or 'unspecified analyte'}"}
    return {"ok": True, "value": round(value * factor, 2), "unit": t, "factor": factor}
