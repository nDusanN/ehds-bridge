"""Validation: structural (fhir.resources R4B) + HL7 FHIR Validator CLI if available + our own IPS/EHDS checks."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import config
import terminology
from units import KNOWN_UCUM

REQUIRED_SECTIONS = {"11450-4": "Problems", "10160-0": "Medications", "48765-2": "Allergies"}
ALLOWED_CODE_SYSTEMS = {"Condition": {"http://hl7.org/fhir/sid/icd-10", "http://snomed.info/sct", terminology.system_uri("ips-absent-unknown")},
                        "MedicationStatement": {"http://www.whocc.no/atc", "http://snomed.info/sct", terminology.system_uri("ips-absent-unknown")},
                        "AllergyIntolerance": {"http://snomed.info/sct", terminology.system_uri("ips-absent-unknown")},
                        "Observation": {"http://loinc.org"}}
FHIR_INFRA_SYSTEMS = ("http://terminology.hl7.org/", "http://unitsofmeasure.org")


def structural(bundle: dict) -> list[dict]:
    from fhir.resources.R4B.bundle import Bundle
    try:
        Bundle.model_validate(bundle)
        return []
    except Exception as e:  # pydantic ValidationError
        errs = getattr(e, "errors", lambda: [{"msg": str(e), "loc": ()}])()
        return [{"severity": "error", "source": "structural",
                 "message": f"{'.'.join(map(str, x.get('loc', ())))}: {x.get('msg')}"} for x in errs[:20]]


def hl7_validator_available() -> bool:
    return Path(config.VALIDATOR_JAR).exists() and shutil.which("java") is not None


def hl7_validator(bundle: dict) -> list[dict]:
    with tempfile.TemporaryDirectory() as d:
        src, out = Path(d) / "bundle.json", Path(d) / "outcome.json"
        src.write_text(json.dumps(bundle))
        try:
            subprocess.run(["java", "-jar", config.VALIDATOR_JAR, str(src), "-version", "4.0.1", "-ig", config.IPS_IG,
                            "-output", str(out)], capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            return [{"severity": "warning", "source": "hl7-validator", "message": "validator timed out"}]
        if not out.exists():
            return [{"severity": "warning", "source": "hl7-validator", "message": "validator produced no output"}]
        oo = json.loads(out.read_text())
    issues = []
    for i in oo.get("issue", []):
        sev = i.get("severity")
        if sev in ("error", "fatal", "warning"):
            issues.append({"severity": "error" if sev == "fatal" else sev, "source": "hl7-validator",
                           "message": i.get("diagnostics") or i.get("details", {}).get("text", ""),
                           "location": ", ".join(i.get("expression", []) or i.get("location", []))})
    return issues


def own_checks(bundle: dict, allergy_evidence: set[str]) -> list[dict]:
    issues = []
    res = [e["resource"] for e in bundle.get("entry", [])]
    comp = next((r for r in res if r["resourceType"] == "Composition"), None)
    if not comp:
        return [{"severity": "error", "source": "ips-check", "message": "Bundle has no Composition"}]
    present = {s["code"]["coding"][0]["code"] for s in comp.get("section", [])}
    for code, name in REQUIRED_SECTIONS.items():
        if code not in present:
            issues.append({"severity": "error", "source": "ips-check", "message": f"Required IPS section missing: {name}"})
    urls = {e["fullUrl"] for e in bundle["entry"]}
    for s in comp.get("section", []):
        for ref in s.get("entry", []):
            if ref["reference"] not in urls:
                issues.append({"severity": "error", "source": "ips-check", "message": f"Unresolved reference {ref['reference']}"})
    for e in bundle["entry"]:
        r = e["resource"]
        rt = r["resourceType"]
        if rt == "Patient" and not r.get("identifier"):
            issues.append({"severity": "warning", "source": "ehds-check", "message": "Patient has no national identifier (JMBG missing in source)"})
        cc = r.get("code") or r.get("medicationCodeableConcept")
        for c in (cc or {}).get("coding", []):
            if c["system"].startswith(FHIR_INFRA_SYSTEMS):
                continue
            if rt in ALLOWED_CODE_SYSTEMS and c["system"] not in ALLOWED_CODE_SYSTEMS[rt]:
                issues.append({"severity": "error", "source": "ips-check", "message": f"{rt}: code system {c['system']} not allowed"})
            try:
                found = terminology.lookup_code(c["system"], c["code"])["found"]
            except ValueError:
                found = False
            if not found:
                issues.append({"severity": "error", "source": "terminology", "message": f"{rt}: code {c['code']} does not exist in {c['system']}"})
        if rt == "Observation":
            q = r.get("valueQuantity") or {}
            if q.get("code") not in KNOWN_UCUM:
                issues.append({"severity": "error", "source": "ehds-check", "message": f"Observation {cc['coding'][0]['code']}: unknown unit '{q.get('code')}'"})
        if rt == "AllergyIntolerance":
            sys0 = r["code"]["coding"][0]["system"]
            if sys0 != terminology.system_uri("ips-absent-unknown") and e["fullUrl"] not in allergy_evidence:
                issues.append({"severity": "error", "source": "ehds-check", "message": "AllergyIntolerance without source evidence"})
    return issues


def validate_bundle(bundle: dict, allergy_evidence: set[str], extra: list[dict] | None = None, use_hl7: bool = True) -> dict:
    issues = structural(bundle)
    validators = ["structural (fhir.resources R4B)"]
    if use_hl7 and hl7_validator_available():
        issues += hl7_validator(bundle)
        validators.append(f"HL7 FHIR Validator CLI ({config.IPS_IG})")
    issues += own_checks(bundle, allergy_evidence)
    validators.append("EHDS Bridge IPS/EHDS checks")
    issues += extra or []
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    return {"valid": not errors, "validators": validators, "errors": errors, "warnings": warnings}


def validate_fhir(resource_or_bundle: dict) -> dict:
    """Tool entry point: validate any resource or Bundle."""
    if resource_or_bundle.get("resourceType") == "Bundle":
        ev = {e["fullUrl"] for e in resource_or_bundle.get("entry", []) if e["resource"]["resourceType"] == "AllergyIntolerance"
              and e["resource"].get("note")}
        return validate_bundle(resource_or_bundle, ev)
    import importlib
    rt = resource_or_bundle.get("resourceType", "")
    try:
        mod = importlib.import_module(f"fhir.resources.R4B.{rt.lower()}")
        getattr(mod, rt).model_validate(resource_or_bundle)
        return {"valid": True, "validators": ["structural (fhir.resources R4B)"], "errors": [], "warnings": []}
    except Exception as e:
        return {"valid": False, "validators": ["structural (fhir.resources R4B)"],
                "errors": [{"severity": "error", "source": "structural", "message": str(e)[:500]}], "warnings": []}
