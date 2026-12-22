"""The real node implementations for a variant, keyed by node name (what `build_graph(deps=...)` installs)."""

from __future__ import annotations

from typing import Any

from . import routing
from .deps import Deps
from .nodes_intake import make_ask_parent, make_intake, make_interview, make_safety_gate
from .nodes_output import make_communicator
from .nodes_parallel import make_evidence, make_med_safety, make_triage_rules
from .nodes_reason import make_critic, make_decide, make_reasoner


def real_nodes(deps: Deps) -> dict[str, Any]:
    nodes: dict[str, Any] = {
        "safety_gate": make_safety_gate(deps),
        # A1 reads the message with the Matcher only: its one LLM call is the Reasoner
        "intake": make_intake(deps, use_llm=deps.variant != routing.SINGLE),
        "ask_parent": make_ask_parent(deps),
        "evidence": make_evidence(deps),
        "decide": make_decide(deps),
        "reasoner": make_reasoner(deps),
        "communicator": make_communicator(deps),
    }
    if deps.variant != routing.SINGLE:
        nodes["critic"] = make_critic(deps)
    if deps.variant != routing.NO_ONTO:
        nodes["interview"] = make_interview(deps)
        nodes["triage_rules"] = make_triage_rules(deps)
        nodes["med_safety"] = make_med_safety(deps)
    return nodes
