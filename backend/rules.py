"""Rule store + normalizer. Rules first, LLM second."""
import json
import re

import terminology
from config import SOURCE_SYSTEM
from db import app_con, audit, now, rows
from dosage import summarize_payload
from text_utils import fold


# ---------- normalizer ----------
def normalize(value: str) -> str:
    """trim, collapse spaces, × / X between digits -> x, case-fold, strip diacritics."""
    v = re.sub(r"(?<=\d)\s*[×xX*]\s*(?=\d)", "x", (value or "").strip())
    return fold(v)


def normalize_icd10(code: str) -> str:
    c = re.sub(r"\s+", "", (code or "")).upper()
    m = re.fullmatch(r"([A-Z]\d{2})\.?(\d{1,2})?", c)
    if not m:
        return c
    return m.group(1) + ("." + m.group(2) if m.group(2) else "")


def regex_from_quote(quote: str) -> str:
    """Learned deterministic pattern from a confirmed quote: literal, whitespace/case tolerant."""
    parts = [re.escape(p) for p in quote.strip().split()]
    return r"(?i)" + r"\s+".join(parts)


# ---------- store ----------
def _decode(r: dict) -> dict:
    for k in ("payload", "evidence"):
        if r.get(k):
            try:
                r[k] = json.loads(r[k])
            except (TypeError, ValueError):
                pass
    return r


def get_rule(rule_id: int) -> dict | None:
    with app_con() as con:
        r = con.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
    return _decode(dict(r)) if r else None


def list_rules(status: str | None = None) -> list[dict]:
    with app_con() as con:
        if status:
            rs = rows(con, "SELECT * FROM rules WHERE status=? ORDER BY id", (status,))
        else:
            rs = rows(con, "SELECT * FROM rules ORDER BY id")
    return [_decode(r) for r in rs]


def find_rule(table: str, column: str, value: str, statuses=("confirmed",)) -> dict | None:
    """Exact, then normalized match for a source value."""
    q = ",".join("?" * len(statuses))
    with app_con() as con:
        cands = rows(con, f"SELECT * FROM rules WHERE source_table=? AND source_column=? AND match_type IN ('exact','normalized') "
                          f"AND status IN ({q}) ORDER BY CASE status WHEN 'confirmed' THEN 0 WHEN 'rejected' THEN 1 ELSE 2 END, id DESC",
                     (table, column, *statuses))
    for r in cands:
        if r["match_type"] == "exact" and r["source_value"] == value:
            return _decode(r)
    nv = normalize(value)
    for r in cands:
        if r["match_type"] == "normalized" and r["source_value"] == nv:
            return _decode(r)
    return None


def regex_rules(table: str, column: str, statuses=("confirmed",)) -> list[dict]:
    q = ",".join("?" * len(statuses))
    with app_con() as con:
        return [_decode(r) for r in rows(con, f"SELECT * FROM rules WHERE source_table=? AND source_column=? AND match_type='regex' "
                                              f"AND status IN ({q}) ORDER BY id", (table, column, *statuses))]


def translate_local_code(source_system: str, local_code: str, table: str | None = None, column: str | None = None) -> dict | None:
    """Return a confirmed rule for a local code, else None. source_system may be 'LegacyHIS:table.column'."""
    if ":" in source_system and not table:
        _, tc = source_system.split(":", 1)
        table, column = tc.split(".", 1)
    if not table:
        for t, c in (("lab_nalaz", "lokalna_sifra"), ("terapija", "lek_naziv"), ("dijagnoza", "sifra_mkb")):
            r = find_rule(t, c, local_code)
            if r:
                return r
        return None
    return find_rule(table, column, local_code)


