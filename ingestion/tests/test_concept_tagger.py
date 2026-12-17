"""Tests for ingestion/concept_tagger.py (T2.4b): scoring, and safe writes on an in-memory Qdrant.

Run from code/ingestion:  python -m pytest tests -q
(No Docker, AWS or network: QdrantClient(":memory:") stands in for the real collection.)
"""
import json
import sys
import uuid
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import concept_tagger as ct  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402
from qdrant_client.http import models as qm  # noqa: E402

COLLECTION = "kb_test"

TEXTS = [
    ("Convulsions", "The child had convulsions. Convulsions with fever need urgent care. Fever is common."),
    ("Fever", "Fever is a common complaint. Measure the temperature if there is fever."),
    ("Diarrhoea", "Assess dehydration: some dehydration needs ORS. The child has no fever."),
    ("Breathing", "Look for chest wall indrawing and signs of shock. Check capillary refill."),
    ("Ears", "Fever and ear pain."),
    ("", "Wash hands before preparing food."),
]


@pytest.fixture(scope="module")
def tagger():
    return ct.ConceptTagger()


def _client(texts=TEXTS):
    client = QdrantClient(":memory:")
    client.create_collection(COLLECTION, vectors_config=qm.VectorParams(size=3, distance=qm.Distance.COSINE))
    points = []
    for i, (title, text) in enumerate(texts):
        points.append(qm.PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"chunk-{i}")),
            vector=[1.0, float(i), 0.5],
            payload={"text": text, "section_title": title, "source_id": "src", "chunk_index": i,
                     "age_group": "child", "language": "en"},
        ))
    client.upsert(COLLECTION, points, wait=True)
    return client


def _snapshot(client):
    points, _ = client.scroll(COLLECTION, limit=100, with_payload=True, with_vectors=True)
    return {str(p.id): (p.payload, list(p.vector)) for p in points}


def _by_index(client):
    points, _ = client.scroll(COLLECTION, limit=100, with_payload=True)
    return {p.payload["chunk_index"]: p.payload for p in points}


def _run(client, tagger, tmp_path, apply):
    return ct.tag_collection(client, COLLECTION, tagger, apply=apply, out_dir=tmp_path / "out",
                             report_path=tmp_path / "report.md")


# ── scoring (pure) ──────────────────────────────────────────────────────────
def test_idf_ranks_the_rare_concept_above_the_common_one(tagger):
    chunks = [ct.ChunkInput(str(i), text) for i, (_, text) in enumerate(TEXTS)]
    first = tagger.tag(chunks)[0]
    assert first.concepts[0] == "PO:ds_convulsions"       # 2 mentions, 1 chunk
    assert first.scores["PO:ds_convulsions"] == 1.0
    assert "PO:fd_fever" not in first.scores or first.scores["PO:fd_fever"] < 1.0   # in 4 of 6 chunks


def test_negated_mentions_still_count(tagger):
    assert tagger.count("The child has no fever.")["PO:fd_fever"] == 1


def test_hidden_terms_and_classification_labels_are_read(tagger):
    counts = tagger.count("Look for chest wall indrawing and signs of shock. Some dehydration needs ORS.")
    assert counts["PO:fd_chest_indrawing"] == 1
    assert counts["PO:ds_shock_signs"] == 1
    # one label, two age bands: both rows are tagged and age filtering happens at retrieval
    assert counts["PO:cls_c_b5_some_dehydration"] == 1
    assert counts["PO:cls_yi_a10_some_dehydration"] == 1


def test_longest_classification_label_wins(tagger):
    counts = tagger.count("Severe anaemia needs a transfusion.")
    assert counts["PO:cls_c_b23_severe_anaemia"] == 1
    assert "PO:cls_c_b24_anaemia" not in counts


