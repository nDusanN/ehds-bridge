"""LLM client: Ollama (temperature 0, JSON-schema output) or deterministic mock (LLM_MODE=mock).

The LLM only CHOOSES among tool-provided candidates or answers 'unsure'. It never invents codes;
the orchestrator enforces this with an anti-hallucination guard.
"""
import json
import re
import time

import httpx

import config
from db import app_con, now
from text_utils import fold

DECISION_SCHEMA = {
    "type": "object",
    "properties": {
        "chosen_code": {"type": ["string", "null"]},
        "system": {"type": "string"},
        "confidence": {"type": "number"},
        "reasoning": {"type": "string"},
        "needs_human": {"type": "boolean"},
    },
    "required": ["chosen_code", "system", "confidence", "reasoning", "needs_human"],
}
EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {"findings": {"type": "array", "items": {"type": "object", "properties": {
        "quote": {"type": "string"}, "substance_text": {"type": "string"}, "negated": {"type": "boolean"},
        "confidence": {"type": "number"}}, "required": ["quote", "substance_text", "negated", "confidence"]}}},
    "required": ["findings"],
}

DECIDE_PROMPT = """You map legacy hospital data to standard terminology codes.
Rules: choose ONLY a code from the CANDIDATES list, or null if none fits. Never invent a code.
If more than one candidate fits equally, or you are not sure, set needs_human=true and confidence < 0.9.
Reply with JSON only: {{"chosen_code": str|null, "system": str, "confidence": 0..1, "reasoning": one sentence, "needs_human": bool}}

SOURCE CONTEXT:
{context}

CANDIDATES ({system}):
{candidates}
"""
EXTRACT_PROMPT = """Extract allergy and intolerance statements from this Serbian clinical history text.
Rules: every finding MUST include "quote": an exact, verbatim substring of the text that supports it.
Do not infer allergies that are not written. If the text says the patient denies allergies, return a finding with negated=true.
If there is no allergy statement, return {{"findings": []}}.
Reply with JSON only: {{"findings": [{{"quote": str, "substance_text": str, "negated": bool, "confidence": 0..1}}]}}

TEXT:
{text}
"""


class LLMClient:
    def __init__(self, run_id: int | None = None):
        self.run_id = run_id
        self.calls = 0
        self.mode = config.LLM_MODE

    # ---- logging ----
    def _log(self, purpose, model, request, response, ms):
        self.calls += 1
        with app_con() as con:
            con.execute("INSERT INTO llm_calls(run_id, ts, purpose, model, request, response, ms) VALUES (?,?,?,?,?,?,?)",
                        (self.run_id, now(), purpose, model, json.dumps(request, ensure_ascii=False)[:4000],
                         json.dumps(response, ensure_ascii=False), ms))

    # ---- ollama ----
    def _ollama(self, prompt: str, schema: dict) -> tuple[dict, str]:
        last_err = None
        for model in [config.OLLAMA_MODEL, *config.OLLAMA_FALLBACK_MODELS]:
            try:
                r = httpx.post(f"{config.OLLAMA_URL}/api/chat", timeout=120, json={
                    "model": model, "stream": False, "format": schema, "options": {"temperature": 0},
                    "messages": [{"role": "user", "content": prompt}]})
                if r.status_code == 404:
                    last_err = f"model {model} not installed"
                    continue
                r.raise_for_status()
                return json.loads(r.json()["message"]["content"]), model
            except (httpx.HTTPError, json.JSONDecodeError, KeyError) as e:
                last_err = str(e)
        raise RuntimeError(f"Ollama unavailable: {last_err}")

    # ---- public API ----
    def decide(self, context: dict, system: str, candidates: list[dict]) -> dict:
        t0 = time.time()
        if self.mode == "ollama":
            cand_txt = "\n".join(f"- {c['code']}: {c['display']}" + (f" (unit {c['unit']})" if c.get("unit") else "")
                                 for c in candidates) or "(none)"
            out, model = self._ollama(DECIDE_PROMPT.format(context=json.dumps(context, ensure_ascii=False, indent=1),
                                                          system=system, candidates=cand_txt), DECISION_SCHEMA)
        else:
            out, model = mock_decide(context, system, candidates), "mock"
        self._log("decide", model, {"context": context, "candidates": [c["code"] for c in candidates]}, out,
                  int((time.time() - t0) * 1000))
        return out

    def extract_allergies(self, text: str) -> dict:
        t0 = time.time()
        if self.mode == "ollama":
            out, model = self._ollama(EXTRACT_PROMPT.format(text=text), EXTRACT_SCHEMA)
        else:
            out, model = mock_extract(text), "mock"
        self._log("extract_allergies", model, {"text": text}, out, int((time.time() - t0) * 1000))
        return out


# ---------------- mock: canned, deterministic decisions ----------------
CANNED = {
    ("loinc", "hba1c"): ("4548-4", 0.86, "Two HbA1c LOINC candidates (generic and HPLC); method not stated, so a human should confirm."),
    ("loinc", "glu"): ("14749-6", 0.93, "GLU is glucose; dominant unit mmol/L matches Moles/volume in serum/plasma; mg/dL rows are convertible."),
    ("loinc", "krea"): ("14682-9", 0.95, "KREA is creatinine reported in µmol/L, matching Moles/volume in serum/plasma."),
    ("loinc", "xyz12"): (None, 0.0, "No candidate matches local code XYZ12 or its label 'Spec. test 12'."),
    # deliberately hallucinated code to demonstrate the anti-hallucination guard
    ("atc", "brufen"): ("M01AE51", 0.92, "Brufen is an ibuprofen brand."),
}


def mock_decide(context: dict, system: str, candidates: list[dict]) -> dict:
    key = (system, fold(context.get("source_value", "")).strip())
    if key in CANNED:
        code, conf, why = CANNED[key]
        return {"chosen_code": code, "system": system, "confidence": conf, "reasoning": why,
                "needs_human": code is None or conf < 0.9}
    if candidates and candidates[0]["score"] >= 0.85:
        top = candidates[0]
        tie = len(candidates) > 1 and candidates[1]["score"] >= top["score"] - 0.02 and candidates[1]["display"] != top["display"]
        conf = round(min(0.97, 0.72 + 0.25 * top["score"]) - (0.15 if tie else 0), 2)
        return {"chosen_code": top["code"], "system": system, "confidence": conf,
                "reasoning": f"'{context.get('source_value')}' matches '{top['display']}'" + (" but another candidate is equally close." if tie else "."),
                "needs_human": tie}
    return {"chosen_code": None, "system": system, "confidence": 0.2,
            "reasoning": "No candidate is a clear match.", "needs_human": True}


_ALLERGY_RE = re.compile(r"(alergi\w*|preosetljiv\w*)\s+na\s+([\wčćžšđ]+)", re.IGNORECASE)
_NEG_RE = re.compile(r"negira\s+alergij\w*(?:\s+na\s+lekove)?", re.IGNORECASE)


def mock_extract(text: str) -> dict:
    findings = []
    for m in _NEG_RE.finditer(text):
        findings.append({"quote": m.group(0), "substance_text": "lekovi" if "lek" in m.group(0).lower() else "",
                         "negated": True, "confidence": 0.9})
    for m in _ALLERGY_RE.finditer(text):
        if any(m.start() >= text.find(f["quote"]) and m.end() <= text.find(f["quote"]) + len(f["quote"]) for f in findings):
            continue
        findings.append({"quote": m.group(0), "substance_text": m.group(2), "negated": False, "confidence": 0.88})
    return {"findings": findings}
