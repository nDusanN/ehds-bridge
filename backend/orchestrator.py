"""Controlled pipeline: rules -> deterministic tools -> LLM (only for uncovered values) -> review queue -> Bundles."""
import json
import re
from collections import defaultdict

import config
import rules
import terminology
from db import app_con, audit, legacy_con, now, rows
from dosage import dosage_from_payload, parse_dosage
from fhir_builder import ABSENT, build_bundle
from llm import LLMClient
from units import ANALYTE_BY_LOINC, convert_unit, to_ucum
from validation import validate_bundle

GENDER = {"m": "male", "muski": "male", "z": "female", "zenski": "female", "ž": "female"}
ALLERGY_KEYWORDS = re.compile(r"alergi\w*|alergičn\w*|preosetljiv\w*", re.IGNORECASE)
SCHEMA_NOTES = (config.DATA / "schema_notes.md").read_text(encoding="utf-8") if (config.DATA / "schema_notes.md").exists() else ""


def _note_for(table: str) -> str:
    return next((ln.strip() for ln in SCHEMA_NOTES.splitlines() if f"`{table}`" in ln), "")


def load_legacy() -> dict:
    with legacy_con() as con:
        return {t: rows(con, f"SELECT * FROM {t} ORDER BY id") for t in
                ("pacijent", "dijagnoza", "lab_nalaz", "terapija", "anamneza")}


def status_of(rule: dict | None) -> str:
    if rule is None:
        return "needs_review"
    if rule["status"] == "confirmed":
        return "rule"
    if rule["status"] == "rejected":
        return "failed"
    return "llm_proposed" if rule.get("review") == "auto" else "needs_review"


def _method(rule: dict) -> str:
    if rule["status"] == "confirmed":
        return f"rule #{rule['id']} ({rule['created_by']}, confirmed by {rule['confirmed_by']})"
    if rule["status"] == "rejected":
        return f"rule #{rule['id']}: excluded by {rule['confirmed_by']}"
    return f"proposal #{rule['id']} ({rule['created_by']}) awaiting confirmation"


def guard(decision: dict, candidates: list[dict], system: str) -> tuple[dict | None, str | None]:
    """Anti-hallucination guard: chosen code must be a tool candidate AND exist in the terminology."""
    code = decision.get("chosen_code")
    if not code:
        return None, "LLM answered unsure"
    if code not in {c["code"] for c in candidates}:
        return None, f"LLM code {code} discarded: not among terminology tool candidates"
    lk = terminology.lookup_code(system, code)
    if not lk["found"]:
        return None, f"LLM code {code} discarded: lookup_code failed"
    return lk, None


