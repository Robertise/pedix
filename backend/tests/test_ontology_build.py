"""PedOnto as RDF, JSON-LD and NetworkX (T1.9): the exporters lose nothing and the dist files are current."""

import inspect
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import networkx as nx
import pytest
from rdflib import Graph, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDF, SKOS

from ontology import build, graph as og, load_ontology, rdf, schema
from ontology.rdf import NS, iri, local_name, to_graph

ROOT = Path(build.__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def g(onto):
    return to_graph(onto)


@pytest.fixture(scope="module")
def G(onto):
    return og.to_networkx(onto)


# ---- RDF --------------------------------------------------------------------------------------------

def test_every_record_is_an_individual_of_its_class(onto, g):
    for rec in onto.records.values():
        assert (iri(rec.id), RDF.type, NS[rec.type]) in g, rec.id


def test_individual_counts_match_the_yaml(onto, g):
    by_type = Counter(r.type for r in onto.records.values())
    by_type["Finding"] += by_type["DangerSign"]          # a danger sign is also a finding
    for kind, n in by_type.items():
        assert len(set(g.subjects(RDF.type, NS[kind]))) == n, kind


def test_danger_signs_are_also_findings(onto, g):
    signs = {r.id for r in onto.records.values() if r.type == "DangerSign"}
    assert signs and all((iri(s), RDF.type, NS["Finding"]) in g for s in signs)


def test_labels_survive_with_language_tags(onto, g):
    fever = onto.records["PO:fd_fever"]
    labels = {(str(o), o.language) for o in g.objects(iri(fever.id), SKOS.prefLabel)}
    assert labels == {(fever.label.en, "en"), (fever.label.vi, "vi")}
    alts = {(str(o), o.language) for o in g.objects(iri(fever.id), SKOS.altLabel)}
    assert alts == {(a, "en") for a in fever.alt.en} | {(a, "vi") for a in fever.alt.vi}


def test_subclass_becomes_skos_broader(onto, g):
    pairs = {(iri(r.id), iri(p)) for r in onto.records.values() if r.type in ("Finding", "DangerSign") for p in r.subClassOf}
    assert pairs and pairs == set(g.subject_objects(SKOS.broader))


def test_hpo_links_are_kept(onto, g):
    exact = {(iri(r.id), URIRef(f"http://purl.obolibrary.org/obo/HP_{h.split(':')[1]}"))
             for r in onto.records.values() if r.type in ("Finding", "DangerSign") for h in r.exactMatch}
    assert exact and exact == set(g.subject_objects(SKOS.exactMatch))


def test_derived_urgencies_agree_with_the_ontology(onto, g):
    for rec in onto.records.values():
        if rec.type != "Classification":
            continue
        node = iri(rec.id)
        assert g.value(node, NS["urgencyWithoutDangerSign"]) == iri(onto.urgency_of(rec.id, False).id)
        assert g.value(node, NS["urgencyWithDangerSign"]) == iri(onto.urgency_of(rec.id, True).id)


def test_rule_conditions_are_complete(onto, g):
    for rule in (r for r in onto.records.values() if r.type == "TriageRule"):
        node = iri(rule.id)
        for prop in ("requiresAll", "requiresAny", "excludes"):
            assert set(g.objects(node, NS[prop])) == {iri(f) for f in getattr(rule, prop)}, (rule.id, prop)
        if rule.requiresAtLeast:
            at_least = g.value(node, NS["requiresAtLeast"])
            assert int(g.value(at_least, NS["n"])) == rule.requiresAtLeast.n
            assert set(g.objects(at_least, NS["of"])) == {iri(f) for f in rule.requiresAtLeast.of}
        assert g.value(node, NS["concludes"]) == iri(rule.concludes)


def test_every_pydantic_field_is_handled_by_the_exporter():
    """If the schema grows a field, the RDF export has to learn about it (or the test is told it is fine)."""
    fields = set()
    for _, cls in inspect.getmembers(schema, inspect.isclass):
        if issubclass(cls, schema.BaseModel) and cls.__module__ == schema.__name__:
            fields |= set(cls.model_fields)
    assert fields <= rdf.HANDLED_FIELDS, sorted(fields - rdf.HANDLED_FIELDS)


def test_blank_nodes_are_only_owl_union_lists(g):
    from rdflib import BNode
    from rdflib.namespace import OWL
    for s_, p, o in g:
        if isinstance(s_, BNode):
            assert p in (RDF.first, RDF.rest), (s_, p, o)
        if isinstance(o, BNode):
            assert p in (OWL.unionOf, RDF.rest), (s_, p, o)


def test_building_twice_gives_the_same_graph(onto, g):
    assert isomorphic(g, to_graph(onto))


def test_local_name_inverts_iri():
    assert local_name(iri("PO:fd_fever")) == "PO:fd_fever"
    assert local_name(URIRef("http://example.org/x")) == "http://example.org/x"


# ---- dist files ---------------------------------------------------------------------------------------

def test_dist_files_are_up_to_date():
    stale = build.stale_files()
    assert not stale, f"run `python -m ontology.build` (stale: {[p.name for p in stale]})"


def test_turtle_and_jsonld_hold_the_same_graph(g):
    ttl = Graph().parse(build.DIST / "pedonto.ttl", format="turtle")
    jsonld = Graph().parse(build.DIST / "pedonto.jsonld", format="json-ld")
    assert isomorphic(ttl, g)
    assert isomorphic(jsonld, g)


def test_build_is_byte_stable_across_processes():
    """A different hash seed reorders Python sets; the files must not change."""
    env = {**os.environ, "PYTHONHASHSEED": "12345", "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-m", "ontology.build", "--check"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


# ---- NetworkX -----------------------------------------------------------------------------------------

def test_nodes_are_the_records(onto, G):
    assert set(G.nodes) == set(onto.records)


def test_edge_counts_match_the_yaml(onto, G):
    rels = Counter(d["rel"] for _, _, d in G.edges(data=True))
    recs = list(onto.records.values())
    assert rels["concludes"] == sum(1 for r in recs if r.type == "TriageRule")
    assert rels["requiresAll"] == sum(len(r.requiresAll) for r in recs if r.type == "TriageRule")
    assert rels["requiresAny"] == sum(len(r.requiresAny) for r in recs if r.type == "TriageRule")
    assert rels["excludes"] == sum(len(r.excludes) for r in recs if r.type == "TriageRule")
    assert rels["subClassOf"] == sum(len(r.subClassOf) for r in recs if r.type in ("Finding", "DangerSign"))
    assert rels["inGroup"] == sum(1 for r in recs if r.type == "Classification" and r.group)
    assert rels["hasUrgency"] == sum(1 for r in recs if r.type == "Classification")


def test_finding_hierarchy_is_a_dag(G):
    sub = og._view(G, "subClassOf")
    assert nx.is_directed_acyclic_graph(sub)


def test_every_edge_points_at_an_existing_node(G):
    assert all(u in G.nodes and v in G.nodes for u, v in G.edges())


def test_every_classification_is_reachable_from_a_rule_or_is_a_default(onto, G):
    for r in onto.records.values():
        if r.type == "Classification" and not r.isDefault:
            assert any(d["rel"] == "concludes" for _, _, d in G.in_edges(r.id, data=True)), r.id


def test_every_rule_reaches_its_group_or_stands_alone(onto, G):
    for r in onto.records.values():
        if r.type == "TriageRule":
            path = og.conclusion_path(G, r.id)
            assert path[0] == r.id and path[1] == r.concludes
            cls = onto.records[r.concludes]
            assert (len(path) == 3) == bool(cls.group)


def test_descendants_and_rules_using():
    onto = load_ontology()
    G = og.to_networkx(onto)
    assert og.descendants(G, "PO:fd_fever") == {"PO:fd_fever_over_2_days", "PO:fd_fever_over_7_days", "PO:fd_high_fever"}
    # a rule that names "fever" is also found from the child "fever for more than 2 days"
    assert "PO:rule_c_b10_fever_with_stiff_neck" in og.rules_using(G, "PO:fd_fever_over_2_days")
    assert "PO:rule_c_b10_fever_with_stiff_neck" in og.rules_using(G, "PO:fd_fever")


def test_node_link_is_json_ready_and_sorted(G):
    import json
    data = og.node_link(G)
    json.dumps(data)
    assert [n["id"] for n in data["nodes"]] == sorted(n["id"] for n in data["nodes"])
    assert data["graph"]["name"] == "PedOnto"


def test_frontend_graph_copy_matches_dist():
    """The ontology page loads frontend/public/ontology/pedonto.graph.json; it must be the built file."""
    copy = build.ROOT.parent / "frontend" / "public" / "ontology" / "pedonto.graph.json"
    assert copy.exists(), "copy ontology/dist/pedonto.graph.json to frontend/public/ontology/"
    assert copy.read_bytes() == (build.DIST / "pedonto.graph.json").read_bytes()
