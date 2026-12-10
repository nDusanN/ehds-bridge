"""App database (rule store, runs, provenance, audit log, LLM call log)."""
import json
import sqlite3
from datetime import datetime, timezone

from config import APP_DB, LEGACY_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_system TEXT, source_table TEXT, source_column TEXT,
  match_type TEXT,            -- exact | normalized | regex
  source_value TEXT,
  target_resource TEXT, target_path TEXT, target_system TEXT, target_code TEXT, target_display TEXT,
  unit_transform TEXT,
  payload TEXT,               -- JSON: structured dosage, candidates etc.
  status TEXT,                -- proposed | confirmed | rejected
  review TEXT,                -- auto | needs_review  (only meaningful while proposed)
  confidence REAL,
  created_by TEXT,            -- llm | human | normalizer | parser
  confirmed_by TEXT, confirmed_at TEXT,
  evidence TEXT,              -- JSON: reasoning, quote, candidates, source rows
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT, llm_mode TEXT,
  metrics TEXT, items TEXT, bundles TEXT, validation TEXT
);
CREATE TABLE IF NOT EXISTS provenance(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, patient_id INTEGER, resource_type TEXT, resource_id TEXT,
  element TEXT, source_table TEXT, source_column TEXT, source_row INTEGER, raw_value TEXT,
  method TEXT, rule_id INTEGER, confidence REAL, confirmed_by TEXT, confirmed_at TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS llm_calls(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, ts TEXT, purpose TEXT, model TEXT,
  request TEXT, response TEXT, ms INTEGER
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def app_con() -> sqlite3.Connection:
    APP_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(APP_DB)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def legacy_con() -> sqlite3.Connection:
    if not LEGACY_DB.exists():
        from seed_legacy import seed
        seed()
    con = sqlite3.connect(f"file:{LEGACY_DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def audit(actor: str, action: str, detail) -> None:
    with app_con() as con:
        con.execute("INSERT INTO audit(ts, actor, action, detail) VALUES (?,?,?,?)",
                    (now(), actor, action, json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail))


def reset_app_db() -> None:
    if APP_DB.exists():
        APP_DB.unlink()
    app_con().close()


def rows(con, sql, args=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]
