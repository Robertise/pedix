"""
Pure routing decisions and invariants. No LLM, no I/O: trivially unit-testable.

Urgency order (most urgent first): emergency, urgent, soon, routine, self_care.
"""

from __future__ import annotations

from typing import Any, Optional

URGENCY_ORDER = ("emergency", "urgent", "soon", "routine", "self_care")

# Variants (see pipeline_config.py): the full multi-agent graph and the one without ontology.
FULL = "graph"
NO_ONTO = "graph_no_onto"


def rank(urgency: Optional[str]) -> int:
    """0 = most urgent. Unknown / missing urgency ranks as least urgent (never hides a floor)."""
    return URGENCY_ORDER.index(urgency) if urgency in URGENCY_ORDER else len(URGENCY_ORDER)


def apply_floor(urgency: Optional[str], floor: Optional[str]) -> Optional[str]:
    """Only-escalate invariant: a floor (from a safety/pink rule) can raise the urgency
    but nothing downstream is allowed to lower it."""
    if floor is None:
        return urgency
    if urgency is None:
        return floor
    return floor if rank(floor) < rank(urgency) else urgency


# ---- edges -----------------------------------------------------------------------------

def after_safety(state: dict[str, Any]) -> str:
    """A triggered red flag skips everything and goes straight to the answer."""
    return "communicator" if state.get("safety", {}).get("triggered") else "intake"


def after_intake(state: dict[str, Any]) -> list[str] | str:
    """Ask the parent first if a key fact is missing; else fan out to the parallel nodes."""
    if state.get("needs_clarification"):
        return "communicator"
    return parallel_nodes(state.get("variant", FULL))


def parallel_nodes(variant: str) -> list[str]:
    if variant == NO_ONTO:
        return ["evidence", "med_safety"]          # no rule engine without the ontology
    return ["triage_rules", "evidence", "med_safety"]


def after_decide(state: dict[str, Any]) -> str:
    """After the parallel nodes join: is a deterministic rule conclusive, or does the
    Reasoner LLM have to decide?"""
    rules = state.get("rule_result") or {}
    if state.get("variant", FULL) == FULL and rules.get("classification") and rules.get("fired"):
        return "communicator"
    return "reasoner"


def needs_critic(state: dict[str, Any]) -> bool:
    """The Critic is conditional (it costs a second LLM call):
      * always when no rule fired (the LLM decided alone),
      * when the Reasoner is not confident,
      * when it is less urgent than a rule floor would allow (defence in depth).
    In the no-ontology variant it always runs (nothing else checks the Reasoner)."""
    rules = state.get("rule_result") or {}
    reasoner = state.get("reasoner") or {}
    if state.get("variant", FULL) == NO_ONTO:
        return True
    if not rules.get("fired"):
        return True
    if reasoner.get("confidence") == "low":
        return True
    return rank(reasoner.get("urgency")) > rank(rules.get("floor_urgency")) and rules.get("floor_urgency") is not None


def after_reasoner(state: dict[str, Any]) -> str:
    return "critic" if needs_critic(state) else "communicator"
