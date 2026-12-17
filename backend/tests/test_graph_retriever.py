"""T2.5a: graph-expanded retrieval. A fake embedder and reranker and an in-memory Qdrant: no model is loaded."""

import asyncio
import math

import pytest
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm
from rag import retriever as old_retriever_module
from rag.graph_retriever import VARIANTS, GraphRetriever, reciprocal_rank_fusion
from rag.qdrant_client import QdrantManager
from rag.retriever import Retriever

from common.age_utils import AgeGroup
from pedonto import Matcher, OntologyGraph

FEVER, CONVULSIONS, DIARRHOEA, COUGH = "PO:fd_fever", "PO:ds_convulsions", "PO:fd_diarrhoea", "PO:fd_cough"
FAST_BREATHING = "PO:fd_fast_breathing"
B10 = "PO:cls_c_b10_very_severe_febrile_disease"      # reached from convulsions through a rule (weight 0.5)

# the fake embedder gives each of these words its own axis, so vector search is easy to reason about
VOCAB = ["fever", "convulsions", "diarrhoea", "cough", "dehydration", "newborn", "infant", "pneumonia", "feeding", "breathing"]


def fake_embed(text: str) -> list[float]:
    words = text.lower().replace(";", " ").replace(",", " ").replace(".", " ").split()
    vec = [float(sum(1 for w in words if w == v)) for v in VOCAB] + [0.01]     # last axis: no zero vectors
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def fake_rerank(query: str, candidates: list[dict], top_k: int) -> list[dict]:
    """Word overlap between query and chunk, like a cross-encoder with no taste."""
    words = set(query.lower().replace(";", " ").split())
    scored = [({**c, "rerank_score": float(len(words & set(c["text"].lower().split())))}) for c in candidates]
    return sorted(scored, key=lambda c: (-c["rerank_score"], c["chunk_id"]))[:top_k]


CHUNKS = [
    # id, text, age_groups, concepts and their scores
    (1, "fever infant guideline", ["infant"], {FEVER: 1.0}),
    (2, "convulsions emergency", ["all"], {CONVULSIONS: 1.0}),
    (3, "very severe febrile disease", ["all"], {B10: 1.0}),
    (4, "diarrhoea dehydration infant", ["infant"], {DIARRHOEA: 1.0}),
    (5, "newborn fever", ["newborn"], {FEVER: 1.0}),
    (6, "cough pneumonia infant", ["infant"], {COUGH: 0.8, FAST_BREATHING: 0.4}),
    (7, "general feeding advice", ["all"], {}),
    (8, "fever and convulsions infant", ["infant"], {FEVER: 0.6, CONVULSIONS: 1.0}),
]


def make_manager(tagged: bool = True) -> QdrantManager:
    client = QdrantClient(":memory:")
    client.create_collection("kb", vectors_config=qm.VectorParams(size=len(VOCAB) + 1, distance=qm.Distance.COSINE))
    points = []
    for pid, text, ages, tags in CHUNKS:
        payload = {"text": text, "age_groups": ages, "age_group": ages[0], "source_id": "s"}
        if tagged and tags:
            payload.update({"concepts": sorted(tags), "concept_scores": tags})
        points.append(qm.PointStruct(id=pid, vector=fake_embed(text), payload=payload))
    client.upsert("kb", points)
    return QdrantManager("x", 0, "kb", client=client)


@pytest.fixture(scope="module")
def matcher():
    return Matcher.default()


@pytest.fixture(scope="module")
def graph(matcher):
    return OntologyGraph(matcher.onto)


@pytest.fixture()
def manager():
    return make_manager()


def build(manager, matcher, graph, variant="R3", **kw):
    return GraphRetriever(manager, embed=fake_embed, rerank=fake_rerank, onto=matcher.onto,
                          matcher=matcher, graph=graph, variant=variant, **kw)


def ids(chunks):
    return [c["chunk_id"] for c in chunks]


# -- Reciprocal Rank Fusion -----------------------------------------------------------------------

