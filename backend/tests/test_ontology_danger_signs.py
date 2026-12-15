"""PedOnto danger signs (T1.4): Stage 0 keyword coverage and the emergency set (decision D1)."""

import pytest

from ontology import load_ontology
from ontology import coverage
from ontology.loader import OntologyError

BOTH = {"PO:band_young_infant", "PO:band_child"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def packs():
    return coverage.load_packs()


def test_every_stage0_keyword_has_exactly_one_concept(onto, packs):
    assert coverage.problems(onto, packs) == []


def test_both_language_packs_are_covered(packs):
    assert {"en", "vi"} <= set(packs)
    assert set(packs["en"]) == set(packs["vi"]) == set(coverage.LEGACY_BEHAVIOUR)


def test_unambiguous_flags_stay_emergency_at_any_age(onto, packs):
    # cyanosis, bulging fontanelle, seizures, non-blanching rash were never filtered by an LLM:
    # the ontology must not soften any of their keywords.
    rows = coverage.build_rows(onto, packs)
    strict = [r for r in rows if coverage.LEGACY_BEHAVIOUR[r.flag] == "emergency"]
    assert strict and all(r.new_behaviour == "emergency (any age)" for r in strict)


def test_imci_general_danger_signs_are_all_present(onto):
    gds = {d.id for d in onto.by_type("DangerSign") if d.generalDangerSign}
    assert {"PO:ds_unable_to_feed", "PO:ds_vomits_everything", "PO:ds_convulsions",
            "PO:ds_lethargic", "PO:ds_unconscious"} <= gds


def test_general_danger_signs_are_emergencies_for_the_sick_child(onto):
    for d in onto.by_type("DangerSign"):
        if d.generalDangerSign:
            assert "PO:band_child" in d.emergencyFor, d.id


def test_etat_and_d1_signs_are_emergencies_at_any_age(onto):
    for cid in ("PO:ds_central_cyanosis", "PO:ds_not_breathing", "PO:ds_severe_respiratory_distress",
                "PO:ds_stridor", "PO:ds_shock_signs", "PO:ds_non_blanching_rash", "PO:ds_bulging_fontanelle"):
        assert set(onto.get(cid).emergencyFor) >= BOTH, cid


def test_every_finding_cites_a_source(onto):
    for f in onto.by_type("Finding", "DangerSign"):
        assert f.supportedBy, f"{f.id} has no supportedBy"


def test_report_file_is_up_to_date(onto, packs):
    assert coverage.REPORT_PATH.read_text(encoding="utf-8") == coverage.render(onto, packs), (
        "run: python -m ontology.coverage --write")


MINI_SIGN = """
- id: PO:ds_test
  type: DangerSign
  label: {en: test sign, vi: dấu hiệu thử}
  observability: reported
  emergencyFor: [%s]
  supportedBy:
    - {source: %s}
"""


def _with_sign(tmp_path, band, source):
    src = coverage.CODE_DIR / "ontology" / "src"
    for p in src.glob("*.yaml"):
        (tmp_path / p.name).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "zz_test.yaml").write_text(MINI_SIGN % (band, source), encoding="utf-8")
    return tmp_path


def test_emergency_for_must_be_an_imci_band(tmp_path):
    with pytest.raises(OntologyError, match="Pedix group"):
        load_ontology(_with_sign(tmp_path, "PO:age_infant", "PO:src_who_imci_2014"))


def test_finding_source_must_exist(tmp_path):
    with pytest.raises(OntologyError, match="PO:src_missing"):
        load_ontology(_with_sign(tmp_path, "PO:band_child", "PO:src_missing"))


def test_observability_has_three_levels(tmp_path):
    bad = _with_sign(tmp_path, "PO:band_child", "PO:src_who_imci_2014")
    p = bad / "zz_test.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("observability: reported", "observability: parent"),
                 encoding="utf-8")
    with pytest.raises(OntologyError, match="observability"):
        load_ontology(bad)
