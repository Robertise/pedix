"""T2.3: graph queries for retrieval and the reasoning trace."""

import json

import pytest

from ontology.loader import load_ontology
from pedonto import Engine, OntologyGraph

PRESENT = "present"


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def og(onto):
    return OntologyGraph(onto)


@pytest.fixture(scope="module")
def engine(onto):
    return Engine(onto)


def test_expand_weights_self_highest_and_is_sorted(og):
    out = og.expand(["PO:fd_fever"], age_days=400)
    assert out["PO:fd_fever"] == 1.0
    assert list(out.values()) == sorted(out.values(), reverse=True)
    assert all(0 < w <= 1 for w in out.values())


def test_expand_adds_parents_children_partners_and_classifications(onto, og):
    for finding in [f.id for f in onto.by_type("Finding") if f.subClassOf][:5]:
        out = og.expand([finding])
        for parent in onto.ancestors(finding):
            assert out[parent] >= 0.6
    out = og.expand(["PO:ds_stiff_neck"])
    assert any(onto.get(n).type == "Classification" for n in out)
    assert any(w == 0.4 for w in out.values())          # a finding it shares a rule with


def test_expand_ignores_unknown_and_non_findings(og):
    assert og.expand(["PO:nope", "PO:med_paracetamol", "PO:age_newborn"]) == {}


def test_expand_age_filter_only_removes(og):
    assert set(og.expand(["PO:fd_fever"], age_days=400)) <= set(og.expand(["PO:fd_fever"]))


def test_expand_is_deterministic(og):
    assert list(og.expand(["PO:fd_fever", "PO:fd_cough"]).items()) == list(og.expand(["PO:fd_cough", "PO:fd_fever"]).items())


def test_rules_for_age_filter(onto, og):
    every = og.rules_for("PO:fd_fever")
    old = og.rules_for("PO:fd_fever", 1000)
    assert old and set(old) < set(every)
    for r in old:
        assert any(onto.get(a).contains(1000) for a in onto.get(r).appliesToAge)


def test_sources_for_every_rule(onto, og):
    for rule in onto.by_type("TriageRule"):
        assert og.sources_for(rule.id)


def test_path_ignores_hubs(og):
    chain = og.path("PO:fd_fever", "PO:cls_pedix_priority_sign")
    assert chain and not any(n.startswith("PO:age_") for n in chain[1:-1])
    assert og.path("PO:fd_fever", "PO:no_such_node") == []


def test_trace_of_an_emergency(engine, og):
    a = engine.assess(400, {"PO:fd_fever": PRESENT, "PO:ds_stiff_neck": PRESENT})
    t = og.trace(a)
    roles = {n["id"]: n["role"] for n in t["nodes"]}
    assert t["urgency"] == "emergency"
    assert {"finding", "rule", "classification", "group", "source"} <= set(roles.values())
    assert roles["PO:fd_fever"] == "finding"
    ids = set(roles)
    assert all(l["source"] in ids and l["target"] in ids for l in t["links"])     # no dangling links
    json.dumps(t)                                                                  # serialisable


def test_trace_links_questions_to_the_rules_they_would_fire(engine, og):
    a = engine.assess(400, {"PO:fd_fever": PRESENT})
    t = og.trace(a)
    would = [l for l in t["links"] if l["rel"] == "would_raise"]
    assert would and all(l["raises_to"] for l in would)
    assert {n["role"] for n in t["nodes"]} >= {"question"}


def test_trace_is_stable(engine, og):
    a = engine.assess(400, {"PO:fd_fever": PRESENT, "PO:fd_cough": PRESENT})
    assert json.dumps(og.trace(a)) == json.dumps(og.trace(a))


def test_trace_of_nothing(engine, og):
    t = og.trace(engine.assess(400, {}))
    assert t["urgency"] is None and isinstance(t["nodes"], list)


def test_explain_in_both_languages(engine, og):
    a = engine.assess(400, {"PO:fd_fever": PRESENT, "PO:ds_stiff_neck": PRESENT})
    en, vi = og.explain(a, "en"), og.explain(a, "vi")
    assert en and len(en) == len(vi) and "emergency" in en[0]
    assert en != vi
    a = engine.assess(400, {"PO:ds_convulsions": PRESENT})
    assert any("danger sign" in line for line in og.explain(a))
