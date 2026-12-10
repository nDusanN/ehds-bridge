# EHDS Bridge

AI-assisted mapping of legacy HIS data to HL7 FHIR (IPS Patient Summary), with **learned deterministic rules**.
A local LLM proposes mappings using terminology tools, a human confirms anything uncertain, and every
confirmation becomes a rule. After setup, production runs on rules only, so **the model never sees patient data in production**.

Context: from 26 March 2029, EHDS Regulation (EU) 2025/327 requires EHR systems placed on the EU market to
import and export the European format (EEHRxF, FHIR-based; first the Patient Summary and ePrescription).

> Synthetic data only. No real patients, no cloud LLM, no authentication.

## Run

```bash
make dev                 # creates .venv, installs deps, seeds legacy DB, serves http://localhost:8000
```

- `LLM_MODE=mock` (default): canned, deterministic decisions. The demo works with no model.
- `make ollama` (`LLM_MODE=ollama`): Ollama at `localhost:11434`, model `qwen2.5:7b-instruct`, temperature 0,
  JSON-schema output. Fallbacks, tried in order: `qwen2.5-coder:7b`, `llama3.1:8b`, `llama3:latest` (`OLLAMA_FALLBACK_MODELS`).
- `AUTO_ACCEPT=true`: LLM proposals with confidence ≥ 0.9 that pass the guard are confirmed by policy
  (`confirmed_by = policy:auto-accept>=0.9`). The default is off, so a human confirms every proposal.
- `make test`: unit tests (dosage parser, units, terminology, normalizer) plus an end-to-end acceptance test.
- `make reset`: clears the rule store, runs and audit log. The UI also has a **Reset demo** button.
- `make mcp`: MCP server on stdio. Try `npx @modelcontextprotocol/inspector .venv/bin/python backend/mcp_server.py`.

### HL7 FHIR Validator (optional)
Put `validator_cli.jar` (from the hapifhir/org.hl7.fhir.core GitHub releases) in `tools/`, or set `VALIDATOR_JAR`.
With Java available it runs as a subprocess: `-version 4.0.1 -ig $IPS_IG` (default `hl7.fhir.uv.ips#2.0.0`; check the current IPS package version).
Without it, validation is structural (`fhir.resources`) plus our own IPS/EHDS checks. Each Bundle shows which validators ran.

## Architecture

```
 legacy_his.sqlite ──► Orchestrator (controlled pipeline, not a free agent loop)
                        │
                        ├─1─ Rule store (SQLite `rules`)  ── confirmed / rejected rule? ──► use it (no LLM)
                        ├─2─ Deterministic tools: normalizer (E119→E11.9), lookup_code, dosage parser,
                        │                         unit converter, allergy keyword gate
                        ├─3─ LLM only for uncovered values:
                        │      search_terminology ─► candidates ─► LLM picks one or "unsure"
                        │      ─► guard: code must be a candidate AND pass lookup_code
                        │      free text: LLM must return a verbatim quote, or the finding is dropped
                        ├─4─ Review queue (human) ── Confirm / Edit / Reject ──► rule (exact | normalized | regex)
                        └─5─ IPS Bundle builder ─► validation (structural + HL7 CLI if present + own checks)
                                                   └─► provenance + audit log ─► conformity report

 tools.py = one implementation ──► in-process (orchestrator, API)
                                └─► mcp_server.py (MCPServer / FastMCP)   confirm_rule deliberately NOT exposed
```

| File | Role |
| --- | --- |
| `backend/app.py` | FastAPI routes, serves the UI at `/` |
| `backend/orchestrator.py` | rules → tools → LLM → review → Bundles, run metrics, provenance |
| `backend/rules.py` | rule store, normalizer, learned regex from quotes |
| `backend/dosage.py` | deterministic dosage parser → FHIR `Dosage` |
| `backend/terminology.py` | local CSV terminology, fuzzy search, `lookup_code` |
| `backend/units.py` | UCUM-style unit normalization and conversion |
| `backend/fhir_builder.py` | IPS document Bundle builder |
| `backend/validation.py` | structural, HL7 CLI, own IPS/EHDS checks |
| `backend/llm.py` | Ollama client + mock |
| `backend/export.py` | ConceptMaps, rules JSON, StructureMap (FML), conformity report |
| `backend/mcp_server.py` | MCP server over the same tools |
| `backend/seed_legacy.py` | creates the synthetic legacy DB |
| `frontend/` | plain HTML/JS/CSS UI (no build step) |

### Exports
- `GET /api/export/conceptmaps`: one FHIR ConceptMap per (source column, target system); rejected values are `unmatched`.
- `GET /api/export/rules`: JSON rule file (confirmed and rejected rules, with evidence).
- `GET /api/export/structuremap`: FHIR Mapping Language text for the table → resource mappings (stretch goal, template-based).
- `GET /report`: conformity report (validator results per Bundle, rules with provenance, counts, value-level provenance, audit log).

