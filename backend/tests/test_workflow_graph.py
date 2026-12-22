"""LangGraph skeleton: topology, routing decisions, invariants and tracing (no LLM calls)."""

import asyncio

import pytest
from pipeline_config import PIPELINES, ablation_label, selected_pipeline
from workflow import build_graph, node_names_for
from workflow import routing as r


def run(variant, nodes=None, **state):
    graph = build_graph(variant, nodes)
    return asyncio.run(graph.ainvoke({"message": "baby has fever", "lang": "en", "variant": variant, **state}))


def order(result):
    return [t["node"] for t in result["trace"]]


def const(**update):
    async def node(state):
        return update
    return node


# ---- pipeline selection -----------------------------------------------------------------
def test_default_pipeline_is_legacy():
    assert selected_pipeline({}) == "legacy"
    assert selected_pipeline({"PEDIX_PIPELINE": ""}) == "legacy"


@pytest.mark.parametrize("name,label", [("legacy", "A0"), ("single_onto", "A1"), ("graph_no_onto", "A2"), ("graph", "A3")])
def test_pipeline_labels(name, label):
    assert selected_pipeline({"PEDIX_PIPELINE": name.upper()}) == name
    assert ablation_label(name) == label
    assert name in PIPELINES


def test_unknown_pipeline_is_an_error_not_a_fallback():
    with pytest.raises(ValueError, match="PEDIX_PIPELINE"):
        selected_pipeline({"PEDIX_PIPELINE": "graf"})


# ---- invariants ----------------------------------------------------------------------------
@pytest.mark.parametrize("urgency,floor,expected", [
    ("soon", "urgent", "urgent"),                # floor escalates
    ("emergency", "urgent", "emergency"),        # never lowered
    ("routine", None, "routine"),
    (None, "urgent", "urgent"),
    ("self_care", "emergency", "emergency"),
])
def test_only_escalate(urgency, floor, expected):
    assert r.apply_floor(urgency, floor) == expected


def test_rank_unknown_is_least_urgent():
    assert r.rank("emergency") == 0 and r.rank("self_care") == 4 and r.rank(None) == 5


# ---- topology ----------------------------------------------------------------------------------
def test_node_sets():
    assert "triage_rules" in node_names_for("graph")
    assert "triage_rules" not in node_names_for("graph_no_onto")


def test_default_stub_run_goes_through_reasoner_and_critic():
    res = run("graph")
    names = order(res)
    assert names[0] == "safety_gate" and names[1] == "intake" and names[-1] == "communicator"
    assert {"triage_rules", "evidence", "med_safety"} <= set(names)
    assert names.index("decide") > max(names.index(n) for n in ("triage_rules", "evidence", "med_safety"))
    assert "reasoner" in names and "critic" in names          # no rule fired -> critic mandatory
    assert all(t.get("stub") for t in res["trace"])           # everything is still a stub
    assert all("ms" in t and t["kind"] in ("llm", "deterministic") for t in res["trace"])


def test_red_flag_skips_everything_and_goes_to_communicator():
    res = run("graph", {"safety_gate": const(safety={"triggered": True, "pattern": "seizure"})})
    assert order(res) == ["safety_gate", "communicator"]


def test_clarification_pauses_at_ask_parent_then_reads_the_reply():
    async def interview(state):                    # asks once, accepts the second turn
        return {"needs_clarification": state.get("turn", 1) == 1}

    async def ask_parent(state):
        return {"turn": 2, "needs_clarification": False}

    res = run("graph", {"interview": interview, "ask_parent": ask_parent})
    assert order(res)[:6] == ["safety_gate", "intake", "interview", "ask_parent", "intake", "interview"]
    assert order(res)[-1] == "communicator"


def test_general_question_goes_straight_to_communicator():
    res = run("graph", {"intake": const(intent="general")})
    assert order(res) == ["safety_gate", "intake", "communicator"]


def test_single_variant_has_rules_but_no_critic():
    names = node_names_for("single_onto")
    assert "triage_rules" in names and "critic" not in names
    res = run("single_onto", {"reasoner": const(reasoner={"urgency": "soon", "confidence": "low"})})
    assert "critic" not in order(res) and order(res)[-2:] == ["reasoner", "communicator"]


def test_conclusive_rule_skips_the_llm_reasoner():
    rule = const(rule_result={"fired": ["PO:rule_x"], "classification": "PO:cls_x", "floor_urgency": "urgent"})
    res = run("graph", {"triage_rules": rule})
    assert "reasoner" not in order(res) and "critic" not in order(res)
    assert order(res)[-1] == "communicator"


def test_mild_rule_answer_is_not_conclusive_the_reasoner_may_still_raise_it():
    rule = const(rule_result={"fired": ["PO:rule_x"], "classification": "PO:cls_x", "floor_urgency": "soon"})
    assert "reasoner" in order(run("graph", {"triage_rules": rule}))


def test_no_onto_variant_has_no_rules_and_always_critic():
    res = run("graph_no_onto")
    names = order(res)
    assert "triage_rules" not in names
    assert names[-3:] == ["reasoner", "critic", "communicator"]


def test_confident_reasoner_with_rule_floor_met_skips_critic():
    # a mild rule answer is not conclusive -> the reasoner runs; confident and at/above the floor -> no critic
    nodes = {
        "triage_rules": const(rule_result={"fired": ["PO:r"], "classification": None, "floor_urgency": "soon"}),
        "reasoner": const(reasoner={"urgency": "soon", "confidence": "high"}),
    }
    assert "critic" not in order(run("graph", nodes))


def test_reasoner_below_floor_triggers_critic():
    nodes = {
        "triage_rules": const(rule_result={"fired": ["PO:r"], "classification": None, "floor_urgency": "soon"}),
        "reasoner": const(reasoner={"urgency": "routine", "confidence": "high"}),
    }
    assert "critic" in order(run("graph", nodes))


def test_parallel_nodes_all_traced_without_overwriting():
    res = run("graph")
    assert order(res).count("evidence") == 1 and order(res).count("med_safety") == 1


def test_unknown_node_override_rejected():
    with pytest.raises(ValueError, match="unknown node"):
        build_graph("graph", {"triage_rulez": const()})
    with pytest.raises(ValueError, match="no triage_rules|unknown node"):
        build_graph("graph_no_onto", {"triage_rules": const()})


def test_non_graph_variant_rejected():
    with pytest.raises(ValueError, match="graph variant"):
        build_graph("legacy")
