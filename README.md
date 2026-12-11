# EHDS Bridge

### Legacy hospital data → HL7 FHIR Patient Summary. AI proposes, a human confirms, the system remembers.

🏆 **1st place, HTEC MED AI FirstAid Hackathon**, Interoperability of Health Systems challenge.

**AI learns once, then steps aside.** EHDS Bridge connects read-only to the database of an existing hospital information system. It learns how that hospital's local codes translate into international standards (LOINC, SNOMED CT, ICD-10, ATC, UCUM) and emits a validated **HL7 FHIR IPS Patient Summary**. Every mapping a human confirms becomes a deterministic rule. After setup, production runs on rules only: **the model never sees a patient**.

| | |
|---|---|
| **0** | hallucinated codes on real hospital data (MIMIC-III) |
| **93.5 %** | correct code found among candidates by hybrid vector + lexical retrieval |
| **93 %** | precision when the LLM answers (open-source Qwen2.5-32B) |
| **18 → 0** | LLM calls from the first run to the second: confirmations become rules |
| **5 / 5** | valid FHIR IPS documents in the end-to-end demo |
| **~45 → ~9 days** | estimated mapping effort per new hospital site |

▶ **[Product demo (51 s)](docs/EHDS_Bridge_demo_51s.mp4)** · [full walkthrough (2 min)](docs/EHDS_Bridge_demo.mp4)

---

## Why now

