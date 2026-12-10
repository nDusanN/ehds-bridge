"""IPS Patient Summary Bundle builder (FHIR R4 / R4B models from fhir.resources).

MVP targets the HL7 IPS IG; production target is the HL7 Europe Patient Summary (EEHRxF).
The builder only assembles what the orchestrator resolved from rules; it never adds data.
"""
import html
import uuid
from datetime import datetime, timezone

ABSENT = "http://hl7.org/fhir/uv/ips/CodeSystem/absent-unknown-uv-ips"
LOINC = "http://loinc.org"
JMBG_SYSTEM = "https://ehds-bridge.example/sid/rs-jmbg"   # placeholder: replace with the official national identifier system
SECTIONS = {
    "problems": ("11450-4", "Problem list - Reported", "Problems"),
    "medications": ("10160-0", "History of Medication use Narrative", "Medication Summary"),
    "allergies": ("48765-2", "Allergies and adverse reactions Document", "Allergies and Intolerances"),
    "results": ("30954-2", "Relevant diagnostic tests/laboratory data Narrative", "Results"),
}


def uid(*parts) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ehds-bridge/" + "/".join(map(str, parts))))


def _div(lines: list[str]) -> dict:
    items = "".join(f"<li>{html.escape(x)}</li>" for x in lines) or "<li>No information</li>"
    return {"status": "generated", "div": f'<div xmlns="http://www.w3.org/1999/xhtml"><ul>{items}</ul></div>'}


def _cc(system, code, display, text=None) -> dict:
    cc = {"coding": [{"system": system, "code": code, "display": display}]}
    if text:
        cc["text"] = text
    return cc