def propose_rule(*, source_table, source_column, source_value, match_type="normalized", target_resource=None,
                 target_path=None, target_system=None, target_code=None, target_display=None, unit_transform=None,
                 payload=None, confidence=None, created_by="llm", review="needs_review", evidence=None,
                 status="proposed", confirmed_by=None) -> int:
    sv = normalize(source_value) if match_type == "normalized" else source_value
    evidence = {"source_raw": source_value.strip(), **(evidence or {})}
    with app_con() as con:
        cur = con.execute(
            """INSERT INTO rules(source_system, source_table, source_column, match_type, source_value, target_resource,
               target_path, target_system, target_code, target_display, unit_transform, payload, status, review, confidence,
               created_by, confirmed_by, confirmed_at, evidence, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (SOURCE_SYSTEM, source_table, source_column, match_type, sv, target_resource, target_path, target_system,
             target_code, target_display, unit_transform, json.dumps(payload, ensure_ascii=False) if payload is not None else None,
             status, review, confidence, created_by, confirmed_by, now() if confirmed_by else None,
             json.dumps(evidence, ensure_ascii=False) if evidence is not None else None, now()))
        rid = cur.lastrowid
    audit(created_by, f"rule_{status}", {"rule_id": rid, "source": f"{source_table}.{source_column}", "value": source_value,
                                         "target": f"{target_system or ''} {target_code or ''}".strip(), "confidence": confidence})
    return rid


def rule_label(r: dict) -> str:
    ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
    shown = ev.get("quote") or ev.get("source_raw") or r["source_value"]
    src = f"{r['source_system']} · {r['source_table']}.{r['source_column']} · {shown}"
    if r["status"] == "rejected":
        return f"{src} → not mapped (rejected)"
    if r.get("target_code"):
        try:
            sysname = terminology.LABEL[terminology.system_key(r["target_system"])]
        except ValueError:
            sysname = r["target_system"]
        return f"{src} → {sysname} {r['target_code']}"
    if isinstance(r.get("payload"), dict) and r["target_resource"] == "Dosage":
        return f"{src} → Dosage: {summarize_payload(r['payload'])}"
    return src


def confirm_rule(rule_id: int, actor: str = "human", target_code: str | None = None, target_system: str | None = None,
                 payload: dict | None = None, source_value: str | None = None) -> dict:
    """Human confirmation (optionally with edits). Codes are re-checked against the terminology."""
    r = get_rule(rule_id)
    if not r:
        raise ValueError("rule not found")
    code = target_code if target_code is not None else r["target_code"]
    system = target_system or r["target_system"]
    display = r["target_display"]
    if r["target_resource"] != "Dosage":
        if not code:
            raise ValueError("a target code is required to confirm; use reject to leave the value unmapped")
        lk = terminology.lookup_code(system, code)
        if not lk["found"]:
            raise ValueError(f"code {code} does not exist in {system}")
        system, display = lk["system"], lk["display"]
    else:
        if payload is None and not r.get("payload"):
            raise ValueError("structured dosage required")
    if source_value and r["match_type"] == "regex":
        re.compile(source_value)
    with app_con() as con:
        con.execute("""UPDATE rules SET status='confirmed', target_code=?, target_system=?, target_display=?,
                       payload=COALESCE(?, payload), source_value=COALESCE(?, source_value), confirmed_by=?, confirmed_at=?,
                       created_by=CASE WHEN ? THEN created_by || '+human-edit' ELSE created_by END WHERE id=?""",
                    (code, system, display, json.dumps(payload, ensure_ascii=False) if payload is not None else None,
                     source_value, actor, now(),
                     1 if (target_code and target_code != r["target_code"]) or payload is not None or source_value else 0, rule_id))
    r = get_rule(rule_id)
    audit(actor, "rule_confirmed", {"rule_id": rule_id, "label": rule_label(r)})
    return r


def reject_rule(rule_id: int, actor: str = "human", reason: str = "") -> dict:
    with app_con() as con:
        con.execute("UPDATE rules SET status='rejected', confirmed_by=?, confirmed_at=? WHERE id=?", (actor, now(), rule_id))
    r = get_rule(rule_id)
    audit(actor, "rule_rejected", {"rule_id": rule_id, "label": rule_label(r), "reason": reason})
    return r
