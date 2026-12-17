"""SHACL shapes (T1.9): the real graph conforms, and each shape really catches the mistake it is for.

Validating takes about two seconds, so the mistakes are planted in ONE copy of the graph (each on its own
node) and validated once; every planted mistake must then be reported on exactly its node with its message.
"""

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, SKOS, XSD

from ontology import load_ontology
from ontology.rdf import NS, to_graph
from ontology.shacl import SHAPES_FILE, load_shapes, validate


@pytest.fixture(scope="module")
def clean():
    return to_graph(load_ontology())


def test_the_graph_conforms(clean):
    ok, problems = validate(clean)
    assert ok, problems[:10]


def test_shapes_file_parses_and_declares_prefixes():
    shapes = load_shapes()
    assert SHAPES_FILE.exists() and len(shapes) > 100


def _copy(g: Graph) -> Graph:
    out = Graph()
    for prefix, ns in g.namespaces():
        out.bind(prefix, ns)
    for t in g:
        out.add(t)
    return out


def N(name):
    return NS[name]


def _plant(g: Graph) -> tuple[list[tuple[URIRef, str]], set[URIRef]]:
    """Plant one mistake per shape on its own node. Returns the (focus node, message fragment) pairs and the
    other nodes that a planted mistake may legitimately make the shapes mention too."""
    planted: list[tuple[URIRef, str]] = []
    tolerated: set[URIRef] = set()

    def expect(node, text):
        planted.append((node, text))

    # labels
    for lit in list(g.objects(N("fd_cough"), SKOS.prefLabel)):
        if lit.language == "vi":
            g.remove((N("fd_cough"), SKOS.prefLabel, lit))
    expect(N("fd_cough"), "Vietnamese preferred label")
    g.add((N("fd_vomiting"), SKOS.prefLabel, Literal("also vomiting", lang="en")))
    expect(N("fd_vomiting"), "Vietnamese preferred label")
    g.add((N("fd_wheeze"), SKOS.hiddenLabel, Literal("Wheeze", lang="en")))       # repeats an altLabel
    expect(N("fd_wheeze"), "must not repeat a preferred or alternative label")
    g.add((N("fd_runny_nose"), SKOS.hiddenLabel, Literal("rhinorrhoea", lang="fr")))
    expect(N("fd_runny_nose"), "must be English or Vietnamese")

    # finding
    g.set((N("fd_wheeze"), N("observability"), Literal("maybe")))
    expect(N("fd_wheeze"), "observability")
    g.add((N("fd_sunken_fontanelle"), SKOS.exactMatch, URIRef("http://example.org/not-hpo")))
    expect(N("fd_sunken_fontanelle"), "HPO term IRI")
    for cite in list(g.objects(N("fd_drooling"), N("supportedBy"))):
        g.remove((N("fd_drooling"), N("supportedBy"), cite))
    expect(N("fd_drooling"), "cite at least one evidence source")
    g.add((N("fd_hoarse_voice"), SKOS.broader, N("act_return_if_worse")))
    expect(N("fd_hoarse_voice"), "parent of a finding must be a finding")

    # danger sign
    g.remove((N("ds_convulsions"), N("emergencyFor"), N("band_child")))
    expect(N("ds_convulsions"), "general danger sign must be an emergency")
    g.remove((N("ds_stridor"), N("generalDangerSign"), None))
    expect(N("ds_stridor"), "general danger sign (true or false)")

    # threshold, age group, urgency, source, citation
    for bound in ("gte", "gt", "lte", "lt"):
        g.remove((N("fd_fever__threshold1"), N(bound), None))
    expect(N("fd_fever__threshold1"), "at least one bound")
    g.set((N("age_newborn"), N("minDays"), Literal(40, datatype=XSD.integer)))
    expect(N("age_newborn"), "start on or before")
    extra = N("urg_extra")
    g.add((extra, RDF.type, N("UrgencyLevel")))
    g.add((extra, N("rank"), Literal(3, datatype=XSD.integer)))
    g.add((extra, N("value"), Literal("extra")))
    expect(extra, "share a rank")
    expect(N("urg_routine"), "share a rank")   # the level the new one collides with
    g.remove((N("src_fda_codeine_2017"), URIRef("http://purl.org/dc/terms/license"), None))
    expect(N("src_fda_codeine_2017"), "state its licence")
    g.add((N("fd_fever__cite1"), N("source"), N("src_pedix_decisions")))
    g.add((N("fd_fever__cite1"), N("source"), N("src_who_imci_2014")))
    expect(N("fd_fever__cite1"), "exactly one evidence source")

    # classifications
    g.set((N("cls_c_b11_fever_over_7_days"), N("color"), Literal("red")))
    expect(N("cls_c_b11_fever_over_7_days"), "pink, yellow or green")
    for s in list(g.objects(N("cls_c_b14_measles"), N("recommends"))):
        if (s, RDF.type, N("CareSetting")) in g:
            g.remove((N("cls_c_b14_measles"), N("recommends"), s))
    expect(N("cls_c_b14_measles"), "exactly one care setting")
    g.add((N("cls_c_b18_no_ear_infection"), N("recommends"), N("care_clinic_24h")))
    expect(N("cls_c_b18_no_ear_infection"), "exactly one care setting")
    g.set((N("cls_yi_a5_infection_unlikely"), N("color"), Literal("yellow")))
    expect(N("cls_yi_a5_infection_unlikely"), "default (all clear) classification must be green")
    g.remove((N("cls_yi_a4_local_infection"), N("hasUrgency"), None))
    expect(N("cls_yi_a4_local_infection"), "under 2 months must state its urgency")
    g.set((N("cls_c_b1_severe_pneumonia"), N("urgencyWithDangerSign"), N("urg_self_care")))
    expect(N("cls_c_b1_severe_pneumonia"), "never make a classification less urgent")

    # assessment group
    empty = N("grp_test_empty")
    g.add((empty, RDF.type, N("AssessmentGroup")))
    g.add((empty, N("appliesToAge"), N("band_child")))
    expect(empty, "at least one classification")
    second = next(c for c in sorted(g.subjects(N("group"), N("grp_c_dehydration"))) if c != N("cls_c_b6_no_dehydration"))
    g.set((second, N("isDefault"), Literal(True, datatype=XSD.boolean)))
    tolerated.add(second)       # a pink or yellow default also breaks "a default must be green"
    expect(N("grp_c_dehydration"), "at most one default")

    # rules
    g.add((N("rule_c_b2_chest_indrawing"), N("concludes"), N("cls_c_b3_chronic_cough")))
    expect(N("rule_c_b2_chest_indrawing"), "concludes exactly one classification")
    for prop in ("requiresAll", "requiresAny"):
        g.remove((N("rule_c_b12_severe_measles"), N(prop), None))
    expect(N("rule_c_b12_severe_measles"), "at least one condition")
    f = next(g.objects(N("rule_c_b16_ear_pain"), N("requiresAll")))
    g.add((N("rule_c_b16_ear_pain"), N("excludes"), f))
    expect(N("rule_c_b16_ear_pain"), "require and exclude the same finding")
    g.remove((N("rule_c_b17_chronic_ear_discharge"), N("supportedBy"), None))
    expect(N("rule_c_b17_chronic_ear_discharge"), "must cite at least one evidence source")
    g.remove((N("rule_c_b13_measles_eye_mouth"), N("appliesToAge"), None))
    expect(N("rule_c_b13_measles_eye_mouth"), "which age groups it applies to")
    g.add((N("rule_c_b20_sam_muac"), N("requiresAll"), N("act_return_if_worse")))
    expect(N("rule_c_b20_sam_muac"), "requiresAll of a rule must name findings")

    # at least n of
    g.set((N("rule_c_b4_severe_dehydration__atleast"), N("n"), Literal(5, datatype=XSD.integer)))
    expect(N("rule_c_b4_severe_dehydration__atleast"), "cannot exceed")
    return planted, tolerated


@pytest.fixture(scope="module")
def planted_result(clean):
    g = _copy(clean)
    planted, tolerated = _plant(g)
    ok, problems = validate(g)
    return ok, problems, planted, tolerated


def test_a_graph_with_planted_mistakes_does_not_conform(planted_result):
    assert planted_result[0] is False and len(planted_result[2]) >= 25


def test_every_planted_mistake_is_reported_on_its_node(planted_result):
    _, problems, planted, _ = planted_result
    missing = [(str(n).replace(str(NS), "po:"), text) for n, text in planted
               if not any(focus == str(n) and text in message for focus, message in problems)]
    assert not missing, missing


def test_nothing_else_is_reported(planted_result):
    _, problems, planted, tolerated = planted_result
    allowed = {str(n) for n, _ in planted} | {str(n) for n in tolerated}
    stray = sorted({(focus.replace(str(NS), "po:"), message) for focus, message in problems if focus not in allowed})
    assert not stray, stray