## Demo script

1. **Source**: show the schema notes and tables: Serbian column names, local codes (`HBA1C`, `XYZ12`), `2×1`, an empty `jmbg`.
2. Click **Analyze**. The **Mapping board** shows diagnoses mapped by normalizer + `lookup_code` (`E119 → E11.9`), dosages
   by the parser, and drugs/labs as LLM proposals. Amber items go to the review queue.
3. **Review queue**:
   - `HBA1C → LOINC 4548-4` (confidence 0.86: two HbA1c codes are candidates). Click **Confirm**. Toast: *Rule saved: LegacyHIS · lab_nalaz.lokalna_sifra · HBA1C → LOINC 4548-4*.
   - `Brufen`: the mock LLM returned `M01AE51`, which is not among the tool candidates. The guard discards it. Pick `M01AE01` and click **Save as rule**.
   - `XYZ12`: no candidate fits. Click **Reject**. It is never mapped.
   - `tbl`: the parser cannot parse it. Enter 1 tablet, once per day, and save (or choose "keep text only").
   - The allergy `"alergičan na penicilin"` shows its source quote. Confirm it, and it becomes a learned regex rule. Do the same for `"Negira alergije na lekove"`.
   - **Confirm N high-confidence proposals (≥ 0.9)** for the rest.
4. **Output**: click **Generate Bundles (rules only, no LLM)**. All 5 Bundles are valid. Jelena (patient #2) has the JMBG warning, and her
   Bundle is still produced. She has no allergy mention, so her Bundle has only IPS *"No information about allergies"*, never an invented allergy.
5. **Run comparison**: click **Run again**. **LLM calls 18 → 0**, auto-mapped 55% → 97%, items needing review 17 → 0, validation errors 2 → 0.
6. **Conformity report**: open it.

## Design decisions and open points

- **Rules first, LLM second.** Rules match `exact`, `normalized` (trim, case-fold, diacritics, `×`→`x`) or `regex` (learned from a confirmed quote).
  Proposed rules are reused across runs: the LLM is never asked twice about the same value.
- **Only confirmed rules feed the output.** Pending items are excluded and listed as warnings. A pending allergy statement is an
  **error**: the Bundle is not final, because "no information" would be misleading.
- **Diagnoses** already in ICD-10 are mapped deterministically (normalizer + `lookup_code`), with no LLM. Condition.code uses ICD-10;
  IPS prefers SNOMED CT, and an ICD-10 → SNOMED ConceptMap is future work.
- **Allergies** come only from `anamneza`. A keyword gate (`alergi…`, `preosetljiv…`) decides whether the text needs extraction.
  Texts without allergy wording get IPS `no-allergy-info`, never "no known allergies". The LLM must quote the source verbatim.
  Each confirmed quote becomes a regex rule, so run 2 needs no LLM. Free-text findings always go to a human, whatever the confidence.
  Open point: a text with allergy wording where the LLM finds nothing goes back to the LLM on every run (no "reviewed text" ledger yet).
- **Unparseable dosage** (`tbl`) keeps `Dosage.text` only until a human adds structure. No structure is ever invented.
- **Units**: lab rules carry a target unit taken from the LOINC table (e.g. `14749-6` → `mmol/L`). Values in other units are converted
  (`160 mg/dL → 8.88 mmol/L`), and the source value is kept in `Observation.note`.
- **Missing JMBG** is a warning. `Patient.identifier` is simply omitted. The identifier system URI is a placeholder.
- **FHIR version**: resources are built and structurally validated with `fhir.resources` **R4B** models (no separate R4 package in v8).
  The resources used are R4-compatible. Target profile: IPS (`hl7.fhir.uv.ips`). Production target: **HL7 Europe Patient Summary (EEHRxF)**.
- **Terminology**: small curated CSV subsets in `backend/data/terminology/`. Production would use a real terminology server:
  **Snowstorm** for SNOMED CT, **HAPI FHIR** for LOINC/ATC/ICD-10 with `$lookup` / `$translate`. Verify the SNOMED codes against a release before production use.
- **Persistence**: plain `sqlite3` instead of SQLModel (fewer moving parts in 5 hours). Python 3.12 is used; 3.11 works too.
- **Frontend**: plain HTML/JS instead of React + Vite, so there is one command and no build step.
- **MCP**: the installed SDK is `mcp` 2.x, where `FastMCP` is renamed `MCPServer`.
- **Privacy**: the LLM sees column context, sample values and candidates during setup. In ollama mode everything stays on the local machine.
