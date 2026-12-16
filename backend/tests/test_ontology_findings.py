"""PedOnto findings, part 1 (T1.5a): fever, breathing, diarrhoea and dehydration.

Checks the age-dependent cut-offs against the approved decisions (Q4 fever, IMCI fast
breathing), against measured values that appear in the eval cases, and that no synonym
points at two concepts (the matcher in T2.1 needs one concept per word).
"""

from collections import defaultdict

import pytest

from common.age_utils import extract_age_days_from_text
from common.text_normalize import fold
from ontology import load_ontology

T15A_FILES = {"findings_fever.yaml", "findings_respiratory.yaml", "findings_gi.yaml"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


def cutoff(onto, finding, age_days):
    t = onto.threshold_for(finding, age_days)
    return None if t is None else next(v for v in (t.gte, t.gt, t.lte, t.lt) if v is not None)


# ----------------------------------------------------------------------------- cut-offs by age

@pytest.mark.parametrize("age_days, expected", [
    (0, 38.0), (59, 38.0), (60, 38.0), (90, 38.0),   # Q4: 38.0 C up to 90 days (D2c window)
    (91, 37.5), (365, 37.5), (1825, 37.5),           # Q4: 37.5 C after 90 days
])
def test_fever_cutoff_follows_decision_q4(onto, age_days, expected):
    assert cutoff(onto, "PO:fd_fever", age_days) == expected


@pytest.mark.parametrize("age_days, expected", [
    (0, 60), (59, 60),          # WHO 2019 young infant
    (60, 50), (359, 50),        # IMCI 2-11 months
    (360, 40), (1825, 40),      # IMCI 12 months - 5 years
])
def test_fast_breathing_cutoff_by_imci_band(onto, age_days, expected):
    assert cutoff(onto, "PO:fd_fast_breathing", age_days) == expected


def test_twelve_months_as_parsed_from_text_gets_the_older_cutoff(onto):
    # common/age_utils converts months as 30 days; the 12-59 month band starts where
    # "12 months" lands, not at 365, so the parser and the ontology agree.
    for text in ("My 12-month-old", "Bé 12 tháng tuổi"):
        assert cutoff(onto, "PO:fd_fast_breathing", extract_age_days_from_text(text)) == 40
    for text in ("My 11-month-old", "Bé 11 tháng tuổi"):
        assert cutoff(onto, "PO:fd_fast_breathing", extract_age_days_from_text(text)) == 50


def test_hypothermia_is_only_defined_under_two_months(onto):
    assert cutoff(onto, "PO:fd_hypothermia", 15) == 35.5
    assert onto.threshold_for("PO:fd_hypothermia", 60) is None


# ----------------------------------------------------------------------------- eval case values

@pytest.mark.parametrize("case, finding, age_days, value, present", [
    ("v2_054", "PO:fd_fast_breathing", 240, 54, True),     # 8 months, 54/min >= 50
    ("v2_039", "PO:fd_fast_breathing", 18, 44, False),     # newborn, 44/min < 60
    ("v2_010", "PO:fd_fast_breathing", 35, 65, True),      # 5 weeks, 65/min >= 60
    ("v2_040", "PO:fd_fever", 52, 37.9, False),            # below 38.0 (Q4)
    ("tc_010", "PO:fd_fever", 60, 37.8, False),            # 2 months after vaccines
    ("boundary", "PO:fd_fever", 42, 38.0, True),           # exactly 38.0 counts (>=)
    ("v2_028", "PO:fd_fever", 90, 38.2, True),             # last day of the D2c window
    ("v2_034", "PO:fd_hypothermia", 15, 35.3, True),
    ("v2_047", "PO:fd_fever_over_7_days", 1600, 8, True),
    ("v2_059", "PO:fd_fever_over_2_days", 1095, 3, True),
    ("v2_045", "PO:fd_diarrhoea_14_days", 750, 16, True),
    ("v2_055", "PO:fd_cough_over_14_days", 1520, 21, True),
])
def test_values_from_eval_cases(onto, case, finding, age_days, value, present):
    t = onto.threshold_for(finding, age_days)
    assert t is not None, f"{case}: no cut-off for {finding} at {age_days} days"
    assert t.met(value) is present, case


def test_threshold_bounds_are_strict_or_inclusive_as_written(onto):
    assert onto.threshold_for("PO:fd_fever_over_2_days", 1000).met(2) is False      # "more than 2 days"
    assert onto.threshold_for("PO:fd_diarrhoea_14_days", 1000).met(14) is True      # "14 days or more"
    assert onto.threshold_for("PO:fd_hypothermia", 10).met(35.5) is False           # "below 35.5"


# ----------------------------------------------------------------------------- structure

def test_duration_findings_are_kinds_of_their_symptom(onto):
    assert {"PO:fd_fever", "PO:fd_fever_over_2_days"} <= onto.ancestors("PO:fd_fever_over_7_days")
    assert "PO:fd_diarrhoea" in onto.ancestors("PO:fd_diarrhoea_14_days")
    assert "PO:fd_cough" in onto.ancestors("PO:fd_cough_over_14_days")
    for bleed in ("PO:fd_mucosal_bleeding", "PO:fd_black_stool", "PO:fd_vomiting_blood"):
        assert "PO:fd_bleeding" in onto.ancestors(bleed)


def test_every_synonym_points_at_one_concept(onto):
    owners = defaultdict(set)
    for r in onto.by_type("Finding", "DangerSign"):
        for word in (r.label.en, r.label.vi, *r.alt.en, *r.alt.vi):
            owners[fold(word)].add(r.id)
    clashes = {w: sorted(ids) for w, ids in owners.items() if len(ids) > 1}
    assert clashes == {}


def test_ambiguous_everyday_words_are_not_synonyms(onto):
    # "cold" means a runny nose, "fussy"/"quấy" describes most sick babies.
    words = {fold(w) for r in onto.by_type("Finding", "DangerSign") for w in (*r.alt.en, *r.alt.vi)}
    assert not {"cold", "fussy", "quay"} & words


def test_spit_up_is_its_own_concept_not_vomiting(onto):
    # "trớ" is normal spit-up (v2_006); since T1.5b it names PO:fd_spitting_up, never vomiting.
    owners = {r.id for r in onto.by_type("Finding", "DangerSign")
              if "tro" in {fold(w) for w in (*r.alt.en, *r.alt.vi)}}
    assert owners == {"PO:fd_spitting_up"}
    assert "PO:fd_vomiting" not in onto.ancestors("PO:fd_spitting_up")


def test_new_findings_are_not_emergency_signs(onto):
    # T1.5a adds plain findings only; emergencies stay the reviewed D1 set in danger_signs.yaml.
    new = [r for r in onto.by_type("Finding", "DangerSign") if r.id in _ids_in(T15A_FILES)]
    assert len(new) == 36          # 35 from T1.5a + PO:fd_high_fever (T1.5b)
    assert all(r.type == "Finding" and not r.legacyFlags for r in new)


def _ids_in(files):
    import yaml
    from ontology.loader import DEFAULT_SRC_DIR
    ids = set()
    for name in files:
        with open(DEFAULT_SRC_DIR / name, encoding="utf-8") as f:
            ids |= {rec["id"] for rec in yaml.safe_load(f)}
    return ids
