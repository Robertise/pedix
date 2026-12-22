"""
Placeholder nodes. They make the graph runnable end to end today; each is replaced
by a real implementation in the task named in `note` (the replacement just passes
a different function through build_graph(nodes=...)).
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

NodeFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


async def safety_gate(state):          # T2.6: generated from the ontology danger signs
    return {"safety": {"triggered": False, "pattern": None}}


async def intake(state):               # T3.2: LLM maps free text to ontology concepts
    return {"findings": {}, "needs_clarification": False,
            "symptom_summary_en": state.get("message", "")}


async def interview(state):            # interview.py: which questions next, or enough
    return {}


async def ask_parent(state):           # T3.6: LangGraph interrupt for a clarification
    return {"needs_clarification": False}


async def triage_rules(state):         # T2.2: three-valued rule engine
    return {"rule_result": {"fired": [], "classification": None, "floor_urgency": None}}


async def evidence(state):             # T2.5: vector + graph retrieval
    return {"evidence": []}


async def med_safety(state):           # T3.3: OpenFDA + ontology contraindications
    return {"med_alerts": []}


async def decide(state):               # join point: the real logic is in routing.after_decide
    return {}


async def reasoner(state):             # T3.4
    return {"reasoner": {"urgency": "urgent", "confidence": "low", "rationale": "stub"}}


async def critic(state):               # T3.4
    return {"critic": {"verdict": "agree", "urgency": state.get("reasoner", {}).get("urgency")}}


async def communicator(state):         # T3.5
    return {"response": {"type": "stub"}}


STUBS: dict[str, tuple[NodeFn, str]] = {
    "safety_gate": (safety_gate, "deterministic"),
    "intake": (intake, "llm"),
    "interview": (interview, "deterministic"),
    "ask_parent": (ask_parent, "deterministic"),
    "triage_rules": (triage_rules, "deterministic"),
    "evidence": (evidence, "deterministic"),
    "med_safety": (med_safety, "deterministic"),
    "decide": (decide, "deterministic"),
    "reasoner": (reasoner, "llm"),
    "critic": (critic, "llm"),
    "communicator": (communicator, "llm"),
}