def test_ambiguous_and_finding_labels_are_not_classification_tags(tagger):
    assert "pneumonia" in tagger.ambiguous_labels          # young-infant row vs child rows
    assert "fever" in tagger.finding_labels
    counts = tagger.count("Pneumonia is common. Fever is common.")
    assert "PO:cls_yi_a3_pneumonia" not in counts
    assert "PO:cls_c_b11_fever" not in counts
    assert counts["PO:fd_fever"] == 1


def test_title_boost(tagger):
    df = Counter({"PO:fd_fever": 1, "PO:fd_cough": 1})
    counts = Counter({"PO:fd_fever": 1, "PO:fd_cough": 1})
    scores = tagger.score(counts, {"PO:fd_cough"}, df, 10)
    assert list(scores) == ["PO:fd_cough", "PO:fd_fever"]
    assert scores["PO:fd_fever"] == pytest.approx(1 / 1.5, abs=1e-4)


def test_keep_ratio_and_top_k():
    tg = ct.ConceptTagger(config=ct.TaggerConfig(keep_ratio=0.9, top_k=2))
    df = Counter({f"PO:c{i}": 1 for i in range(5)} | {"PO:common": 9})
    counts = Counter({f"PO:c{i}": 1 for i in range(5)} | {"PO:common": 1})
    scores = tg.score(counts, set(), df, 10)
    assert len(scores) == 2                                 # top_k
    assert "PO:common" not in scores                        # below 90% of the best
    assert max(scores.values()) == 1.0


def test_keep_ratio_drops_weak_concepts_even_with_room_left():
    tg = ct.ConceptTagger(config=ct.TaggerConfig(keep_ratio=0.5, top_k=8))
    df = Counter({"PO:rare": 1, "PO:common": 9})
    scores = tg.score(Counter({"PO:rare": 1, "PO:common": 1}), set(), df, 10)
    assert list(scores) == ["PO:rare"]                       # common scores ~0.07 of rare


def test_classification_labels_match_whole_words_only(tagger):
    assert not any(c.startswith("PO:cls_") for c in tagger.count("hypoanaemiac dysenteryish"))
    assert tagger.count("Dysentery: give ciprofloxacin.")["PO:cls_c_b9_dysentery"] == 1


def test_no_mentions_gives_no_tags(tagger):
    assert tagger.score(Counter(), set(), Counter(), 5) == {}


@pytest.mark.parametrize("bad", [{"keep_ratio": 0}, {"keep_ratio": 1.5}, {"top_k": 0}])
def test_config_is_validated(bad):
    with pytest.raises(ValueError):
        ct.TaggerConfig(**bad)


# ── Qdrant writes ───────────────────────────────────────────────────────────
def test_dry_run_writes_nothing_to_qdrant(tagger, tmp_path):
    client = _client()
    before = _snapshot(client)
    s = _run(client, tagger, tmp_path, apply=False)
    assert _snapshot(client) == before
    assert s["written"] == 0 and s["chunks"] == len(TEXTS)
    assert (tmp_path / "report.md").exists()
    assert len((tmp_path / "out" / "concept_tags.jsonl").read_text().splitlines()) == len(TEXTS)


def test_apply_adds_three_keys_and_keeps_everything_else(tagger, tmp_path):
    client = _client()
    before = _snapshot(client)
    s = _run(client, tagger, tmp_path, apply=True)
    after = _snapshot(client)
    assert s["written"] == len(TEXTS) and s["backup"] is None          # nothing to back up the first time
    for pid, (payload, vector) in before.items():
        new_payload, new_vector = after[pid]
        assert new_vector == vector
        assert {k: v for k, v in new_payload.items() if k not in ct.PAYLOAD_KEYS} == payload
        assert set(ct.PAYLOAD_KEYS) <= set(new_payload)
        assert new_payload["concepts"] == list(new_payload["concept_scores"])
        assert new_payload["concepts_meta"]["ontology"] == tagger.onto.version
    rows = _by_index(client)
    assert rows[0]["concepts"][0] == "PO:ds_convulsions"
    assert rows[5]["concepts"] == [] and rows[5]["concept_scores"] == {}


