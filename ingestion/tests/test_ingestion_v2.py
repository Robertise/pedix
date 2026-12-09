"""Tests for the ingestion v2 building blocks: registry/license gate, dedup, multi-label age tags.

Run from code/ingestion:  python -m pytest tests -q
(No Qdrant, AWS or PyMuPDF needed.)
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from registry import LicenseGateError, Source, get_source, load_registry  # noqa: E402
from dedup import content_hash, dedup_texts, normalize  # noqa: E402
from metadata_tagger import MetadataTagger  # noqa: E402

REGISTRY = Path(__file__).resolve().parents[1] / "sources.yaml"


def _src(**over):
    base = dict(source_id="s1", title="t", publisher="p", authority="WHO", file="data/x.md",
                language="en", license_spdx="CC-BY-NC-SA-3.0-IGO", ai_use_permitted="yes",
                source_url="https://example.org/x", attribution="Source: X", version="1")
    base.update(over)
    return Source(**base)


# ── registry / gate ─────────────────────────────────────────────────────────
def test_real_registry_loads_and_has_unique_doc_ids():
    reg = load_registry(REGISTRY)
    assert len({s.doc_id for s in reg.values()}) == len(reg)


def test_doc_id_is_deterministic_and_version_sensitive():
    assert _src().doc_id == _src().doc_id
    assert _src().doc_id != _src(version="2").doc_id
    assert _src().doc_id != _src(source_id="s2").doc_id


@pytest.mark.parametrize("over", [
    {"ai_use_permitted": "unknown"},
    {"ai_use_permitted": "no"},
    {"status": "quarantined"},
    {"status": "superseded"},
    {"source_url": ""},
    {"attribution": ""},
])
def test_gate_blocks(over):
    with pytest.raises(LicenseGateError):
        _src(**over).check_gate()


def test_gate_passes_for_complete_open_source():
    _src().check_gate()


def test_unknown_source_id_refused():
    with pytest.raises(LicenseGateError):
        get_source(load_registry(REGISTRY), "does-not-exist")


def test_legacy_sources_pass_but_new_unknown_license_is_blocked():
    reg = load_registry(REGISTRY)
    for s in reg.values():
        s.check_gate()                      # legacy: grandfathered; new: strict checks pass
        if s.status == "active":            # every NEW source must be fully documented
            assert s.ai_use_permitted == "yes" and s.source_url and s.attribution
            assert (Path(__file__).resolve().parents[1] / s.file).exists()
    with pytest.raises(LicenseGateError):   # same weak metadata as a NEW source is refused
        _src(ai_use_permitted="unknown").check_gate()


def test_chunk_payload_contract_fields():
    f = _src(language="vi").chunk_payload_fields()
    for k in ("source_id", "language", "license_spdx", "source_url", "doc_version"):
        assert k in f
    assert f["language"] == "vi"


# ── dedup ───────────────────────────────────────────────────────────────────
def test_hash_ignores_case_punctuation_whitespace():
    assert content_hash("Fever,  in babies!") == content_hash("fever in   babies")
    assert normalize("A, B.") == "a b"


def test_exact_and_cross_document_dupes_dropped():
    texts = ["Give fluids often.", "Give fluids often!", "Seek care now for stiff neck."]
    r = dedup_texts(texts, known_hashes={content_hash("Seek care now for stiff neck.")})
    assert r.keep == [0]
    assert len(r.exact_dupes) == 2


def test_near_duplicate_dropped_but_conflicting_text_kept():
    base = "A child with fever lasting five days or more should be assessed face to face by a clinician today"
    near = base + " please"
    conflict = ("A child with fever lasting three days or more should be assessed face to face "
                "by a clinician tomorrow")
    r = dedup_texts([base, near, conflict])
    assert 0 in r.keep and 1 not in r.keep
    assert 2 in r.keep, "conflicting statements must both survive"


# ── multi-label age tags ────────────────────────────────────────────────────
def test_age_groups_is_superset_of_primary_label():
    t = MetadataTagger(pdf_path="data/x.md")
    text = "for a newborn and for a toddler the thresholds differ".lower()
    groups = t._detect_age_groups(text)
    assert "newborn" in groups and "toddler" in groups
    assert t._detect_age_group(text) in groups


def test_untagged_text_is_universal():
    assert MetadataTagger._detect_age_groups("keep the skin clean and dry") == ["all"]


def test_payload_dict_has_age_groups_list():
    t = MetadataTagger(pdf_path="data/x.md")
    d = t.tag("newborn and toddler care", source_override="WHO").to_dict()
    assert isinstance(d["age_groups"], list) and d["age_groups"]
