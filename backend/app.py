"""FastAPI routes for EHDS Bridge."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
import export
import orchestrator
import rules
import tools
from db import audit, reset_app_db
from validation import hl7_validator_available

app = FastAPI(title="EHDS Bridge", version="0.1")
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"


class RunReq(BaseModel):
    allow_llm: bool = True


class ConfirmReq(BaseModel):
    target_code: str | None = None
    target_system: str | None = None
    payload: dict | None = None
    source_value: str | None = None
    actor: str = "reviewer@vendor"


class RejectReq(BaseModel):
    reason: str = ""
    actor: str = "reviewer@vendor"


@app.get("/api/status")
def status():
    return {"llm_mode": config.LLM_MODE, "model": config.OLLAMA_MODEL if config.LLM_MODE == "ollama" else "mock",
            "auto_accept": config.AUTO_ACCEPT, "threshold": config.AUTO_ACCEPT_THRESHOLD,
            "hl7_validator": hl7_validator_available(), "ips_ig": config.IPS_IG}


@app.get("/api/schema")
def schema():
    notes = (config.DATA / "schema_notes.md").read_text(encoding="utf-8")
    return {"schema": tools.inspect_schema(), "samples": {t: tools.sample_rows(t, 12) for t in tools.TABLES}, "notes": notes}


@app.post("/api/run")
def run(req: RunReq):
    try:
        return orchestrator.run_pipeline(allow_llm=req.allow_llm)
    except RuntimeError as e:
        raise HTTPException(503, str(e))


@app.get("/api/runs")
def runs():
    return orchestrator.list_runs()


@app.get("/api/board")
def board():
    return orchestrator.board()


@app.get("/api/review")
def review():
    return orchestrator.review_queue()


@app.post("/api/rules/{rule_id}/confirm")
def confirm(rule_id: int, req: ConfirmReq):
    try:
        r = rules.confirm_rule(rule_id, actor=req.actor, target_code=req.target_code, target_system=req.target_system,
                               payload=req.payload, source_value=req.source_value)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"rule": r, "toast": f"Rule saved: {rules.rule_label(r)}"}


@app.post("/api/rules/{rule_id}/reject")
def reject(rule_id: int, req: RejectReq):
    r = rules.reject_rule(rule_id, actor=req.actor, reason=req.reason)
    return {"rule": r, "toast": f"Rule saved: {rules.rule_label(r)}"}


@app.post("/api/rules/confirm-proposals")
def confirm_high_confidence(req: RejectReq):
    done = []
    for r in orchestrator.review_queue():
        if r["review"] == "auto":
            done.append(rules.rule_label(rules.confirm_rule(r["id"], actor=req.actor)))
    audit(req.actor, "bulk_confirm", {"count": len(done)})
    return {"confirmed": done, "toast": f"{len(done)} high-confidence proposals confirmed as rules"}


@app.get("/api/rules")
def list_rules():
    return [r | {"label": rules.rule_label(r)} for r in rules.list_rules()]


@app.get("/api/output")
def output():
    run = orchestrator.get_run()
    if not run:
        return {"run_id": None, "bundles": {}, "validation": {}}
    return {"run_id": run["id"], "bundles": run["bundles"], "validation": run["validation"], "metrics": run["metrics"]}


@app.get("/fhir/Patient/{patient_id}/$summary")
def ips_summary(patient_id: str):
    """IPS $summary operation: Patient Summary Bundle built from confirmed rules only (no LLM)."""
    p = orchestrator.Pipeline(allow_llm=False)
    p.analyze()
    bundles, validations, _ = p.build()
    if patient_id not in {str(k) for k in bundles}:
        raise HTTPException(404, "patient not found")
    pid = next(k for k in bundles if str(k) == patient_id)
    if not validations[pid]["valid"]:
        raise HTTPException(422, {"message": "Bundle not final", "issues": validations[pid]["errors"]})
    return JSONResponse(bundles[pid], media_type="application/fhir+json")


@app.get("/api/terminology/search")
def term_search(system: str, text: str, k: int = 8):
    return tools.search_terminology(system, text, k)


@app.get("/api/export/conceptmaps")
def conceptmaps():
    return JSONResponse({"resourceType": "Bundle", "type": "collection",
                         "entry": [{"resource": cm} for cm in export.concept_maps()]})


@app.get("/api/export/rules")
def rules_file():
    return export.rules_json()


@app.get("/api/export/structuremap", response_class=PlainTextResponse)
def structuremap():
    return export.structure_map_fml()


@app.get("/report", response_class=HTMLResponse)
def report():
    return export.conformity_report()


@app.post("/api/reset")
def reset():
    reset_app_db()
    audit("demo", "reset", "rule store and runs cleared")
    return {"ok": True}


@app.get("/")
def index():
    return RedirectResponse("/ui/index.html")


app.mount("/ui", StaticFiles(directory=FRONTEND), name="ui")