def test_tags_can_be_filtered_by_concept(tagger, tmp_path):
    client = _client()
    _run(client, tagger, tmp_path, apply=True)
    hits, _ = client.scroll(COLLECTION, scroll_filter=qm.Filter(must=[qm.FieldCondition(
        key="concepts", match=qm.MatchAny(any=["PO:fd_chest_indrawing"]))]), limit=10, with_payload=True)
    assert [h.payload["chunk_index"] for h in hits] == [3]


def test_apply_twice_is_idempotent_and_backs_up_the_old_tags(tagger, tmp_path):
    client = _client()
    _run(client, tagger, tmp_path, apply=True)
    first = _snapshot(client)
    s = _run(client, tagger, tmp_path, apply=True)
    assert _snapshot(client) == first
    assert s["already_tagged"] == len(TEXTS) and s["stale"] == 0 and s["would_change"] == 0
    backup = [json.loads(line) for line in Path(s["backup"]).read_text().splitlines()]
    assert len(backup) == len(TEXTS)
    assert all(set(row["payload"]) == set(ct.PAYLOAD_KEYS) for row in backup)


def test_new_scores_replace_old_ones_whole(tagger, tmp_path):
    client = _client()
    pid = str(uuid.uuid5(uuid.NAMESPACE_URL, "chunk-0"))
    client.set_payload(COLLECTION, {"concepts": ["PO:old"], "concept_scores": {"PO:old": 1.0},
                                    "concepts_meta": {"fingerprint": "old", "tagger": "0"}}, points=[pid], wait=True)
    s = _run(client, tagger, tmp_path, apply=True)
    assert s["stale"] == 1 and s["would_change"] == 1
    payload = _by_index(client)[0]
    assert "PO:old" not in payload["concept_scores"] and "PO:old" not in payload["concepts"]


def test_rollback_restores_the_original_payload(tagger, tmp_path):
    client = _client()
    before = _snapshot(client)
    _run(client, tagger, tmp_path, apply=True)
    assert ct.rollback(client, COLLECTION) == len(TEXTS)
    assert _snapshot(client) == before
    assert ct.rollback(client, COLLECTION) == 0             # nothing left to remove


def test_restore_puts_back_a_backup(tagger, tmp_path):
    client = _client()
    _run(client, tagger, tmp_path, apply=True)
    tagged = _snapshot(client)
    s = _run(client, ct.ConceptTagger(config=ct.TaggerConfig(top_k=1)), tmp_path, apply=True)
    assert _snapshot(client) != tagged
    ct.restore(client, COLLECTION, Path(s["backup"]))
    assert _snapshot(client) == tagged


def test_report_has_numbers_but_no_document_text(tagger, tmp_path):
    client = _client()
    _run(client, tagger, tmp_path, apply=False)
    report = (tmp_path / "report.md").read_text()
    assert f"| Chunks with at least one concept | 5 / {len(TEXTS)}" in report
    assert "Gap map" in report and "`PO:fd_low_muac`" in report
    for _, text in TEXTS:
        for sentence in text.split(". "):
            if len(sentence) > 25:
                assert sentence not in report


def test_report_is_deterministic(tagger, tmp_path):
    client = _client()
    _run(client, tagger, tmp_path, apply=False)
    first = (tmp_path / "report.md").read_text()
    _run(client, tagger, tmp_path, apply=False)
    assert (tmp_path / "report.md").read_text() == first


def test_cli_refuses_a_missing_collection(monkeypatch):
    monkeypatch.setattr(ct, "QdrantClient", lambda **kw: QdrantClient(":memory:"))
    assert ct.main(["--collection", "does_not_exist"]) == 1