def test_rrf_by_hand():
    a = [{"chunk_id": "x"}, {"chunk_id": "y"}, {"chunk_id": "z"}]
    b = [{"chunk_id": "y"}, {"chunk_id": "z"}, {"chunk_id": "w"}]
    c = [{"chunk_id": "z"}]
    out = reciprocal_rank_fusion({"A": a, "B": b, "C": c}, k=60, limit=10)
    expected = {"x": 1 / 61, "y": 1 / 62 + 1 / 61, "z": 1 / 63 + 1 / 62 + 1 / 61, "w": 1 / 63}
    assert ids(out) == ["z", "y", "x", "w"]
    for chunk in out:
        assert chunk["fused_score"] == pytest.approx(expected[chunk["chunk_id"]])
    assert out[0]["via"] == ["A", "B", "C"] and out[3]["via"] == ["B"]


def test_rrf_ties_are_broken_by_chunk_id_and_limit_applies():
    a = [{"chunk_id": "b"}]
    b = [{"chunk_id": "a"}]
    assert ids(reciprocal_rank_fusion({"A": a, "B": b})) == ["a", "b"]
    assert ids(reciprocal_rank_fusion({"B": b, "A": a})) == ["a", "b"]
    assert ids(reciprocal_rank_fusion({"A": a, "B": b}, limit=1)) == ["a"]


# -- R0 is what Stage 2 does today ----------------------------------------------------------------

def test_r0_returns_what_the_current_retriever_returns(manager, matcher, graph, monkeypatch):
    monkeypatch.setattr(old_retriever_module, "rerank",
                        lambda query, candidates, top_k: fake_rerank(query, candidates, top_k))
    text = "My baby has a fever and convulsions, infant"
    old = asyncio.run(Retriever(manager, reranker=None).retrieve(fake_embed(text), AgeGroup.INFANT, text))
    new = build(manager, matcher, graph, "R0").search(text, AgeGroup.INFANT)
    assert ids(new.chunks) == ids(old)
    assert new.concepts == [] and new.weights == {} and set(new.sources) == {"A"}


def test_every_chunk_keeps_the_fields_the_old_retriever_gave(manager, matcher, graph):
    out = build(manager, matcher, graph).search("fever and convulsions", AgeGroup.INFANT)
    for chunk in out.chunks:
        for key in ("chunk_id", "score", "text", "source_authority", "age_group", "age_groups", "doc_id",
                    "source_id", "license_spdx", "rerank_score", "matched_concepts", "via"):
            assert key in chunk


# -- reading the message --------------------------------------------------------------------------

def test_absent_concepts_are_not_searched_for(manager, matcher, graph):
    out = build(manager, matcher, graph, "R2").search("No fever but convulsions", AgeGroup.INFANT)
    assert out.concepts == [CONVULSIONS]
    assert out.concept_query == "convulsions"
    assert out.weights == {CONVULSIONS: 1.0}
    assert "1" not in out.sources["C"] and "5" not in out.sources["C"]


def test_a_measurement_adds_the_finding_it_proves(manager, matcher, graph):
    r = build(manager, matcher, graph, "R2")
    concepts, age = r.read_concepts("He is breathing 62 breaths per minute, 6 months old")
    assert concepts == [FAST_BREATHING] and age == 180
    low, _ = r.read_concepts("He is breathing 30 breaths per minute, 6 months old")
    assert low == []


def test_age_given_by_the_caller_wins_over_the_age_in_the_message(manager, matcher, graph):
    r = build(manager, matcher, graph, "R2")
    concepts, age = r.read_concepts("breathing 62 breaths per minute", age_days=300)
    assert age == 300 and concepts == [FAST_BREATHING]


def test_concepts_come_in_order_of_mention(manager, matcher, graph):
    r = build(manager, matcher, graph)
    assert r.read_concepts("convulsions and then a fever")[0] == [CONVULSIONS, FEVER]
    assert r.read_concepts("fever and then convulsions")[0] == [FEVER, CONVULSIONS]


# -- the four variants ----------------------------------------------------------------------------

def test_each_variant_adds_one_source(manager, matcher, graph):
    text = "fever and convulsions"
    sources = {v: set(build(manager, matcher, graph, v).search(text, AgeGroup.INFANT).sources) for v in VARIANTS}
    assert sources == {"R0": {"A"}, "R1": {"A", "B"}, "R2": {"A", "B", "C"}, "R3": {"A", "B", "C"}}