def build_bundle(inp: dict, timestamp: str | None = None) -> tuple[dict, dict]:
    """inp: resolved patient summary. Returns (bundle_json, resource_index: fullUrl -> (type, key))."""
    p = inp["patient"]
    pid = p["id"]
    ts = timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    entries, index = [], {}

    def add(resource: dict, key: str) -> str:
        full = f"urn:uuid:{uid(pid, key)}"
        resource["id"] = uid(pid, key)
        entries.append({"fullUrl": full, "resource": resource})
        index[full] = (resource["resourceType"], key)
        return full

    org_url = f"urn:uuid:{uid('org')}"
    patient = {"resourceType": "Patient",
               "name": [{"family": p["prezime"], "given": [p["ime"]]}],
               "birthDate": p["datum_rodjenja"]}
    if p.get("gender"):
        patient["gender"] = p["gender"]
    if p.get("jmbg"):
        patient["identifier"] = [{"system": JMBG_SYSTEM, "value": p["jmbg"]}]
    patient_url = add(patient, "patient")
    subj = {"reference": patient_url}

    sections = {k: {"lines": [], "refs": []} for k in SECTIONS}

    for c in inp["conditions"]:
        res = {"resourceType": "Condition",
               "clinicalStatus": _cc("http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active"),
               "code": _cc(c["system"], c["code"], c["display"], c["text"]), "subject": subj}
        if c.get("date"):
            res["onsetDateTime"] = c["date"]
        u = add(res, f"condition/{c['row']}")
        sections["problems"]["refs"].append(u)
        sections["problems"]["lines"].append(f"{c['display']} ({c['code']})")

    for m in inp["medications"]:
        res = {"resourceType": "MedicationStatement", "status": "active",
               "medicationCodeableConcept": _cc(m["system"], m["code"], m["display"], m["text"]),
               "subject": subj,
               "_effectiveDateTime": {"extension": [{"url": "http://hl7.org/fhir/StructureDefinition/data-absent-reason",
                                                     "valueCode": "unknown"}]},
               "dosage": m["dosage"]}
        u = add(res, f"medication/{m['row']}")
        sections["medications"]["refs"].append(u)
        sections["medications"]["lines"].append(f"{m['text']} – {m['dosage'][0]['text']}")

    for a in inp["allergies"]:
        res = {"resourceType": "AllergyIntolerance", "patient": subj, "code": _cc(a["system"], a["code"], a["display"])}
        if a["system"] != ABSENT:
            res["clinicalStatus"] = _cc("http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical", "active", "Active")
            res["verificationStatus"] = _cc("http://terminology.hl7.org/CodeSystem/allergyintolerance-verification",
                                            "unconfirmed", "Unconfirmed")
            res["note"] = [{"text": f"Source: anamneza #{a['row']}, quote: \"{a['quote']}\""}]
        u = add(res, f"allergy/{a.get('row', 'none')}/{a['code']}")
        sections["allergies"]["refs"].append(u)
        sections["allergies"]["lines"].append(a["display"] + (f' – "{a["quote"]}"' if a.get("quote") else ""))

    for o in inp["observations"]:
        res = {"resourceType": "Observation", "status": "final",
               "category": [_cc("http://terminology.hl7.org/CodeSystem/observation-category", "laboratory", "Laboratory")],
               "code": _cc(LOINC, o["code"], o["display"], o["text"]), "subject": subj,
               "effectiveDateTime": o["date"], "performer": [{"reference": org_url}],
               "valueQuantity": {"value": o["value"], "unit": o["unit"], "system": "http://unitsofmeasure.org", "code": o["unit"]}}
        if o.get("note"):
            res["note"] = [{"text": o["note"]}]
        u = add(res, f"observation/{o['row']}")
        sections["results"]["refs"].append(u)
        sections["results"]["lines"].append(f"{o['display']}: {o['value']} {o['unit']} ({o['date']})")

    # IPS: Problems/Medications/Allergies are required -> explicit "no information" entries, never invented findings
    for key, absent_code, absent_display, rtype in (
            ("problems", "no-problem-info", "No information about current problems", "Condition"),
            ("medications", "no-medication-info", "No information about medications", "MedicationStatement")):
        if not sections[key]["refs"]:
            if rtype == "Condition":
                res = {"resourceType": "Condition", "code": _cc(ABSENT, absent_code, absent_display), "subject": subj}
            else:
                res = {"resourceType": "MedicationStatement", "status": "unknown", "subject": subj,
                       "medicationCodeableConcept": _cc(ABSENT, absent_code, absent_display),
                       "_effectiveDateTime": {"extension": [{"url": "http://hl7.org/fhir/StructureDefinition/data-absent-reason",
                                                             "valueCode": "unknown"}]}}
            sections[key]["refs"].append(add(res, f"{key}/absent"))
            sections[key]["lines"].append(absent_display)

    org = {"resourceType": "Organization", "id": uid("org"), "name": "Legacy HIS demo hospital (synthetic)"}
    entries.append({"fullUrl": org_url, "resource": org})

    comp_sections = []
    for key, (code, display, title) in SECTIONS.items():
        s = {"title": title, "code": _cc(LOINC, code, display), "text": _div(sections[key]["lines"])}
        if sections[key]["refs"]:
            s["entry"] = [{"reference": r} for r in sections[key]["refs"]]
        elif key == "results":
            continue  # Results is recommended, not required: omit when empty
        comp_sections.append(s)

    composition = {"resourceType": "Composition", "id": uid(pid, "composition"), "status": "final",
                   "type": _cc(LOINC, "60591-5", "Patient summary Document"), "subject": subj, "date": ts,
                   "author": [{"reference": org_url}], "custodian": {"reference": org_url},
                   "title": f"Patient Summary – {p['ime']} {p['prezime']}", "section": comp_sections}
    comp_url = f"urn:uuid:{composition['id']}"
    bundle = {"resourceType": "Bundle", "id": uid(pid, "bundle"),
              "identifier": {"system": "urn:ietf:rfc:3986", "value": f"urn:uuid:{uid(pid, 'bundle-identifier')}"},
              "type": "document", "timestamp": ts,
              "entry": [{"fullUrl": comp_url, "resource": composition}] + entries}
    return bundle, index
