"""
Pedix MCP server (read-only PedOnto tools).

    python -m mcp_server                       # stdio: for Claude Desktop / Claude Code
    python -m mcp_server --transport streamable-http --host 127.0.0.1 --port 8765

Every tool is deterministic and offline: no model, no database, no data stored. See mcp_server/README.md.
"""

from __future__ import annotations

import argparse
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from .tools import DISCLAIMER, PedOntoTools

INSTRUCTIONS = (
    "Pedix triage tools over PedOnto, a pediatric ontology built on WHO IMCI rules (English and Vietnamese). "
    "Use triage_assess for a parent's description of a sick child under 5 years; it returns an urgency FLOOR with the rules "
    "and sources behind it, and questions that could raise it. A missing urgency means 'not enough information', never 'safe'. "
    "The tools are informational and do not diagnose or give doses. " + DISCLAIMER
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

Lang = Literal["en", "vi"]
Age_days = Annotated[Optional[int], Field(ge=0, le=6570, description="Age in days (most precise)")]
Age_months = Annotated[Optional[float], Field(ge=0, le=216, description="Age in months, used when age_days is not given")]
Age_years = Annotated[Optional[float], Field(ge=0, le=18, description="Age in years, used when neither days nor months are given")]


def build_server(tools: Optional[PedOntoTools] = None) -> MCPServer:
    tools = tools or PedOntoTools()
    server = MCPServer("pedix", instructions=INSTRUCTIONS, version=tools.onto.version)

    @server.tool(annotations=READ_ONLY)
    def triage_assess(
        message: Annotated[str, Field(min_length=1, max_length=4000, description="The parent's description, English or Vietnamese")],
        age_days: Age_days = None, age_months: Age_months = None, age_years: Age_years = None,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Urgency floor (emergency, urgent, soon, routine, self_care) for a sick child from WHO IMCI rules, with the rules, sources and next questions. The age may be in the message ("8-month-old") or passed in."""
        return tools.triage_assess(message, age_days, age_months, age_years, lang)

    @server.tool(annotations=READ_ONLY)
    def search_concepts(
        query: Annotated[str, Field(min_length=1, max_length=200)],
        kind: Optional[Literal["Finding", "DangerSign", "Medication", "Classification", "TriageRule", "EvidenceSource"]] = None,
        lang: Lang = "en", limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        """Search PedOnto concepts by name in English or Vietnamese (tone marks optional)."""
        return tools.search_concepts(query, kind, lang, limit)

    @server.tool(annotations=READ_ONLY)
    def explain_concept(concept_id: Annotated[str, Field(min_length=1, max_length=120)], lang: Lang = "en") -> dict[str, Any]:
        """Label, definition, parents, rules that use the concept and the sources behind it. Use an id from search_concepts."""
        return tools.explain_concept(concept_id, lang)

    @server.tool(annotations=READ_ONLY)
    def medicine_cautions(
        medication: Annotated[str, Field(min_length=1, max_length=100)],
        age_days: Age_days = None, age_months: Age_months = None, age_years: Age_years = None,
        findings: Annotated[Optional[list[str]], Field(max_length=20, description="Symptoms the child has, as short phrases")] = None,
        lang: Lang = "en",
    ) -> dict[str, Any]:
        """Why a medicine should not be given at home to this child (age limits, conditions to avoid). Cautions only, never doses."""
        return tools.medicine_cautions(medication, age_days, age_months, age_years, findings, lang)

    @server.tool(annotations=READ_ONLY)
    def ontology_info() -> dict[str, Any]:
        """Version, fingerprint, size and licence of the loaded ontology."""
        return tools.ontology_info()

    return server


def main(argv: Optional[list[str]] = None) -> None:
    p = argparse.ArgumentParser(prog="python -m mcp_server", description="Pedix MCP server (read-only PedOnto tools)")
    p.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args(argv)
    server = build_server()
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