def test_r3_reaches_a_chunk_that_only_the_graph_knows_about(manager, matcher, graph):
    """Chunk 3 is tagged only with the classification a rule concludes from convulsions; its words match nothing."""
    text = "convulsions"
    r2 = build(manager, matcher, graph, "R2", candidate_k=3).search(text, AgeGroup.INFANT)
    r3 = build(manager, matcher, graph, "R3", candidate_k=3).search(text, AgeGroup.INFANT)
    assert "3" not in r2.sources["C"]
    assert "3" in r3.sources["C"] and "3" in r3.fused
    assert r3.weights[CONVULSIONS] == 1.0 and r3.weights[B10] == 0.5


def test_source_c_scores_by_weight_times_tag_score(manager, matcher, graph):
    out = build(manager, matcher, graph, "R2").search("fever and convulsions", AgeGroup.INFANT)
    # chunk 8: 1.0 * 0.6 (fever) + 1.0 * 1.0 (convulsions) beats chunk 2 (1.0) and chunks 1 and 5 (1.0)
    assert out.sources["C"][0] == "8"


def test_matched_concepts_and_via_explain_each_chunk(manager, matcher, graph):
    out = build(manager, matcher, graph, "R2").search("fever and convulsions", AgeGroup.INFANT, )
    by_id = {c["chunk_id"]: c for c in out.chunks}
    assert by_id["8"]["matched_concepts"] == [CONVULSIONS, FEVER]      # best-scoring tag first
    assert "C" in by_id["8"]["via"] and "A" in by_id["8"]["via"]


def test_no_concept_read_behaves_as_r0(manager, matcher, graph):
    calls = []

    def spy(text):
        calls.append(text)
        return fake_embed(text)

    r3 = GraphRetriever(manager, embed=spy, rerank=fake_rerank, onto=matcher.onto, matcher=matcher, graph=graph)
    out = r3.search("feeding", AgeGroup.INFANT)
    r0 = build(manager, matcher, graph, "R0").search("feeding", AgeGroup.INFANT)
    assert out.fell_back and out.concepts == [] and set(out.sources) == {"A"}
    assert ids(out.chunks) == ids(r0.chunks)
    assert calls == ["feeding"]                 # no second embedding for an empty concept query


# -- age ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("variant", VARIANTS)
def test_age_group_filter_applies_to_every_source(manager, matcher, graph, variant):
    out = build(manager, matcher, graph, variant, top_k=8).search("fever and convulsions", AgeGroup.NEWBORN)
    returned = {c["chunk_id"] for c in out.chunks} | {i for ids_ in out.sources.values() for i in ids_}
    assert returned <= {"2", "3", "5", "7"}      # newborn or "all" chunks only
    assert "5" in returned
    out_infant = build(manager, matcher, graph, variant, top_k=8).search("fever and convulsions", AgeGroup.INFANT)
    assert "5" not in {c["chunk_id"] for c in out_infant.chunks}


# -- language -------------------------------------------------------------------------------------

def test_vietnamese_reranks_with_the_english_concept_query(manager, matcher, graph):
    text = "Bé 8 tháng sốt, co giật"
    vi = build(manager, matcher, graph, "R3").search(text, AgeGroup.INFANT, lang="vi")
    en = build(manager, matcher, graph, "R3").search(text, AgeGroup.INFANT, lang="en")
    assert vi.concept_query and vi.rerank_query == vi.concept_query
    assert en.rerank_query == text
    r0 = build(manager, matcher, graph, "R0").search(text, AgeGroup.INFANT, lang="vi")
    assert r0.rerank_query == text              # the baseline has nothing else to read


def test_vietnamese_message_finds_the_chunks_through_the_concept_query(manager, matcher, graph):
    text = "Bé 8 tháng sốt, co giật"       # no English word the fake embedder knows
    r0 = build(manager, matcher, graph, "R0").search(text, AgeGroup.INFANT, lang="vi")
    r3 = build(manager, matcher, graph, "R3").search(text, AgeGroup.INFANT, lang="vi")
    assert "8" not in ids(r0.chunks)
    assert "8" in ids(r3.chunks)


# -- robustness -----------------------------------------------------------------------------------

