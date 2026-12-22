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
    note: str            # "timeout", "error: ...", "fallback", ...
    llm_calls: int       # LLM calls made by the node (tokens come from the Bedrock usage meter)


class PedixState(TypedDict, total=False):
    # ---- input -------------------------------------------------------------
    message: str                                # the newest parent message
    history: list[dict[str, str]]               # earlier turns [{"role", "content"}]
    user_text: str                              # every parent message of this conversation, joined
    profile_dob: Optional[str]
    turn: int                                   # 1 = first message, +1 after every answered round of questions
    lang: str                                   # "en" | "vi"
    age_days: Optional[int]
    # ---- Safety Gate (deterministic) ---------------------------------------
    safety: dict[str, Any]                      # {"triggered", "pattern", "reason", "action"}
    content_check: dict[str, Any]               # {"passed", "reason"}: greeting / too vague / fine
    # ---- Intake (LLM): free text -> ontology concepts -------------------------
    intent: str                                 # "triage" | "general" | "high_stakes_general" | "greeting"
    findings: dict[str, FindingState]           # concept id -> state
    measurements: dict[str, float]              # temperature, respiratory_rate, ...
    medications: list[str]                      # Medication ids the parent mentioned
    symptom_summary_en: str
    ask_next: list[str]                         # concept ids the model would ask about next (a hint for `interview`)
    # ---- Interview (deterministic): ask, or stop with a reason ---------------
    needs_clarification: bool
    clarification_items: list[dict[str, Any]]   # [{"id", "kind": yes_no|multi|choice|age, "question", "options", ...}]
    clarification: dict[str, Any]               # {"intro", "questions", "options"} shown to the parent
    interview: dict[str, Any]                   # {"round", "count", "total", "asked", "stop", "unknown", ...}
    reply: dict[str, Any]                       # {"text", "answers", "note"}: the parent's last reply
    delegate: bool                              # not a triage question: the legacy handlers answer it
    # ---- parallel deterministic nodes ----------------------------------------
    rule_result: dict[str, Any]                 # {"fired": [...], "classification": id|None, "floor_urgency": str|None}
    evidence: list[dict[str, Any]]
    med_alerts: list[dict[str, Any]]
    # ---- LLM reasoning ---------------------------------------------------------
    reasoner: dict[str, Any]                    # {"urgency", "confidence", "rationale"}
    critic: dict[str, Any]                      # {"verdict": "agree"|"revise", "urgency"}
    # ---- outcome -------------------------------------------------------------------
    final: dict[str, Any]                       # {"urgency", "decided_by", "unverified"}
    response: dict[str, Any]                    # parent message, pathway, checklist, citations
    # ---- bookkeeping ---------------------------------------------------------------
    variant: str
    trace: Annotated[list[TraceEntry], operator.add]