def test_cli_dry_run_by_default(monkeypatch, tmp_path, tagger):
    client = _client()
    before = _snapshot(client)
    monkeypatch.setattr(ct, "QdrantClient", lambda **kw: client)
    code = ct.main(["--collection", COLLECTION, "--report", str(tmp_path / "r.md"), "--out-dir", str(tmp_path / "o")])
    assert code == 0 and _snapshot(client) == before
    assert ct.main(["--collection", COLLECTION, "--apply", "--report", str(tmp_path / "r.md"),
                    "--out-dir", str(tmp_path / "o")]) == 0
    assert _snapshot(client) != before
    assert ct.main(["--collection", COLLECTION, "--rollback"]) == 0
    assert _snapshot(client) == before


# ── run_ingestion hook ──────────────────────────────────────────────────────
@pytest.fixture
def run_ingestion(monkeypatch):
    """Import run_ingestion without the heavy model libraries (the hook does not embed anything)."""
    import types
    for name, attrs in {"sentence_transformers": {"SentenceTransformer": object}, "fitz": {}}.items():
        try:
            __import__(name)
        except ImportError:
            monkeypatch.setitem(sys.modules, name, types.SimpleNamespace(**attrs))
    monkeypatch.delitem(sys.modules, "run_ingestion", raising=False)
    import run_ingestion as ri
    return ri


def test_ingestion_indexes_concepts_and_can_skip_tagging(run_ingestion):
    assert "concepts" in run_ingestion.INDEXED_PAYLOAD_FIELDS
    args = run_ingestion.build_arg_parser().parse_args(["--source-id", "x", "--skip-concepts"])
    assert args.skip_concepts is True


def test_ingestion_hook_tags_the_whole_collection(run_ingestion, tmp_path):
    client = _client()
    assert run_ingestion.retag_concepts(client, COLLECTION, out_dir=tmp_path / "out",
                                        report_path=tmp_path / "report.md") is True
    assert all("concepts" in p for p in _by_index(client).values())


def test_ingestion_hook_failure_is_not_fatal(run_ingestion, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ontology missing")
    monkeypatch.setattr(ct, "tag_collection", boom)
    assert run_ingestion.retag_concepts(_client(), COLLECTION) is False


# ── context paragraph (T2.4c finding) ───────────────────────────────────────
ENRICHED = ("This section from Chapter 4 addresses children with cough or difficult breathing.\n\n"
            "Give oxygen when there is hypoxaemia.")


def test_body_text_drops_the_context_paragraph():
    assert ct.body_text(ENRICHED) == "Give oxygen when there is hypoxaemia."


@pytest.mark.parametrize("text", [
    "Give oxygen when there is hypoxaemia.",                           # enrichment skipped: one block
    "Thick secretions block the airway.\n\nSuction gently.",           # first block is the chunk itself
    "This section from Chapter 4 addresses cough.\n\n",                # nothing after the context
    "This section " + "x" * 1300 + "\n\nBody.",                        # too long to be a context
])
def test_body_text_keeps_text_without_a_context(text):
    assert ct.body_text(text) == text


def test_context_is_left_out_unless_asked(tagger):
    chunks = [ct.ChunkInput("0", ENRICHED), ct.ChunkInput("1", "Wash hands.")]
    body = tagger.tag(chunks)[0]
    assert "PO:fd_cough" not in body.counts and "PO:fd_low_oxygen_saturation" in body.counts
    with_ctx = ct.ConceptTagger(config=ct.TaggerConfig(with_context=True)).tag(chunks)[0]
    assert "PO:fd_cough" in with_ctx.counts
    assert tagger.meta()["context"] is False


def test_legacy_points_report_their_source_doc(tmp_path, tagger):
    client = _client(TEXTS[:2])
    pid = str(uuid.uuid5(uuid.NAMESPACE_URL, "chunk-0"))
    client.delete_payload(COLLECTION, keys=["source_id"], points=[pid], wait=True)
    client.set_payload(COLLECTION, {"source_doc": "WHO Pocket Book"}, points=[pid], wait=True)
    s = _run(client, tagger, tmp_path, apply=False)
    assert "WHO Pocket Book" in s["by_source"]