def test_a_collection_without_tags_still_works(matcher, graph):
    manager = make_manager(tagged=False)
    out = build(manager, matcher, graph).search("fever and convulsions", AgeGroup.INFANT)
    assert out.sources["C"] == [] and out.chunks
    assert out.chunks[0]["matched_concepts"] == []


def test_empty_text_returns_nothing(manager, matcher, graph):
    assert build(manager, matcher, graph).search("   ", AgeGroup.INFANT).chunks == []


def test_unknown_variant_is_refused(manager, matcher, graph):
    with pytest.raises(ValueError):
        build(manager, matcher, graph, "R9")


def test_result_is_repeatable_and_timed(manager, matcher, graph):
    r = build(manager, matcher, graph)
    first = r.search("fever and convulsions", AgeGroup.INFANT)
    second = r.search("fever and convulsions", AgeGroup.INFANT)
    assert ids(first.chunks) == ids(second.chunks) and first.fused == second.fused
    for step in ("read", "embed_a", "search_a", "embed_b", "search_b", "expand", "search_c", "fuse", "rerank", "total"):
        assert first.timings_ms[step] >= 0
    assert first.timings_ms["total"] >= first.timings_ms["rerank"]


def test_async_retrieve_returns_the_same_chunks(manager, matcher, graph):
    r = build(manager, matcher, graph)
    sync = r.search("fever and convulsions", AgeGroup.INFANT).chunks
    got = asyncio.run(r.retrieve("fever and convulsions", AgeGroup.INFANT))
    assert ids(got) == ids(sync)


# -- QdrantManager.search_by_concepts -------------------------------------------------------------

def test_search_by_concepts_scores_by_weight_times_tag_score(manager):
    hits = manager.search_by_concepts({COUGH: 1.0, FAST_BREATHING: 0.5}, ["infant", "all"], 10)
    assert ids(hits) == ["6"]
    assert hits[0]["score"] == pytest.approx(0.8 * 1.0 + 0.4 * 0.5)


def test_search_by_concepts_orders_ties_by_id_and_respects_limit_and_age(manager):
    both = manager.search_by_concepts({FEVER: 1.0}, ["infant", "newborn"], 10)
    assert ids(both) == ["1", "5", "8"]          # 1.0, 1.0 (tie: lower id first), 0.6
    assert ids(manager.search_by_concepts({FEVER: 1.0}, ["infant", "newborn"], 1)) == ["1"]
    assert ids(manager.search_by_concepts({FEVER: 1.0}, ["newborn"], 10)) == ["5"]


def test_search_by_concepts_without_weights_or_tags_is_empty(manager):
    assert manager.search_by_concepts({}, ["infant"], 10) == []
    assert manager.search_by_concepts({"PO:nothing": 1.0}, None, 10) == []


def test_search_by_concepts_pages_through_many_points():
    client = QdrantClient(":memory:")
    client.create_collection("kb", vectors_config=qm.VectorParams(size=2, distance=qm.Distance.COSINE))
    client.upsert("kb", [qm.PointStruct(id=i, vector=[1.0, 0.0],
                                        payload={"text": "t", "age_groups": ["all"], "concepts": [FEVER],
                                                 "concept_scores": {FEVER: i / 1000}})
                         for i in range(1, 601)])
    hits = QdrantManager("x", 0, "kb", client=client).search_by_concepts({FEVER: 1.0}, ["infant", "all"], 3)
    assert ids(hits) == ["600", "599", "598"]   # the best chunks are beyond the first page of 256


def test_search_by_concepts_ties_are_ordered_by_chunk_id():
    client = QdrantClient(":memory:")
    client.create_collection("kb", vectors_config=qm.VectorParams(size=2, distance=qm.Distance.COSINE))
    uuids = ["f0000000-0000-0000-0000-000000000001", "a0000000-0000-0000-0000-000000000002",
             "c0000000-0000-0000-0000-000000000003"]
    client.upsert("kb", [qm.PointStruct(id=u, vector=[1.0, 0.0],
                                        payload={"text": "t", "age_groups": ["all"], "concepts": [FEVER],
                                                 "concept_scores": {FEVER: 1.0}}) for u in uuids])
    hits = QdrantManager("x", 0, "kb", client=client).search_by_concepts({FEVER: 1.0}, None, 10)
    assert ids(hits) == sorted(uuids)
