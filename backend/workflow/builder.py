r"""
Build the LangGraph StateGraph for a pipeline variant.

Full topology (variant "graph", ablation A3):

  START -> safety_gate --(red flag)--------------------------------> communicator
                        \--> intake --(not a triage question)-------> communicator (delegates)
                                  \--> interview --(more to ask)----> ask_parent (interrupt) -> intake
                                               \--(enough known)
                                                    \--> triage_rules  (deterministic) \
                                                    \--> evidence      (deterministic)  > decide
                                                    \--> med_safety    (deterministic) /
                      decide --(a rule fired)------------------------> communicator
                         \--> reasoner (LLM) --(critic needed)--> critic -> communicator
                                         \--(confident)-----------> communicator
  communicator -> END

The loop intake -> interview -> ask_parent -> intake runs at most `interview.LIMITS.max_rounds` times.

Variant "graph_no_onto" (A2) has no triage_rules and no interview node (Intake asks at most once), so the Reasoner always runs and
the Critic always checks it. Variant "single_onto" (A1) has the rules but no Critic: one
Reasoner call both decides and writes the parent message.

Every node is wrapped so it appends a timing entry to state["trace"]: that list is the
per-agent timeline shown in the UI.
"""

from __future__ import annotations

import time
from typing import Any, Mapping, Optional

from langgraph.graph import END, START, StateGraph

from . import routing
from .state import PedixState
from .stubs import STUBS, NodeFn

GRAPH_VARIANTS = (routing.FULL, routing.NO_ONTO, routing.SINGLE)


def node_names_for(variant: str) -> list[str]:
    names = ["safety_gate", "intake", "ask_parent", "evidence", "decide", "reasoner", "communicator"]
    if variant != routing.SINGLE:
        names.append("critic")
    if variant != routing.NO_ONTO:
        names += ["interview", "triage_rules", "med_safety"]
    return names


def _traced(name: str, fn: NodeFn, kind: str, is_stub: bool) -> NodeFn:
    async def run(state: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        update = dict(await fn(state))
        entry = {"node": name, "ms": round((time.perf_counter() - t0) * 1000, 2), "kind": kind}
        calls = update.pop("llm_calls", 0)
        if calls:
            entry["llm_calls"] = calls
        note = update.pop("_note", "")
        if note:
            entry["note"] = note
        if is_stub:
            entry["stub"] = True
        update["trace"] = [entry]
        return update
    return run


def build_graph(variant: str = routing.FULL, nodes: Optional[Mapping[str, NodeFn]] = None, *, deps=None,
                checkpointer=None):
    """Compile the graph. `nodes` overrides placeholder implementations by node name; `deps` (a
    workflow.deps.Deps) installs the real nodes for the variant; `checkpointer` lets `ask_parent`
    pause and resume (required only when a run can reach it)."""
    if variant not in GRAPH_VARIANTS:
        raise ValueError(f"variant {variant!r} is not a graph variant {GRAPH_VARIANTS}")
    if deps is not None:
        from .real_nodes import real_nodes
        nodes = {**real_nodes(deps), **(nodes or {})}
    nodes = dict(nodes or {})
    wanted = set(node_names_for(variant))
    unknown = set(nodes) - wanted
    if unknown:
        raise ValueError(f"unknown node(s) for variant {variant!r}: {sorted(unknown)}")

    g = StateGraph(PedixState)
    for name in node_names_for(variant):
        stub_fn, kind = STUBS[name]
        g.add_node(name, _traced(name, nodes.get(name, stub_fn), kind, is_stub=name not in nodes))

    parallel = routing.parallel_nodes(variant)
    g.add_edge(START, "safety_gate")
    g.add_conditional_edges("safety_gate", routing.after_safety, {"communicator": "communicator", "intake": "intake"})
    if variant == routing.NO_ONTO:
        g.add_conditional_edges("intake", routing.after_intake, ["communicator", "ask_parent", *parallel])
    else:
        g.add_conditional_edges("intake", routing.after_intake, ["communicator", "interview"])
        g.add_conditional_edges("interview", routing.after_interview, ["ask_parent", *parallel])
    g.add_edge("ask_parent", "intake")
    g.add_edge(parallel, "decide")                       # waits for ALL parallel nodes
    g.add_conditional_edges("decide", routing.after_decide, {"communicator": "communicator", "reasoner": "reasoner"})
    if variant == routing.SINGLE:
        g.add_edge("reasoner", "communicator")
    else:
        g.add_conditional_edges("reasoner", routing.after_reasoner,
                                {"critic": "critic", "communicator": "communicator"})
        g.add_edge("critic", "communicator")
    g.add_edge("communicator", END)
    return g.compile(checkpointer=checkpointer)
