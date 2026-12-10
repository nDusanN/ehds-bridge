import rules
from terminology import lookup_code, search_terminology
from units import convert_unit


def test_glucose_conversion():
    r = convert_unit(160, "mg/dL", "mmol/L", "glucose")
    assert r["ok"] and abs(r["value"] - 8.88) < 0.01


def test_unknown_unit():
    assert not convert_unit(3.4, "jed.", "mmol/L")["ok"]


def test_lookup_and_search():
    assert lookup_code("loinc", "4548-4")["found"]
    assert not lookup_code("loinc", "9999-9")["found"]
    assert search_terminology("loinc", "HBA1C HbA1c")[0]["code"] in ("4548-4", "17856-6")
    assert search_terminology("loinc", "XYZ12 Spec. test 12") == [] or search_terminology("loinc", "XYZ12")[0]["score"] < 0.85


def test_normalizer():
    assert rules.normalize_icd10("E119") == "E11.9"
    assert rules.normalize(" HbA1c ") == rules.normalize("HBA1C")
    assert rules.normalize("2×1") == rules.normalize("2 x 1") == "2x1"