class Pipeline:
    def __init__(self, allow_llm: bool = True):
        self.allow_llm = allow_llm
        with app_con() as con:
            self.run_id = con.execute("INSERT INTO runs(started_at, llm_mode) VALUES (?,?)", (now(), config.LLM_MODE)).lastrowid
        self.llm = LLMClient(self.run_id)
        self.items: list[dict] = []
        self.data = load_legacy()

    # ------------------------------------------------------------------ helpers
    def _item(self, table, column, value, status, method, rule=None, llm_called=False, **kw) -> dict:
        it = {"table": table, "column": column, "value": value, "status": status, "method": method,
              "rule_id": rule["id"] if rule else None, "llm_called": llm_called, **kw}
        if rule:
            it.update(target_system=rule.get("target_system"), target_code=rule.get("target_code"),
                      target_display=rule.get("target_display"), confidence=rule.get("confidence"))
        self.items.append(it)
        return it

    def _llm_code_proposal(self, table, column, value, system, query, context, unit=None, target_resource=None,
                           target_path=None, extra_evidence=None) -> dict:
        candidates = terminology.search_terminology(system, query, k=8, unit=unit)
        decision = self.llm.decide(context, system, candidates)
        lk, guard_msg = guard(decision, candidates, system)
        conf = float(decision.get("confidence") or 0)
        # deterministic plausibility check: LOINC property (mass vs moles) must fit the dominant source unit
        if lk and target_resource == "Observation" and unit and lk.get("unit") and lk["unit"] != unit:
            guard_msg = (f"unit mismatch: {lk['code']} expects {lk['unit']} but most source values are in {unit}; "
                         f"check for a candidate with matching property")
            decision["needs_human"] = True
        auto = lk is not None and conf >= config.AUTO_ACCEPT_THRESHOLD and not decision.get("needs_human")
        evidence = {"reasoning": decision.get("reasoning"), "candidates": candidates, "llm_raw": decision,
                    "guard": guard_msg, **(extra_evidence or {})}
        unit_transform = None
        if lk and target_resource == "Observation" and lk.get("unit"):
            unit_transform = lk["unit"]
        status, confirmed_by = "proposed", None
        if auto and config.AUTO_ACCEPT:
            status, confirmed_by = "confirmed", f"policy:auto-accept>={config.AUTO_ACCEPT_THRESHOLD}"
        rid = rules.propose_rule(source_table=table, source_column=column, source_value=value, match_type="normalized",
                                 target_resource=target_resource, target_path=target_path,
                                 target_system=lk["system"] if lk else terminology.system_uri(system),
                                 target_code=lk["code"] if lk else None, target_display=lk["display"] if lk else None,
                                 unit_transform=unit_transform, confidence=conf, created_by="llm",
                                 review="auto" if auto else "needs_review", evidence=evidence, status=status,
                                 confirmed_by=confirmed_by)
        return rules.get_rule(rid)

    def _code_item(self, table, column, raw_values, system, label, context_fn, unit=None, target_resource=None, target_path=None):
        """Generic: one distinct (normalized) value -> one mapping item."""
        value = raw_values[0].strip()
        rule = rules.find_rule(table, column, value, statuses=("confirmed", "rejected", "proposed"))
        if rule:
            return self._item(table, column, value, status_of(rule), _method(rule), rule, variants=raw_values)
        if not self.allow_llm:
            rid = rules.propose_rule(source_table=table, source_column=column, source_value=value, created_by="system",
                                     target_resource=target_resource, target_path=target_path,
                                     target_system=terminology.system_uri(system), review="needs_review",
                                     evidence={"reasoning": "No rule and LLM disabled (production mode)",
                                               "candidates": terminology.search_terminology(system, label, unit=unit)})
            r = rules.get_rule(rid)
            return self._item(table, column, value, "needs_review", "no rule; LLM disabled", r, variants=raw_values)
        r = self._llm_code_proposal(table, column, value, system, label, context_fn(value), unit=unit,
                                    target_resource=target_resource, target_path=target_path)
        return self._item(table, column, value, status_of(r), "LLM proposal (this run)" if r["status"] != "confirmed"
                          else "LLM proposal auto-accepted by policy", r, llm_called=True, variants=raw_values,
                          reasoning=r["evidence"].get("reasoning"), guard=r["evidence"].get("guard"))

    # ------------------------------------------------------------------ analyze
    def analyze(self):
        d = self.data
        # gender: built-in deterministic map
        for v in sorted({p["pol"] for p in d["pacijent"]}):
            g = GENDER.get(v.strip().lower()) or GENDER.get(rules.normalize(v))
            self._item("pacijent", "pol", v, "rule" if g else "needs_review", "built-in map" if g else "unknown gender code",
                       target_code=g, target_system="http://hl7.org/fhir/administrative-gender")

        # national identifier presence (warning, not error)
        for p in d["pacijent"]:
            if not (p["jmbg"] or "").strip():
                self._item("pacijent", "jmbg", f"(empty) – pacijent #{p['id']}", "rule", "missing identifier → warning only",
                           note="Bundle still produced; validation warning")

        # diagnoses: normalizer + lookup_code (deterministic), no LLM
        for v in sorted({x["sifra_mkb"] for x in d["dijagnoza"]}):
            rule = rules.find_rule("dijagnoza", "sifra_mkb", v, statuses=("confirmed", "rejected", "proposed"))
            if rule:
                self._item("dijagnoza", "sifra_mkb", v, status_of(rule), _method(rule), rule)
                continue
            nc = rules.normalize_icd10(v)
            lk = terminology.lookup_code("icd10", nc)
            if lk["found"]:
                rid = rules.propose_rule(source_table="dijagnoza", source_column="sifra_mkb", source_value=v, match_type="exact",
                                         target_resource="Condition", target_path="Condition.code", target_system=lk["system"],
                                         target_code=lk["code"], target_display=lk["display"], confidence=1.0,
                                         created_by="normalizer", status="confirmed", review="auto",
                                         confirmed_by="system:normalizer+lookup_code",
                                         evidence={"reasoning": f"normalized '{v}' → '{nc}', code exists in ICD-10"})
                r = rules.get_rule(rid)
                self._item("dijagnoza", "sifra_mkb", v, "rule", f"normalizer + lookup_code ({v} → {nc})", r)
            else:
                rid = rules.propose_rule(source_table="dijagnoza", source_column="sifra_mkb", source_value=v, match_type="exact",
                                         target_resource="Condition", target_path="Condition.code",
                                         target_system=terminology.system_uri("icd10"), created_by="normalizer",
                                         evidence={"reasoning": f"'{nc}' not found in ICD-10 subset",
                                                   "candidates": terminology.search_terminology("icd10", nc)})
                self._item("dijagnoza", "sifra_mkb", v, "needs_review", "code not found", rules.get_rule(rid))

        # lab codes -> LOINC
        groups = defaultdict(list)
        for x in d["lab_nalaz"]:
            groups[rules.normalize(x["lokalna_sifra"])].append(x)
        for _, rs in sorted(groups.items()):
            units = sorted({x["jedinica"] for x in rs})
            dominant = max(units, key=lambda u: sum(1 for x in rs if x["jedinica"] == u))
            label = f"{rs[0]['lokalna_sifra'].strip()} {rs[0]['naziv']}"

            def ctx(value, rs=rs, units=units):
                return {"source_table": "lab_nalaz", "source_column": "lokalna_sifra", "source_value": value,
                        "label": rs[0]["naziv"], "units_seen": units, "sample_values": [x["vrednost"] for x in rs[:5]],
                        "schema_note": _note_for("lab_nalaz")}
            self._code_item("lab_nalaz", "lokalna_sifra", sorted({x["lokalna_sifra"] for x in rs}), "loinc", label, ctx,
                            unit=to_ucum(dominant), target_resource="Observation", target_path="Observation.code")

        # drugs -> ATC
        groups = defaultdict(list)
        for x in d["terapija"]:
            groups[rules.normalize(x["lek_naziv"])].append(x)
        for _, rs in sorted(groups.items()):
            def ctx(value, rs=rs):
                return {"source_table": "terapija", "source_column": "lek_naziv", "source_value": value,
                        "strengths": sorted({x["jacina"] for x in rs}), "schema_note": _note_for("terapija")}
            self._code_item("terapija", "lek_naziv", sorted({x["lek_naziv"] for x in rs}), "atc", rs[0]["lek_naziv"], ctx,
                            target_resource="MedicationStatement", target_path="MedicationStatement.medicationCodeableConcept")

        # dosage: deterministic parser; unparseable -> human review (never LLM)
        for v in sorted({x["doziranje_tekst"] for x in d["terapija"]}):
            rule = rules.find_rule("terapija", "doziranje_tekst", v, statuses=("confirmed", "rejected", "proposed"))
            if rule:
                self._item("terapija", "doziranje_tekst", v, status_of(rule), _method(rule), rule)
                continue
            parsed = parse_dosage(v)
            if parsed["ok"]:
                self._item("terapija", "doziranje_tekst", v, "rule", "deterministic dosage parser", summary=parsed["summary"])
            else:
                rid = rules.propose_rule(source_table="terapija", source_column="doziranje_tekst", source_value=v,
                                         match_type="exact", target_resource="Dosage", target_path="MedicationStatement.dosage",
                                         created_by="parser", review="needs_review",
                                         evidence={"reasoning": parsed["reason"],
                                                   "rows": [x["id"] for x in d["terapija"] if x["doziranje_tekst"] == v]})
                self._item("terapija", "doziranje_tekst", v, "needs_review", "parser could not parse", rules.get_rule(rid),
                           reasoning=parsed["reason"])

        # free-text allergies
        for a in d["anamneza"]:
            self._analyze_anamneza(a)

    def _analyze_anamneza(self, a: dict):
        text = a["tekst"]
        kws = [m.span() for m in ALLERGY_KEYWORDS.finditer(text)]
        snippet = text if len(text) < 70 else text[:67] + "…"
        if not kws:
            self._item("anamneza", "tekst", snippet, "rule", "keyword gate: no allergy statement → IPS 'no information'",
                       row=a["id"], patient_id=a["pacijent_id"], note="No allergy is invented")
            return
        matched = []
        for r in rules.regex_rules("anamneza", "tekst", statuses=("confirmed", "rejected", "proposed")):
            for m in re.finditer(r["source_value"], text):
                matched.append((m.span(), r, m.group(0)))
        covered = all(any(s <= k0 and k1 <= e for (s, e), _, _ in matched) for k0, k1 in kws)
        if covered:
            seen = set()
            for _, r, q in matched:
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                self._item("anamneza", "tekst", f"#{a['id']}: \"{q}\"", status_of(r), _method(r), r, row=a["id"],
                           patient_id=a["pacijent_id"], quote=q)
            return
        if not self.allow_llm:
            self._item("anamneza", "tekst", snippet, "needs_review", "allergy wording not covered by any rule; LLM disabled",
                       row=a["id"], patient_id=a["pacijent_id"])
            return
        out = self.llm.extract_allergies(text)
        any_kept = False
        for f in out.get("findings", []):
            quote = (f.get("quote") or "").strip()
            if not quote or quote not in text:
                audit("orchestrator", "finding_dropped", {"anamneza": a["id"], "reason": "quote not verbatim in source", "finding": f})
                self._item("anamneza", "tekst", f"#{a['id']}: {f.get('substance_text')}", "failed",
                           "dropped: LLM quote not found verbatim in source", llm_called=True, row=a["id"],
                           patient_id=a["pacijent_id"])
                continue
            query = quote if f.get("negated") else (f.get("substance_text") or quote)
            ctx = {"source_table": "anamneza", "source_column": "tekst", "source_value": query, "quote": quote,
                   "negated": f.get("negated"), "task": "code the allergy statement (AllergyIntolerance.code)"}
            r = self._llm_code_proposal("anamneza", "tekst", quote, "snomed", query, ctx,
                                        target_resource="AllergyIntolerance", target_path="AllergyIntolerance.code",
                                        extra_evidence={"quote": quote, "anamneza_id": a["id"], "patient_id": a["pacijent_id"],
                                                        "negated": f.get("negated"), "extraction": f})
            # free-text clinical findings always need a human; store as learned regex rule
            with app_con() as con:
                con.execute("UPDATE rules SET match_type='regex', source_value=?, review='needs_review', status='proposed', "
                            "confirmed_by=NULL, confirmed_at=NULL WHERE id=?", (rules.regex_from_quote(quote), r["id"]))
            r = rules.get_rule(r["id"])
            any_kept = True
            self._item("anamneza", "tekst", f"#{a['id']}: \"{quote}\"", "needs_review", "LLM extraction (this run), quote verified",
                       r, llm_called=True, row=a["id"], patient_id=a["pacijent_id"], quote=quote,
                       reasoning=r["evidence"].get("reasoning"), guard=r["evidence"].get("guard"))
        if not any_kept:
            self._item("anamneza", "tekst", snippet, "needs_review", "keyword present but LLM found no supported finding",
                       llm_called=True, row=a["id"], patient_id=a["pacijent_id"])

    # ------------------------------------------------------------------ build
    def build(self) -> tuple[dict, dict, list]:
        d = self.data
        bundles, validations, prov = {}, {}, []
        ts = now()
        for p in d["pacijent"]:
            pid = p["id"]
            extra, inp_prov = [], []
            gender = GENDER.get(p["pol"].strip().lower())
            inp = {"patient": {**p, "gender": gender}, "conditions": [], "medications": [], "allergies": [], "observations": []}
            inp_prov.append(("patient", "Patient.gender", "pacijent", "pol", pid, p["pol"], "built-in map", None, None))
            if p["jmbg"]:
                inp_prov.append(("patient", "Patient.identifier", "pacijent", "jmbg", pid, p["jmbg"], "direct copy", None, None))

            for x in [x for x in d["dijagnoza"] if x["pacijent_id"] == pid]:
                r = rules.find_rule("dijagnoza", "sifra_mkb", x["sifra_mkb"])
                if not r:
                    extra.append({"severity": "warning", "source": "pending", "message": f"Diagnosis '{x['sifra_mkb']}' not mapped (pending review) – excluded"})
                    continue
                inp["conditions"].append({"system": r["target_system"], "code": r["target_code"], "display": r["target_display"],
                                          "text": x["opis"], "date": x["datum"], "row": x["id"]})
                inp_prov.append((f"condition/{x['id']}", "Condition.code", "dijagnoza", "sifra_mkb", x["id"], x["sifra_mkb"], "rule", r, None))

            for x in [x for x in d["terapija"] if x["pacijent_id"] == pid]:
                r = rules.find_rule("terapija", "lek_naziv", x["lek_naziv"])
                if not r:
                    rj = rules.find_rule("terapija", "lek_naziv", x["lek_naziv"], statuses=("rejected",))
                    extra.append({"severity": "warning", "source": "pending",
                                  "message": f"Medication '{x['lek_naziv']}' " + ("rejected by reviewer – excluded" if rj else "pending review – excluded")})
                    continue
                parsed = parse_dosage(x["doziranje_tekst"])
                dr = rules.find_rule("terapija", "doziranje_tekst", x["doziranje_tekst"])
                if dr and dr.get("payload"):
                    dosage, dmethod = dosage_from_payload(dr["payload"], x["doziranje_tekst"]), "rule"
                elif parsed["ok"]:
                    dosage, dmethod, dr = parsed["dosage"], "parser", None
                else:
                    dosage, dmethod, dr = [{"text": x["doziranje_tekst"]}], "text only (pending review)", None
                    extra.append({"severity": "warning", "source": "pending",
                                  "message": f"Dosage '{x['doziranje_tekst']}' for {x['lek_naziv']} not parseable – only Dosage.text kept, pending review"})
                inp["medications"].append({"system": r["target_system"], "code": r["target_code"], "display": r["target_display"],
                                           "text": f"{x['lek_naziv']} {x['jacina']}", "dosage": dosage, "row": x["id"]})
                inp_prov.append((f"medication/{x['id']}", "MedicationStatement.medicationCodeableConcept", "terapija", "lek_naziv",
                                 x["id"], x["lek_naziv"], "rule", r, None))
                inp_prov.append((f"medication/{x['id']}", "MedicationStatement.dosage", "terapija", "doziranje_tekst",
                                 x["id"], x["doziranje_tekst"], dmethod, dr, parsed.get("summary")))

            for x in [x for x in d["lab_nalaz"] if x["pacijent_id"] == pid]:
                r = rules.find_rule("lab_nalaz", "lokalna_sifra", x["lokalna_sifra"])
                if not r:
                    rj = rules.find_rule("lab_nalaz", "lokalna_sifra", x["lokalna_sifra"], statuses=("rejected",))
                    extra.append({"severity": "warning", "source": "pending" if not rj else "excluded",
                                  "message": f"Lab code '{x['lokalna_sifra'].strip()}' " + ("rejected by reviewer – not mapped, excluded" if rj else "not mapped (pending review) – excluded")})
                    continue
                src_unit = to_ucum(x["jedinica"])
                value, unit, note = x["vrednost"], src_unit, None
                tgt = r.get("unit_transform")
                if tgt and src_unit and src_unit != tgt:
                    cv = convert_unit(x["vrednost"], src_unit, tgt, ANALYTE_BY_LOINC.get(r["target_code"]))
                    if cv["ok"]:
                        value, unit, note = cv["value"], cv["unit"], f"Converted from {x['vrednost']} {x['jedinica']} (source value)"
                    else:
                        extra.append({"severity": "error", "source": "units", "message": f"{x['lokalna_sifra']}: {cv['error']}"})
                inp["observations"].append({"code": r["target_code"], "display": r["target_display"], "text": x["naziv"],
                                            "value": value, "unit": unit or x["jedinica"], "date": x["datum"], "row": x["id"], "note": note})
                inp_prov.append((f"observation/{x['id']}", "Observation.code+value", "lab_nalaz", "lokalna_sifra", x["id"],
                                 f"{x['lokalna_sifra'].strip()} = {x['vrednost']} {x['jedinica']}", "rule", r, note))

            # allergies: only from confirmed rules matched in this patient's text
            allergy_evidence_keys = []
            pending_allergy = False
            for a in [a for a in d["anamneza"] if a["pacijent_id"] == pid]:
                for r in rules.regex_rules("anamneza", "tekst"):
                    m = re.search(r["source_value"], a["tekst"])
                    if m:
                        inp["allergies"].append({"system": r["target_system"], "code": r["target_code"],
                                                 "display": r["target_display"], "quote": m.group(0), "row": a["id"]})
                        allergy_evidence_keys.append(f"allergy/{a['id']}/{r['target_code']}")
                        inp_prov.append((f"allergy/{a['id']}/{r['target_code']}", "AllergyIntolerance.code", "anamneza", "tekst",
                                         a["id"], m.group(0), "rule (learned regex)", r, "source quote"))
                for r in rules.regex_rules("anamneza", "tekst", statuses=("proposed",)):
                    if re.search(r["source_value"], a["tekst"]):
                        pending_allergy = True
                kws = list(ALLERGY_KEYWORDS.finditer(a["tekst"]))
                covered_by_any = all(any(re.search(r["source_value"], a["tekst"][max(0, k.start() - 40):k.end() + 40])
                                         for r in rules.regex_rules("anamneza", "tekst", statuses=("confirmed", "rejected", "proposed")))
                                     for k in kws)
                if kws and not covered_by_any:
                    pending_allergy = True
            if pending_allergy:
                extra.append({"severity": "error", "source": "pending",
                              "message": "Allergy statement in source pending human review – Bundle not final"})
            if not inp["allergies"] and not pending_allergy:
                inp["allergies"].append({"system": ABSENT, "code": "no-allergy-info", "display": "No information about allergies"})
                inp_prov.append(("allergy/none/no-allergy-info", "AllergyIntolerance.code", "anamneza", "tekst", None, None,
                                 "absence of source statement → IPS 'no information'", None, None))

            bundle, index = build_bundle(inp, ts)
            key_to_url = {v[1]: k for k, v in index.items()}
            ev = {key_to_url[k] for k in allergy_evidence_keys if k in key_to_url}
            validations[pid] = validate_bundle(bundle, ev, extra)
            bundles[pid] = bundle
            for (key, element, tbl, col, row, raw, method, r, detail) in inp_prov:
                prov.append({"patient_id": pid, "resource_type": element.split(".")[0],
                             "resource_id": key_to_url.get(key, ""), "element": element, "source_table": tbl,
                             "source_column": col, "source_row": row, "raw_value": raw, "method": method,
                             "rule_id": r["id"] if r else None, "confidence": r.get("confidence") if r else None,
                             "confirmed_by": r.get("confirmed_by") if r else ("deterministic" if method != "direct copy" else None),
                             "confirmed_at": r.get("confirmed_at") if r else None, "detail": detail})
        return bundles, validations, prov

    # ------------------------------------------------------------------ run
    def run(self) -> dict:
        self.analyze()
        bundles, validations, prov = self.build()
        total = len(self.items)
        by = defaultdict(int)
        for it in self.items:
            by[it["status"]] += 1
        metrics = {
            "items_total": total, "llm_calls": self.llm.calls,
            "items_llm": sum(1 for it in self.items if it["llm_called"]),
            "by_rule": by["rule"], "llm_proposed": by["llm_proposed"], "needs_review": by["needs_review"], "failed": by["failed"],
            "auto_mapped_pct": round(100 * by["rule"] / total, 1) if total else 0,
            "validation_errors": sum(len(v["errors"]) for v in validations.values()),
            "validation_warnings": sum(len(v["warnings"]) for v in validations.values()),
            "bundles_valid": sum(1 for v in validations.values() if v["valid"]), "bundles_total": len(bundles),
            "allow_llm": self.allow_llm, "llm_mode": config.LLM_MODE,
        }
        with app_con() as con:
            con.execute("UPDATE runs SET finished_at=?, metrics=?, items=?, bundles=?, validation=? WHERE id=?",
                        (now(), json.dumps(metrics), json.dumps(self.items, ensure_ascii=False),
                         json.dumps(bundles, ensure_ascii=False), json.dumps(validations, ensure_ascii=False), self.run_id))
            con.executemany("""INSERT INTO provenance(run_id, patient_id, resource_type, resource_id, element, source_table,
                               source_column, source_row, raw_value, method, rule_id, confidence, confirmed_by, confirmed_at, detail)
                               VALUES (:run_id,:patient_id,:resource_type,:resource_id,:element,:source_table,:source_column,
                               :source_row,:raw_value,:method,:rule_id,:confidence,:confirmed_by,:confirmed_at,:detail)""",
                            [{**p, "run_id": self.run_id} for p in prov])
        audit("orchestrator", "run_finished", {"run_id": self.run_id, **metrics})
        return {"run_id": self.run_id, "metrics": metrics}


