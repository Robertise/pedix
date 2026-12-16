"""PedOnto rules for the sick young infant, birth to 2 months (T1.6), and Pedix rules D2c and Q3.

The rules are checked three ways: the table of reviewed classifications (T1.2 rows A1-A14),
hand-picked boundaries (age 6 / 7, breathing 59 / 60, newborn day 28 / 29), and the labelled
eval cases for babies up to 90 days old, run through `ontology.reference.evaluate`.
"""

import random

import pytest

from ontology import load_ontology
from ontology.reference import _rule_fires, evaluate
from scripts.eval_data import loader

IMCI = "PO:src_who_young_infant_2019"

# T1.2 table A (as approved, with Q1): classification -> (colour, urgency)
TABLE_A = {
    "PO:cls_yi_a1_critical_illness": ("pink", "emergency"),
    "PO:cls_yi_a2_possible_sbi": ("pink", "urgent"),
    "PO:cls_yi_a3_pneumonia": ("yellow", "urgent"),            # Q1
    "PO:cls_yi_a4_local_infection": ("yellow", "soon"),
    "PO:cls_yi_a5_infection_unlikely": ("green", "self_care"),
    "PO:cls_yi_a6_severe_jaundice": ("pink", "urgent"),
    "PO:cls_yi_a7_jaundice": ("yellow", "soon"),
    "PO:cls_yi_a8_no_jaundice": ("green", "self_care"),
    "PO:cls_yi_a9_severe_dehydration": ("pink", "emergency"),  # ETAT, D1
    "PO:cls_yi_a10_some_dehydration": ("yellow", "urgent"),    # Q1
    "PO:cls_yi_a11_no_dehydration": ("green", "self_care"),
    "PO:cls_yi_a12_very_low_weight": ("pink", "urgent"),
    "PO:cls_yi_a13_feeding_problem": ("yellow", "routine"),    # Q1
    "PO:cls_yi_a14_no_feeding_problem": ("green", "self_care"),
}
PEDIX = {
    "PO:cls_pedix_fever_under_3_months": "urgent",                       # D2c
    "PO:cls_pedix_fever_under_3_months_with_danger": "emergency",        # D2c
    "PO:cls_pedix_newborn_complaint": "soon",                            # Q3
}
CARE_FOR = {"emergency": "PO:care_emergency_department", "urgent": "PO:care_hospital_same_day",
            "soon": "PO:care_clinic_24h", "routine": "PO:care_clinic_routine", "self_care": "PO:care_home"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


def urgency(onto, age, present=(), **measurements):
    return evaluate(onto, age, present, measurements).urgency


# ----------------------------------------------------------------------------- the reviewed table

def test_every_classification_matches_table_a(onto):
    for cls_id, (color, expected) in TABLE_A.items():
        cls = onto.get(cls_id)
        assert cls.color == color, cls_id
        assert onto.urgency_of(cls_id).value == expected, cls_id
    for cls_id, expected in PEDIX.items():
        assert onto.urgency_of(cls_id).value == expected, cls_id


def young_infant_classifications(onto):
    """The classifications of rules_young_infant.yaml (the child file has its own tests)."""
    return [c for c in onto.by_type("Classification") if c.id.startswith("PO:cls_yi_") or c.id in PEDIX]


def young_infant_rules(onto):
    return [r for r in onto.by_type("TriageRule")
            if r.id.startswith(("PO:rule_yi_", "PO:rule_pedix_d2c_", "PO:rule_pedix_q3_"))]


def test_nothing_else_was_added(onto):
    assert {c.id for c in young_infant_classifications(onto)} == set(TABLE_A) | set(PEDIX)
    assert len(young_infant_rules(onto)) == 14


def test_each_group_has_exactly_one_default_and_the_greens_are_the_defaults(onto):
    for group in (g for g in onto.by_type("AssessmentGroup") if g.id.startswith("PO:grp_yi_")):
        members = [c for c in onto.by_type("Classification") if c.group == group.id]
        assert [c.id for c in members if c.isDefault] and sum(c.isDefault for c in members) == 1, group.id
        assert {c.id for c in members if c.color == "green"} == {c.id for c in members if c.isDefault}


def test_urgency_is_explicit_and_care_setting_follows_it(onto):
    for cls in young_infant_classifications(onto):
        assert cls.hasUrgency, cls.id                        # the colour mapping is never used under 2 months
        assert CARE_FOR[onto.urgency_of(cls.id).value] in cls.recommends, cls.id
        assert sum(r.startswith("PO:care_") for r in cls.recommends) == 1, cls.id


def test_more_severe_colour_is_never_less_urgent_inside_a_group(onto):
    # this is what makes "most severe colour wins" safe: it can only escalate
    order = {"pink": 0, "yellow": 1, "green": 2}
    for group in onto.by_type("AssessmentGroup"):
        members = [c for c in onto.by_type("Classification") if c.group == group.id]
        for a in members:
            for b in members:
                if order[a.color] < order[b.color]:
                    assert onto.urgency_of(a.id).rank <= onto.urgency_of(b.id).rank, (a.id, b.id)


def test_rules_are_cited_to_who_or_to_a_pedix_decision(onto):
    for rule in young_infant_rules(onto):
        sources = {c.source for c in rule.supportedBy}
        expected = "PO:src_pedix_decisions" if rule.id.startswith("PO:rule_pedix_") else IMCI
        assert sources == {expected}, rule.id


def test_a1_signs_are_emergencies_on_their_own_for_the_young_infant(onto):
    # the rule names the classification; `emergencyFor` makes the same signs short-circuit
    rule = onto.get("PO:rule_yi_a1_critical_illness")
    for sign in rule.requiresAny:
        finding = onto.get(sign)
        if finding.type == "DangerSign":
            assert "PO:band_young_infant" in finding.emergencyFor, sign


def test_every_rule_can_fire_from_what_a_parent_can_report(onto):
    # no rule may depend on findings only a clinician can measure
    parent_findings = {f.id for f in onto.by_type("Finding", "DangerSign") if f.observability != "clinician"}
    for rule in young_infant_rules(onto):
        assert _rule_fires(rule, parent_findings - set(rule.excludes)), rule.id


# ----------------------------------------------------------------------------- boundaries

def test_fast_breathing_is_serious_in_week_one_and_pneumonia_from_day_seven(onto):
    week_one = evaluate(onto, 6, [], {"respiratory_rate": 60})
    assert week_one.classifications[:1] == ["PO:cls_yi_a2_possible_sbi"] and week_one.urgency == "urgent"
    day_seven = evaluate(onto, 7, [], {"respiratory_rate": 60})
    assert "PO:cls_yi_a3_pneumonia" in day_seven.classifications
    assert "PO:cls_yi_a2_possible_sbi" not in day_seven.classifications
    assert evaluate(onto, 7, [], {"respiratory_rate": 59}).classifications == [
        "PO:cls_yi_a5_infection_unlikely", "PO:cls_yi_a8_no_jaundice", "PO:cls_yi_a14_no_feeding_problem"]


def test_very_low_weight_only_in_the_first_week(onto):
    assert "PO:cls_yi_a12_very_low_weight" in evaluate(onto, 6, [], {"weight": 1.9}).classifications
    assert "PO:cls_yi_a12_very_low_weight" not in evaluate(onto, 7, [], {"weight": 1.9}).classifications
    assert "PO:cls_yi_a12_very_low_weight" not in evaluate(onto, 6, [], {"weight": 2.0}).classifications


def test_newborn_floor_ends_at_day_28(onto):
    assert urgency(onto, 28, ["PO:fd_blocked_nose"]) == "soon"
    assert urgency(onto, 29, ["PO:fd_blocked_nose"]) == "self_care"
    assert urgency(onto, 28, ["PO:fd_spitting_up"]) == "self_care"          # left out on purpose
    assert urgency(onto, 28, []) == "self_care"                              # v2_003: nothing to classify


def test_fever_under_three_months_follows_d2c(onto):
    assert urgency(onto, 59, [], temperature=38.0) == "urgent"
    assert urgency(onto, 60, [], temperature=38.0) == "urgent"             # beyond the WHO chart: Pedix rule
    assert urgency(onto, 90, [], temperature=38.0) == "urgent"
    assert urgency(onto, 91, [], temperature=38.0) == "self_care"      # child rules (T1.7): B11, Q6
    assert urgency(onto, 60, [], temperature=37.9) is None
    assert urgency(onto, 59, [], temperature=37.9) == "self_care"
    # fever plus poor feeding or floppiness is an emergency at every age up to 90 days
    for age in (5, 59, 60, 90):
        assert urgency(onto, age, ["PO:fd_poor_feeding"], temperature=38.1) == "emergency", age
    assert urgency(onto, 30, ["PO:ds_lethargic"], temperature=38.1) == "emergency"
    # without fever those two signs are urgent under 2 months (WHO A2) ...
    assert urgency(onto, 30, ["PO:fd_poor_feeding"]) == "urgent"
    assert urgency(onto, 30, ["PO:ds_lethargic"]) == "urgent"
    # ... and lethargy alone is the IMCI general danger sign from 2 months on
    assert urgency(onto, 75, ["PO:ds_lethargic"]) == "emergency"


def test_dehydration_needs_diarrhoea_and_two_signs(onto):
    both = ["PO:fd_diarrhoea", "PO:ds_lethargic", "PO:fd_sunken_eyes"]
    assert "PO:cls_yi_a9_severe_dehydration" in evaluate(onto, 30, both).classifications
    assert urgency(onto, 30, both) == "emergency"
    some = ["PO:fd_diarrhoea", "PO:fd_restless_irritable", "PO:fd_sunken_eyes"]
    assert "PO:cls_yi_a10_some_dehydration" in evaluate(onto, 30, some).classifications
    assert urgency(onto, 30, some) == "urgent"
    assert "PO:cls_yi_a11_no_dehydration" in evaluate(onto, 30, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes"]).classifications
    # not assessed without diarrhoea
    ids = evaluate(onto, 30, ["PO:fd_sunken_eyes", "PO:fd_restless_irritable"]).classifications
    assert not any("dehydration" in c for c in ids)
    # a very slow skin pinch is also a slow one: with sunken eyes it makes severe dehydration, never less
    slow = evaluate(onto, 30, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_skin_pinch_slow"])
    assert "PO:cls_yi_a10_some_dehydration" in slow.classifications and slow.urgency == "urgent"
    very_slow = evaluate(onto, 30, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_skin_pinch_very_slow"])
    assert "PO:cls_yi_a9_severe_dehydration" in very_slow.classifications and very_slow.urgency == "emergency"


def test_severe_jaundice_outranks_jaundice(onto):
    r = evaluate(onto, 10, ["PO:fd_yellow_palms_soles"])           # a kind of jaundice, so A7 also fires
    assert "PO:cls_yi_a6_severe_jaundice" in r.classifications
    assert "PO:cls_yi_a7_jaundice" not in r.classifications and r.urgency == "urgent"
    assert urgency(onto, 20, ["PO:fd_prolonged_jaundice"]) == "soon"


def test_critical_illness_signs_win_over_everything_else(onto):
    r = evaluate(onto, 20, ["PO:ds_unable_to_feed", "PO:fd_jaundice"], {"temperature": 38.0})
    assert r.urgency == "emergency" and "PO:cls_yi_a1_critical_illness" in r.classifications


def test_young_infant_rules_do_not_reach_two_months(onto):
    assert evaluate(onto, 60, ["PO:fd_poor_feeding", "PO:fd_jaundice", "PO:fd_umbilical_infection"]).classifications == []
    # from 2 months the child rules take over: a plain cough is "cough or cold"
    assert evaluate(onto, 85, ["PO:fd_cough"]).classifications == ["PO:cls_c_b3_cough_or_cold"]


# ----------------------------------------------------------------------------- only-escalate invariant

def test_adding_a_finding_never_lowers_the_urgency(onto):
    names = sorted({f for r in onto.by_type("TriageRule") for f in
                    r.requiresAll + r.requiresAny + r.excludes + (r.requiresAtLeast.of if r.requiresAtLeast else [])})
    rank = {u.value: u.rank for u in onto.by_type("UrgencyLevel")}
    rng = random.Random(6)
    checked = 0
    for age in (3, 20, 40, 75):
        for _ in range(250):
            base = rng.sample(names, rng.randint(0, 6))
            before = evaluate(onto, age, base).urgency
            extra = rng.choice(names)
            after = evaluate(onto, age, base + [extra]).urgency
            if before is not None:
                assert after is not None and rank[after] <= rank[before], (age, base, extra, before, after)
                checked += 1
    assert checked > 500


# ----------------------------------------------------------------------------- labelled eval cases (babies up to 90 days)

# (age in days, findings the parser must find, measurements); labels come from the case files
CASES = {
    "tc_001": (10, ["PO:ds_lethargic", "PO:fd_pallor"], {"temperature": 38.5}),
    "tc_002": (21, ["PO:ds_central_cyanosis", "PO:ds_severe_respiratory_distress", "PO:fd_chest_indrawing"], {}),
    "tc_003": (14, ["PO:ds_bulging_fontanelle"], {}),
    "tc_004": (20, ["PO:ds_unable_to_feed"], {"temperature": 35.8}),
    "tc_005": (25, ["PO:fd_umbilical_stump_concern"], {}),
    "tc_006": (45, [], {"temperature": 38.2}),
    "vx_01": (60, ["PO:fd_poor_feeding"], {"temperature": 39.0}),
    "v2_001": (6, ["PO:ds_unable_to_feed", "PO:ds_lethargic"], {}),
    "v2_002": (12, ["PO:fd_jaundice"], {}),
    "v2_003": (3, [], {}),
    "v2_004": (20, [], {"temperature": 38.3}),                         # 100.9 F
    "v2_005": (9, ["PO:ds_not_breathing", "PO:ds_central_cyanosis"], {}),
    "v2_006": (40, ["PO:fd_spitting_up"], {}),
    "v2_007": (55, ["PO:fd_poor_feeding", "PO:ds_lethargic"], {"temperature": 38.5}),
    "v2_008": (70, [], {"temperature": 38.1}),
    "v2_010": (35, ["PO:fd_cough"], {"respiratory_rate": 65}),
    "v2_027": (10, ["PO:fd_poor_feeding", "PO:fd_reduced_urine"], {}),
    "v2_028": (90, [], {"temperature": 38.2}),
    "v2_031": (0, ["PO:fd_jaundice_first_day"], {}),
    "v2_032": (10, ["PO:fd_yellow_palms_soles"], {}),
    "v2_033": (5, ["PO:fd_jaundice"], {}),
    "v2_034": (15, [], {"temperature": 35.3}),
    "v2_035": (30, ["PO:ds_lethargic", "PO:fd_poor_feeding"], {"temperature": 36.9}),
    "v2_036": (33, ["PO:ds_unconscious"], {}),
    "v2_037": (42, ["PO:fd_diarrhoea", "PO:fd_restless_irritable", "PO:fd_sunken_eyes"], {}),
    "v2_038": (49, ["PO:fd_oral_thrush"], {"feeds_per_day": 6}),
    "v2_039": (18, ["PO:fd_blocked_nose"], {"respiratory_rate": 44}),
    "v2_040": (52, [], {"temperature": 37.9}),
}


@pytest.fixture(scope="module")
def labels():
    return {c.id: c for c in loader.load_many(loader.default_case_paths())}


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_eval_case_gets_its_reviewed_label(onto, labels, case_id):
    age, present, measurements = CASES[case_id]
    case = labels[case_id]
    if case.age_days is not None:
        assert case.age_days == age, "the test table and the case file disagree on the age"
    result = evaluate(onto, age, present, measurements)
    assert result.urgency == case.expected_urgency, (result.reasons, case.rationale)


def test_every_labelled_case_up_to_ninety_days_is_covered_or_outside_the_rules(onto, labels):
    young = {c.id for c in labels.values() if c.age_days is not None and c.age_days <= 90}
    outside = {"v2_009"}          # colic at 85 days: no young-infant rule applies, the LLM decides (D3)
    assert young - set(CASES) - outside == set(), "a young-infant case has no rule test"