From **26 March 2029**, under the European Health Data Space Regulation ([(EU) 2025/327](https://eur-lex.europa.eu/eli/reg/2025/327/oj)), an EHR system may be placed on the EU market only if it exports the **Patient Summary and ePrescription** in the European format (EEHRxF, built on HL7 FHIR). Lab results, discharge reports and imaging follow in 2031. The deadline is the same in all 27 member states.

The FHIR format is the easy part. The hard part is **what goes inside it**:

- Every hospital has its own local codes. One real hospital lab dictionary (MIMIC-III) holds **753 distinct tests**, and 22 % of them had no LOINC code even after expert mapping.
- Dosage is free text (`2×1`, `1-0-1`, `po potrebi`), and allergies live only in narrative history.
- Today engineers map this by hand, code by code, and **repeat the work for every installation**. A vendor with 30 hospitals does the same job 30 times.

## How it works

```
 Legacy HIS DB (read-only)
        │
        ▼
 1. Rules ──────────── already decided? → apply it, no AI
 2. Deterministic tools ─ ICD-10 normalizer (E119 → E11.9), dosage parser, UCUM units, keyword gate
 3. Constrained AI ───── hybrid retrieval finds candidates → LLM picks ONE from the list, or says "unsure"
                          free text: every finding must carry a verbatim quote from the source
 4. Guards ───────────── candidate-only · code exists · unit plausibility · FHIR structure · IPS/EHDS rules
 5. Human in the loop ── confirm / edit / reject → every confirmation becomes a deterministic rule
        │
        ▼
 FHIR IPS document via GET /fhir/Patient/{id}/$summary
 + value-level provenance + ConceptMap / StructureMap export + conformity report for the CE technical file
```

The AI is **not a free agent**. The orchestrator drives a fixed pipeline, and the LLM is a constrained classifier. It receives the source context (table, column, value, units, sample values) and about 20 candidates from the official code system, then returns strict JSON: one code from the list, or `null`. Anything outside the list is discarded.

### Five layers of verification, each added after we saw a real failure

| Layer | Checks | Why it exists |
|---|---|---|
| Candidate guard | the chosen code must be one of the retrieved candidates | LLMs invent codes that look real |
| Code lookup | the code exists in the terminology, with its official display | a plausible code is not a valid code |
| Unit plausibility | the LOINC unit matches the dominant source unit | the real model picked a mg/dL code for mmol/L glucose |
| FHIR structure | `fhir.resources` R4B models | the output must open in any FHIR system |
| IPS / EHDS rules | mandatory sections, IPS absent-unknown codes, identifier warnings; HL7 Validator with the IPS IG | the document must follow the EEHRxF base profile |
| + verbatim quote | free-text findings must quote the source exactly | no quote, no finding: no invented allergies |

## Technology

| Area | Choice |
|---|---|
| LLM | **Qwen2.5-32B-Instruct** (open weights) via Ollama, on-prem or on an EU GPU; temperature 0, JSON-schema output; used only during setup |
| Retrieval | **Hybrid search**: lexical scoring + **bge-m3** multilingual embeddings, merged with Reciprocal Rank Fusion |
| Terminologies | **LOINC** (labs), **SNOMED CT** (allergies), **ICD-10** (diagnoses), **ATC** (medications), **UCUM** (units), IPS absent-unknown |
| Standards | **HL7 FHIR R4**, **IPS 2.0** (`hl7.fhir.uv.ips`), standard `$summary` operation, FHIR **ConceptMap** + **StructureMap (FML)** export |
| Agent interface | **MCP server** with 9 tools; rule confirmation is deliberately not exposed |
| Stack | Python 3.12, FastAPI, SQLite rule store, `fhir.resources`, NumPy, plain HTML/JS UI |

**MCP tools:** `inspect_schema`, `sample_rows`, `search_terminology`, `lookup_code`, `translate_local_code`, `convert_unit`, `parse_dosage`, `validate_fhir`, `propose_rule`. A vendor engineer can map a new table from their own AI assistant (Claude, Cursor) with the same guards. Only a human confirms a rule.

## Evaluation

| Test | Result |
|---|---|
| **Retrieval on real hospital data** (MIMIC-III demo v1.4 `D_LABITEMS`, 585 lab tests with expert LOINC codes) | correct code in top 20: lexical 73 % → improved scoring 84 % → **hybrid 93.5 %** |
| **LLM on real hospital data** (Qwen2.5-32B on GPU, 150 random tests) | answers 80.7 %, **precision 93.4 % when it answers**, **0 hallucinated codes**, 90.4 % correct when the true code is among candidates |
| **End-to-end estimate** (hybrid retrieval × model choice) | **~84 %** correct; the rest goes to human review, nothing enters silently |
| **End-to-end pipeline**, run 1 → run 2 | LLM calls 18 → 0 · rule coverage 55 % → 97 % · review items 17 → 0 · validation errors 2 → 0 · 5/5 valid Bundles |
| **Automated tests** (12, pytest) | no code without confirmation, unknown codes never mapped, allergies only with a quote and never invented, unparseable dosage goes to a human, missing national ID is a warning, run 2 makes zero LLM calls |
| **UI end-to-end** (Playwright, scripted walkthrough) | full flow recorded three times without a failure |

Development was measurement-driven: vector search was added when lexical retrieval missed, and the unit check was added when the real model confused mmol/L and mg/dL.

## Business

**Primary buyer: EHR vendors with 20+ hospital installations.** Without EEHRxF export they cannot sell in the EU after March 2029. Sold as a B2B license, with no public tenders. **First market: Croatia**: an EU member, so the deadline applies, and a [SNOMED International member since 2023](https://www.snomed.org/news/croatia-prioritizes-the-quality-and-structure-of-ehealth-data-with-snomed-membership-), so SNOMED CT is covered by the national license. Expansion into Central and Eastern Europe follows.

**One engine, many markets.** The core is universal: it turns any heterogeneous clinical record into a standard, validated FHIR document with provenance. The EHDS migration is the first use case, not the only one.

| Market | The problem today | What EHDS Bridge does |
|---|---|---|
| **Medical tourism** | Türkiye earned about **$3 billion** from roughly **1.5 million** foreign patients in 2024 ([Trade Ministry, via Türkiye Today](https://www.turkiyetoday.com/lifestyle/15-million-health-tourists-visited-turkiye-last-year-generating-3-billion-in-revenue-3203166)). Records arrive from dozens of countries in incompatible formats and codes. | One intake pipeline: any source record becomes a standard Patient Summary before the patient arrives. |
| **Fertility (IVF) tourism** | Spain and Czechia are leading European destinations. In Czechia about **one third of IVF cycles** are for foreign couples ([The Conversation](https://theconversation.com/a-look-inside-the-czech-republics-booming-fertility-holiday-industry-52425)), and the global market is about **$1.6 billion** (2024, [Grand View Research](https://www.grandviewresearch.com/industry-analysis/fertility-tourism-market-report)). | Structured, coded medical history from the patient's home clinic, in every language and format. |
| **Clinical trials** | A Phase III oncology trial collects about **10,000 data points per patient**, much of it re-keyed by hand from the hospital record, and **more than half** of trial data is duplicated between EHR and research systems ([Applied Clinical Trials](https://www.appliedclinicaltrialsonline.com/view/scaling-esource-enabled-clinical-trials-hospital-perspectives)). Automating EHR-to-EDC transfer is estimated to save **about $15,000 per patient** ([Applied Clinical Trials](https://www.appliedclinicaltrialsonline.com/view/advances-in-esource-interoperability-between-ehr-and-edc)). | Hospital data mapped once to standard codes, with a verbatim source quote for every value. That is source-data verification built in. |
| **Travel insurance** | An insurer handling a claim abroad needs the patient's history from the home hospital, fast and in a readable form. | **Pay-per-report**: a coded, validated Patient Summary from the home hospital, delivered per claim. |

**Privacy by design.** Everything runs inside the customer's infrastructure: software, rule store and open-weights model. Code mapping needs only the list of distinct local codes, not patient records. FHIR documents are generated on request.

---

## Run it

```bash
make dev                 # creates .venv, installs deps, seeds the demo DB, serves http://localhost:8000
```

- `LLM_MODE=mock` (default): deterministic decisions; the demo runs offline with no model.
- `LLM_MODE=ollama OLLAMA_URL=http://localhost:11434 make dev`: real model (`qwen2.5:32b-instruct` by default; fallbacks via `OLLAMA_FALLBACK_MODELS`).
- `AUTO_ACCEPT=true`: proposals with confidence ≥ 0.9 that pass every guard are confirmed by policy. Off by default.
- `make test`: unit tests plus an end-to-end acceptance test. `make reset`: clears rules, runs and audit log.
- `make mcp`: MCP server on stdio (`npx @modelcontextprotocol/inspector .venv/bin/python backend/mcp_server.py`).
- Benchmark: `benchmark/mimic_lab_benchmark.py` (download MIMIC-III demo v1.4 into `benchmark/data/` first).

**HL7 FHIR Validator:** put `validator_cli.jar` in `tools/` or set `VALIDATOR_JAR`. It runs with `-version 4.0.1 -ig hl7.fhir.uv.ips#2.0.0`.

### API

| Endpoint | What it returns |
|---|---|
| `GET /fhir/Patient/{id}/$summary` | IPS document Bundle built from confirmed rules only (422 if not final) |
| `POST /api/run` | analyze the source: rules → tools → AI → review queue |
| `GET /api/export/conceptmaps` | one FHIR ConceptMap per source column and target system |
| `GET /api/export/structuremap` | FHIR Mapping Language (FML) for table → resource mappings |
| `GET /api/export/rules` | rule file with evidence (who confirmed what, and why) |
| `GET /report` | conformity report: validation per Bundle, value-level provenance, audit log |

### Code map

| File | Role |
| --- | --- |
| `backend/orchestrator.py` | pipeline: rules → tools → LLM → review → Bundles, metrics, provenance |
| `backend/rules.py` | rule store, ICD-10 normalizer, regex rules learned from quotes |
| `backend/terminology.py` · `vector_index.py` | terminology search, `lookup_code`, bge-m3 index, RRF |
| `backend/llm.py` | Ollama client (JSON schema, temperature 0) and deterministic mock |
| `backend/dosage.py` · `units.py` | dosage parser → FHIR `Dosage`; UCUM normalization and conversion |
| `backend/fhir_builder.py` · `validation.py` | IPS document builder; structural, HL7 CLI and IPS/EHDS checks |
| `backend/export.py` | ConceptMap, StructureMap (FML), rules JSON, conformity report |
| `backend/mcp_server.py` · `tools.py` | MCP server over the same tool implementations |
| `frontend/` | review UI, plain HTML/JS, no build step |
| `benchmark/` | MIMIC-III benchmark, LOINC name fetcher, ROI model |

## Roadmap

Pilot with two EHR vendors in Croatia (labs, medications and diagnoses on their real data). Then: full LOINC and SNOMED CT behind a FHIR terminology server (`$lookup`, `$validate-code`, `$translate`), connectors for MSSQL, Oracle and PostgreSQL, automatic schema profiling, cross-site rule sharing, the HL7 Europe Patient Summary profile, extraction of past illnesses, procedures and devices from free text, document intake (PDF and scans via OCR), and authentication, roles and encryption.

## Data and licenses

The demo database is synthetic: no real patients. The benchmark uses the open-access MIMIC-III Clinical Database Demo v1.4 lab dictionary only; it is not redistributed here. The repository contains small example subsets of terminology codes. LOINC® is a registered trademark of Regenstrief Institute, Inc.; SNOMED CT® content is © SNOMED International and requires a license for production use; ICD-10 and ATC are maintained by the WHO.