def run_pipeline(allow_llm: bool = True) -> dict:
    return Pipeline(allow_llm=allow_llm).run()


# ---------------------------------------------------------------------- read models
def get_run(run_id: int | None = None) -> dict | None:
    with app_con() as con:
        r = con.execute("SELECT * FROM runs WHERE id=?" if run_id else
                        "SELECT * FROM runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1",
                        (run_id,) if run_id else ()).fetchone()
    if not r:
        return None
    r = dict(r)
    for k in ("metrics", "items", "bundles", "validation"):
        r[k] = json.loads(r[k]) if r[k] else None
    return r


def list_runs() -> list[dict]:
    with app_con() as con:
        out = rows(con, "SELECT id, started_at, finished_at, llm_mode, metrics FROM runs WHERE finished_at IS NOT NULL ORDER BY id")
    for r in out:
        r["metrics"] = json.loads(r["metrics"])
    return out


def board() -> list[dict]:
    """Latest run's items with status refreshed from the current rule store."""
    run = get_run()
    if not run:
        return []
    out = []
    for it in run["items"]:
        it = dict(it)
        if it.get("rule_id"):
            r = rules.get_rule(it["rule_id"])
            if r:
                it["status"] = status_of(r)
                it.update(target_system=r["target_system"], target_code=r["target_code"], target_display=r["target_display"],
                          confidence=r["confidence"], method_now=_method(r))
        out.append(it)
    return out


def review_queue() -> list[dict]:
    items = []
    with app_con() as con:
        rs = rows(con, "SELECT id FROM rules WHERE status='proposed' ORDER BY CASE review WHEN 'needs_review' THEN 0 ELSE 1 END, id")
    for x in rs:
        r = rules.get_rule(x["id"])
        r["label"] = rules.rule_label(r)
        items.append(r)
    return items
