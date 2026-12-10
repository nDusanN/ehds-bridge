"""The tool functions (one implementation). Used in-process by the orchestrator/API and exposed via MCP."""
from db import legacy_con, rows
from dosage import parse_dosage  # noqa: F401  (re-exported tool)
from rules import propose_rule as _propose_rule, translate_local_code  # noqa: F401
from terminology import lookup_code, search_terminology  # noqa: F401
from units import convert_unit  # noqa: F401
from validation import validate_fhir  # noqa: F401

TABLES = ("pacijent", "dijagnoza", "lab_nalaz", "terapija", "anamneza")


def inspect_schema() -> dict:
    out = {}
    with legacy_con() as con:
        for t in TABLES:
            cols = rows(con, f"PRAGMA table_info({t})")
            out[t] = {"row_count": con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], "columns": []}
            for c in cols:
                vals = [r[0] for r in con.execute(f"SELECT DISTINCT {c['name']} FROM {t} LIMIT 6").fetchall()]
                out[t]["columns"].append({"name": c["name"], "type": c["type"], "sample_values": vals})
    return out


def sample_rows(table: str, n: int = 5) -> list[dict]:
    if table not in TABLES:
        raise ValueError(f"unknown table {table}")
    with legacy_con() as con:
        return rows(con, f"SELECT * FROM {table} LIMIT ?", (max(1, min(int(n), 20)),))


def propose_rule(source_table: str, source_column: str, source_value: str, target_system: str, target_code: str,
                 confidence: float, evidence: str = "") -> dict:
    """External agents may PROPOSE a rule (validated against the terminology). Confirmation is human-only, via the UI."""
    lk = lookup_code(target_system, target_code)
    if not lk["found"]:
        return {"ok": False, "error": f"{target_code} does not exist in {target_system}; codes must come from search_terminology"}
    rid = _propose_rule(source_table=source_table, source_column=source_column, source_value=source_value,
                        target_system=lk["system"], target_code=lk["code"], target_display=lk["display"],
                        confidence=confidence, created_by="llm:mcp-agent", review="needs_review",
                        evidence={"reasoning": evidence})
    return {"ok": True, "rule_id": rid, "status": "proposed", "note": "a human must confirm it in the review queue"}
