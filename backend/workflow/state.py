"""
The shared state every node reads and writes.

LangGraph passes one dict through the graph; each node returns only the keys it
changes, and LangGraph merges them. `trace` has a reducer (operator.add) so that
nodes running IN PARALLEL can each append their entry without overwriting each
other: that list is what the per-agent timeline in the UI shows.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional, TypedDict

# present / absent / unknown: the three states of a finding (closed-world rule engine)
FindingState = Literal["present", "absent", "unknown"]


class TraceEntry(TypedDict, total=False):
    node: str
    ms: float            # wall-clock time of the node
    kind: Literal["llm", "deterministic"]
    stub: bool           # True while the node is still a placeholder
    note: str


class PedixState(TypedDict, total=False):
    # ---- input -------------------------------------------------------------
    message: str
    history: list[dict[str, str]]
    lang: str                                   # "en" | "vi"
    age_days: Optional[int]
    # ---- Safety Gate (deterministic) ---------------------------------------
    safety: dict[str, Any]                      # {"triggered": bool, "pattern": str | None}
    # ---- Intake (LLM): free text -> ontology concepts -------------------------
    findings: dict[str, FindingState]           # concept id -> state
    symptom_summary_en: str
    needs_clarification: bool
    clarification_items: list[dict[str, Any]]
    # ---- parallel deterministic nodes ----------------------------------------
    rule_result: dict[str, Any]                 # {"fired": [...], "classification": id|None, "floor_urgency": str|None}
    evidence: list[dict[str, Any]]
    med_alerts: list[dict[str, Any]]
    # ---- LLM reasoning ---------------------------------------------------------
    reasoner: dict[str, Any]                    # {"urgency", "confidence", "rationale"}
    critic: dict[str, Any]                      # {"verdict": "agree"|"revise", "urgency"}
    # ---- outcome -------------------------------------------------------------------
    final: dict[str, Any]                       # {"urgency", "decided_by"}
    response: dict[str, Any]
    # ---- bookkeeping ---------------------------------------------------------------
    variant: str
    trace: Annotated[list[TraceEntry], operator.add]
