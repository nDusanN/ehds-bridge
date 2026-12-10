"""Paths and environment flags."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
TERMINOLOGY_DIR = DATA / "terminology"
LEGACY_DB = Path(os.getenv("LEGACY_DB", DATA / "legacy_his.sqlite"))
APP_DB = Path(os.getenv("APP_DB", DATA / "bridge.sqlite"))
OUT_DIR = Path(os.getenv("OUT_DIR", DATA / "out"))

LLM_MODE = os.getenv("LLM_MODE", "mock").lower()          # mock | ollama
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
OLLAMA_FALLBACK_MODELS = [m for m in os.getenv("OLLAMA_FALLBACK_MODELS", "qwen2.5-coder:7b,llama3.1:8b,llama3:latest").split(",") if m]

AUTO_ACCEPT = os.getenv("AUTO_ACCEPT", "false").lower() == "true"
AUTO_ACCEPT_THRESHOLD = float(os.getenv("AUTO_ACCEPT_THRESHOLD", "0.9"))

VALIDATOR_JAR = os.getenv("VALIDATOR_JAR", str(BASE.parent / "tools" / "validator_cli.jar"))
IPS_IG = os.getenv("IPS_IG", "hl7.fhir.uv.ips#2.0.0")

SOURCE_SYSTEM = "LegacyHIS"
