"""MCP server exposing the same tool functions (MCPServer, formerly FastMCP). Run: python mcp_server.py  (stdio)

Try it with MCP Inspector:  npx @modelcontextprotocol/inspector ../.venv/bin/python mcp_server.py
confirm_rule is intentionally NOT exposed: confirmation happens only in the human review UI.
"""
from mcp.server.mcpserver import MCPServer  # mcp 2.x (FastMCP was renamed)

import tools

mcp = MCPServer("ehds-bridge")


@mcp.tool()
def inspect_schema() -> dict:
    """Tables, columns, types and sample distinct values from the legacy HIS database."""
    return tools.inspect_schema()


@mcp.tool()
def sample_rows(table: str, n: int = 5) -> list[dict]:
    """Small sample of rows from a legacy table (setup phase only)."""
    return tools.sample_rows(table, n)


@mcp.tool()
def search_terminology(system: str, text: str, k: int = 8, unit: str | None = None) -> list[dict]:
    """Candidate codes from the local terminology tables (loinc, atc, icd10, snomed) by fuzzy/keyword match."""
    return tools.search_terminology(system, text, k, unit)


@mcp.tool()
def lookup_code(system: str, code: str) -> dict:
    """Check that a code exists in its code system and return its display."""
    return tools.lookup_code(system, code)


@mcp.tool()
def translate_local_code(source_system: str, local_code: str) -> dict | None:
    """Return the confirmed rule for a local code (source_system like 'LegacyHIS:lab_nalaz.lokalna_sifra'), else null."""
    return tools.translate_local_code(source_system, local_code)


@mcp.tool()
def convert_unit(value: float, from_unit: str, to_unit: str, analyte: str | None = None) -> dict:
    """UCUM-style unit conversion from a small table (e.g. glucose mg/dL <-> mmol/L)."""
    return tools.convert_unit(value, from_unit, to_unit, analyte)


@mcp.tool()
def parse_dosage(text: str) -> dict:
    """Deterministic parser for Serbian dosing text (2x1, 1-0-1, po potrebi) -> FHIR Dosage."""
    return tools.parse_dosage(text)


@mcp.tool()
def validate_fhir(resource_or_bundle: dict) -> dict:
    """Validate a FHIR resource or IPS Bundle; returns errors and warnings."""
    return tools.validate_fhir(resource_or_bundle)


@mcp.tool()
def propose_rule(source_table: str, source_column: str, source_value: str, target_system: str, target_code: str,
                 confidence: float, evidence: str = "") -> dict:
    """Propose a mapping rule. It lands in the human review queue; it is never auto-confirmed."""
    return tools.propose_rule(source_table, source_column, source_value, target_system, target_code, confidence, evidence)


if __name__ == "__main__":
    mcp.run()
