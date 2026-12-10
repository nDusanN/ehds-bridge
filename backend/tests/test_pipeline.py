"""Acceptance criteria from the brief, end to end in LLM_MODE=mock."""
import seed_legacy
import config
import db
import orchestrator as o
import rules


def setup_module():
    seed_legacy.seed(config.LEGACY_DB)
    db.reset_app_db()


def _item(items, table, value):
    return next(i for i in items if i["table"] == table and value in i["value"])


def _resources(bundle, rt):
    return [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == rt]


def test_acceptance_flow():
    r1 = o.run_pipeline()
    assert r1["metrics"]["llm_calls"] > 0
    items = o.board()
    # HBA1C proposed, not yet mapped; needs a human
    hb = _item(items, "lab_nalaz", "HBA1C")
    assert hb["status"] == "needs_review" and hb["target_code"] == "4548-4"
    # tbl alone -> review queue
    assert next(i for i in items if i["value"] == "tbl")["status"] == "needs_review"
    # XYZ12 never gets a made-up code
    assert _item(items, "lab_nalaz", "XYZ12")["target_code"] is None
    # hallucinated ATC code is discarded by the guard
    assert "discarded" in (_item(items, "terapija", "Brufen").get("guard") or "")

    run1 = o.get_run()
    b1 = run1["bundles"]
    # no HbA1c observation before confirmation
    assert not any(ob["code"]["coding"][0]["code"] == "4548-4" for ob in _resources(b1["1"], "Observation"))
    # missing JMBG -> warning, bundle still produced
    v2 = run1["validation"]["2"]
    assert any("national identifier" in w["message"] for w in v2["warnings"])
    assert not any("identifier" in e["message"] for e in v2["errors"])
    # patient without allergy mention: no invented allergy, only IPS 'no information'
    al = _resources(b1["2"], "AllergyIntolerance")
    assert len(al) == 1 and al[0]["code"]["coding"][0]["code"] == "no-allergy-info"

    # human review
    for r in o.review_queue():
        v = r["source_value"]
        if v == "xyz12":
            rules.reject_rule(r["id"])
        elif v == "brufen":
            rules.confirm_rule(r["id"], target_code="M01AE01")
        elif v == "tbl":
            rules.confirm_rule(r["id"], payload={"dose": 1, "unit": "tbl", "frequency": 1, "period_unit": "d"})
        else:
            rules.confirm_rule(r["id"])

    r2 = o.run_pipeline()
    assert r2["metrics"]["llm_calls"] == 0
    assert r2["metrics"]["validation_errors"] == 0
    run2 = o.get_run()
    items2 = run2["items"]
    assert _item(items2, "lab_nalaz", "HBA1C")["status"] == "rule"
    b = run2["bundles"]
    obs = _resources(b["1"], "Observation")
    assert any(ob["code"]["coding"][0]["code"] == "4548-4" and ob["valueQuantity"]["value"] == 7.2 for ob in obs)
    # mg/dL glucose converted, original kept in note
    glu2 = next(ob for ob in _resources(b["2"], "Observation") if ob["code"]["coding"][0]["code"] == "14749-6")
    assert glu2["valueQuantity"]["unit"] == "mmol/L" and "160" in glu2["note"][0]["text"]
    # 2×1 dosage
    ms = next(m for m in _resources(b["1"], "MedicationStatement") if m["dosage"][0]["text"] == "2×1")
    assert ms["dosage"][0]["timing"]["repeat"]["frequency"] == 2
    # penicillin allergy with its quote
    pen = _resources(b["1"], "AllergyIntolerance")[0]
    assert pen["code"]["coding"][0]["code"] == "91936005" and "alergičan na penicilin" in pen["note"][0]["text"]
    # XYZ12 not in any bundle
    assert all(ob["code"]["coding"][0]["system"] == "http://loinc.org" for p in b.values() for ob in _resources(p, "Observation"))
    assert len(_resources(b["3"], "Observation")) == 1
    # every bundle validated
    assert all(v["valid"] for v in run2["validation"].values())
