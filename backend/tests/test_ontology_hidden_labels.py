"""Search-only clinical terms of PedOnto (T2.4a): `hidden` in the YAML, skos:hiddenLabel in the RDF.

They exist so the knowledge-base tagger (T2.4b) can find the words guidelines use ("lethargy",
"chest wall indrawing", "hypoxaemia"). The matcher that reads parents' messages must never see them:
these tests pin that, the SKOS rule that hidden labels differ from shown ones, and the curation policy
that every term occurs in the knowledge-base text (ingestion/data) apart from listed spelling variants.
"""

import re
from collections import defaultdict
from pathlib import Path

import pytest
from rdflib import Literal
from rdflib.namespace import SKOS

from common.text_normalize import fold
from ontology import load_ontology
from ontology.rdf import iri, to_graph
from pedonto import PRESENT, Matcher
from pedonto.matcher import ALL_FIELDS, PARENT_FIELDS, _phrase_forms

DATA = Path(__file__).resolve().parents[2] / "ingestion" / "data"
# US or UK spellings of a term that does occur in the knowledge base
SPELLING_VARIANTS = {"generalised rash", "hypoxemia"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def hidden_terms(onto):
    return [(r.id, lang, term) for r in onto.by_type("Finding", "DangerSign", "Medication")
            for lang in ("en", "vi") for term in getattr(r.hidden, lang)]


def test_there_are_hidden_terms_for_the_vocabulary_gaps_found_in_t24(hidden_terms):
    ids = {cid for cid, _, _ in hidden_terms}
    assert len(hidden_terms) >= 50 and len(ids) >= 30
    for cid in ("PO:fd_chest_indrawing", "PO:ds_shock_signs", "PO:fd_low_oxygen_saturation", "PO:ds_lethargic"):
        assert cid in ids


def test_parent_matcher_reads_label_and_alt_only():
    assert PARENT_FIELDS == ("label", "alt") and "hidden" in ALL_FIELDS
    assert Matcher.default().fields == PARENT_FIELDS
    assert Matcher.for_documents().fields == ALL_FIELDS


def test_parent_matcher_does_not_know_hidden_terms(onto, hidden_terms):
    parent = Matcher.default()
    for cid, _, term in hidden_terms:
        assert all(m.via != "hidden" for m in parent.match(term).mentions)
    # the cases that motivated T2.4a: guideline words that parents do not use
    assert parent.match("lower chest wall indrawing").statuses() == {}
    assert parent.match("signs of shock").statuses() == {}
    assert parent.match("hypoxaemia").statuses() == {}


def test_document_matcher_finds_every_hidden_term(hidden_terms):
    docs = Matcher.for_documents()
    bad = []
    for cid, _, term in hidden_terms:
        for form in _phrase_forms(term, "Finding"):
            if docs.match(form).status(cid) != PRESENT:
                bad.append((cid, form))
    assert not bad, bad[:10]


def test_document_matcher_prefers_the_longer_guideline_phrase():
    docs = Matcher.for_documents()
    assert docs.match("severe respiratory distress").statuses() == {"PO:ds_severe_respiratory_distress": PRESENT}
    assert docs.match("respiratory distress").statuses() == {"PO:fd_difficulty_breathing": PRESENT}
    assert docs.match("lower chest wall indrawing").statuses() == {"PO:fd_chest_indrawing": PRESENT}
    assert docs.match("mucosal bleeding").statuses() == {"PO:fd_mucosal_bleeding": PRESENT}


def test_document_matcher_keeps_negation_and_parent_words():
    docs = Matcher.for_documents()
    assert docs.match("no signs of shock").status("PO:ds_shock_signs") == "absent"
    assert docs.match("the baby is floppy").status("PO:ds_lethargic") == PRESENT


def test_every_name_points_at_one_concept_including_hidden_terms(onto):
    owners = defaultdict(set)
    for r in onto.by_type("Finding", "DangerSign", "Medication"):
        for word in (r.label.en, r.label.vi, *r.alt.en, *r.alt.vi, *r.hidden.en, *r.hidden.vi):
            owners[fold(word)].add(r.id)
    clashes = {w: sorted(ids) for w, ids in owners.items() if len(ids) > 1}
    assert clashes == {}


def test_hidden_terms_are_lower_case_and_not_repeated(onto):
    for r in onto.by_type("Finding", "DangerSign", "Medication"):
        shown = {fold(w) for w in (r.label.en, r.label.vi, *r.alt.en, *r.alt.vi)}
        for term in (*r.hidden.en, *r.hidden.vi):
            assert term == term.lower(), (r.id, term)
            assert fold(term) not in shown, f"{r.id}: {term!r} is already a label or synonym"


def test_every_hidden_term_occurs_in_the_knowledge_base(hidden_terms):
    text = re.sub(r"\s+", " ", "\n".join(p.read_text(encoding="utf-8") for p in DATA.glob("*.md")).lower())
    missing = []
    for cid, _, term in hidden_terms:
        if term in SPELLING_VARIANTS:
            continue
        if not re.search(r"(?<![\w-])" + re.escape(term) + r"(?:s|es)?(?!\w)", text):
            missing.append((cid, term))
    assert not missing, missing


def test_rdf_carries_hidden_labels_apart_from_shown_ones(onto):
    g = to_graph(onto)
    node = iri("PO:ds_shock_signs")
    hidden = set(g.objects(node, SKOS.hiddenLabel))
    assert Literal("shock", lang="en") in hidden
    assert not hidden & (set(g.objects(node, SKOS.prefLabel)) | set(g.objects(node, SKOS.altLabel)))
    total = sum(1 for _ in g.triples((None, SKOS.hiddenLabel, None)))
    assert total == sum(len(r.hidden.en) + len(r.hidden.vi) for r in onto.by_type("Finding", "DangerSign", "Medication"))
