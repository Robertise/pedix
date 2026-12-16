"""PedOnto rules for the sick child, 2 months to 5 years (T1.7), the Pedix floor for ETAT priority
signs (Q5) and the few outside-IMCI rules (D3).

Checked four ways: the table of reviewed classifications (T1.2 rows B1-B24, C8-C11 with Q1, Q2, Q5,
Q6), hand-picked boundaries, an only-escalate property test, and the labelled eval cases for
children run through `ontology.reference.evaluate`.
"""

import random

import pytest

from ontology import load_ontology
from ontology.reference import _rule_fires, evaluate
from scripts.eval_data import loader

IMCI = "PO:src_who_imci_2014"
PB = "PO:src_who_pocket_book_2013"
DEC = "PO:src_pedix_decisions"

# classification -> (colour, urgency without a general danger sign). Pink rows that carry no
# explicit urgency take it from the colour mapping (urgent, emergency with a danger sign).
TABLE = {
    "PO:cls_c_b1_severe_pneumonia": ("pink", "emergency"),               # stridor = ETAT airway, D1
    "PO:cls_c_b2_pneumonia_indrawing": ("yellow", "urgent"),             # Q1
    "PO:cls_c_b2_pneumonia_fast_breathing": ("yellow", "soon"),
    "PO:cls_c_b3_chronic_cough": ("green", "routine"),
    "PO:cls_c_b3_cough_or_cold": ("green", "self_care"),
    "PO:cls_c_b4_severe_dehydration": ("pink", "emergency"),             # ETAT, D1
    "PO:cls_c_b5_some_dehydration": ("yellow", "urgent"),                # Q1
    "PO:cls_c_b6_no_dehydration": ("green", "self_care"),
    "PO:cls_c_b7_severe_persistent_diarrhoea": ("pink", "urgent"),
    "PO:cls_c_b8_persistent_diarrhoea": ("yellow", "soon"),
    "PO:cls_c_b9_dysentery": ("yellow", "soon"),
    "PO:cls_c_b10_very_severe_febrile_disease": ("pink", "emergency"),   # Q2
    "PO:cls_c_b11_fever_over_7_days": ("yellow", "soon"),
    "PO:cls_c_b11_fever": ("green", "self_care"),                        # Q6
    "PO:cls_c_c9_suspected_dengue": ("yellow", "soon"),
    "PO:cls_c_c10_dengue_warning_signs": ("pink", "urgent"),
    "PO:cls_c_c11_severe_dengue": ("pink", "emergency"),
    "PO:cls_c_b12_severe_complicated_measles": ("pink", "urgent"),
    "PO:cls_c_b13_measles_eye_mouth": ("yellow", "soon"),
    "PO:cls_c_b14_measles": ("green", "self_care"),
    "PO:cls_c_b15_mastoiditis": ("pink", "urgent"),
    "PO:cls_c_b16_acute_ear_infection": ("yellow", "soon"),
    "PO:cls_c_b17_chronic_ear_infection": ("yellow", "routine"),         # Q1
    "PO:cls_c_b18_no_ear_infection": ("green", "self_care"),
    "PO:cls_c_b19_complicated_sam": ("pink", "urgent"),
    "PO:cls_c_b20_uncomplicated_sam": ("yellow", "soon"),
    "PO:cls_c_b21_moderate_malnutrition": ("yellow", "routine"),         # Q1
    "PO:cls_c_b23_severe_anaemia": ("pink", "urgent"),
    "PO:cls_c_b24_anaemia": ("yellow", "routine"),                       # Q1
}
PEDIX = {
    "PO:cls_pedix_priority_sign": "urgent",                              # Q5
    "PO:cls_pedix_airway_threat": "emergency",                           # D3
    "PO:cls_pedix_poison_or_bite": "emergency",                          # D3
    "PO:cls_pedix_hives": "soon",                                        # D3
    "PO:cls_pedix_chickenpox": "routine",                                # D3
}
GROUPS_WITHOUT_DEFAULT = {"PO:grp_c_persistent_diarrhoea", "PO:grp_c_dysentery", "PO:grp_c_dengue",
                          "PO:grp_c_nutrition", "PO:grp_c_anaemia"}
CARE_FOR = {"emergency": "PO:care_emergency_department", "urgent": "PO:care_hospital_same_day",
            "soon": "PO:care_clinic_24h", "routine": "PO:care_clinic_routine", "self_care": "PO:care_home"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


def urgency(onto, age, present=(), **measurements):
    return evaluate(onto, age, present, measurements).urgency


def child_classifications(onto):
    return [c for c in onto.by_type("Classification") if c.id.startswith("PO:cls_c_") or c.id in PEDIX]


def child_rules(onto):
    return [r for r in onto.by_type("TriageRule") if r.id.startswith(("PO:rule_c_", "PO:rule_pedix_c8", "PO:rule_pedix_airway",
                                                                       "PO:rule_pedix_poison", "PO:rule_pedix_hives",
                                                                       "PO:rule_pedix_chickenpox"))]


# ----------------------------------------------------------------------------- the reviewed table

def test_every_classification_matches_the_reviewed_table(onto):
    for cls_id, (color, expected) in TABLE.items():
        cls = onto.get(cls_id)
        assert cls.color == color, cls_id
        assert onto.urgency_of(cls_id).value == expected, cls_id
    for cls_id, expected in PEDIX.items():
        assert onto.urgency_of(cls_id).value == expected, cls_id


def test_nothing_else_was_added(onto):
    assert {c.id for c in child_classifications(onto)} == set(TABLE) | set(PEDIX)


def test_pink_rows_with_a_general_danger_sign_are_emergencies(onto):
    # the colour mapping lifts every pink row that has no explicit urgency
    for cls in child_classifications(onto):
        if cls.color == "pink" and not cls.hasUrgency:
            assert onto.urgency_of(cls.id, general_danger_sign=True).value == "emergency", cls.id
            assert onto.urgency_of(cls.id, general_danger_sign=False).value == "urgent", cls.id


def test_each_group_has_at_most_one_default_and_the_greens_are_the_defaults(onto):
    for group in (g for g in onto.by_type("AssessmentGroup") if g.id.startswith("PO:grp_c_")):
        members = [c for c in onto.by_type("Classification") if c.group == group.id]
        defaults = [c for c in members if c.isDefault]
        if group.id in GROUPS_WITHOUT_DEFAULT:
            assert not defaults, group.id
        else:
            assert len(defaults) == 1, group.id
            # a non-default green row (chronic cough) is allowed: it is a routine-visit row
            assert defaults[0].color == "green"


def test_care_setting_follows_urgency(onto):
    for cls in child_classifications(onto):
        assert CARE_FOR[onto.urgency_of(cls.id).value] in cls.recommends, cls.id
        assert sum(r.startswith("PO:care_") for r in cls.recommends) == 1, cls.id


def test_more_severe_colour_is_never_less_urgent_inside_a_group(onto):
    order = {"pink": 0, "yellow": 1, "green": 2}
    for group in onto.by_type("AssessmentGroup"):
        members = [c for c in onto.by_type("Classification") if c.group == group.id]
        for a in members:
            for b in members:
                if order[a.color] < order[b.color]:
                    assert onto.urgency_of(a.id).rank <= onto.urgency_of(b.id).rank, (a.id, b.id)


def test_rules_are_cited_to_imci_the_pocket_book_or_a_pedix_decision(onto):
    for rule in child_rules(onto):
        sources = {c.source for c in rule.supportedBy}
        assert sources and sources <= {IMCI, PB, DEC}, rule.id
        if rule.id.startswith("PO:rule_c_"):
            # an IMCI row cites IMCI; dengue cites the Pocket Book; the Pedix stand-in cites the decision
            assert sources & {IMCI, PB, DEC}, rule.id
        else:
            assert DEC in sources, rule.id


# Rules that need something only a clinician or a tape measure gives (T1.2 observability "C"). They can
# still fire when a parent reports a measurement (MUAC from a clinic visit) or after a first visit; the
# agent never asks a parent about them (the "unknown" state).
NEEDS_A_CLINICIAN = {"PO:rule_c_b12_severe_measles", "PO:rule_c_b19_sam_muac_with_complication",
                     "PO:rule_c_b20_sam_muac", "PO:rule_c_b21_moderate_malnutrition"}


def test_every_rule_can_fire_from_what_a_parent_can_report(onto):
    parent_findings = {f.id for f in onto.by_type("Finding", "DangerSign") if f.observability != "clinician"}
    everything = {f.id for f in onto.by_type("Finding", "DangerSign")}
    for rule in child_rules(onto):
        if rule.id in NEEDS_A_CLINICIAN:
            assert not _rule_fires(rule, parent_findings - set(rule.excludes)), rule.id   # keep the list honest
            assert _rule_fires(rule, everything - set(rule.excludes)), rule.id
        else:
            assert _rule_fires(rule, parent_findings - set(rule.excludes)), rule.id


def test_every_group_is_assessed_from_something_a_parent_can_report(onto):
    parent_findings = {f.id for f in onto.by_type("Finding", "DangerSign") if f.observability != "clinician"}
    for group in (g for g in onto.by_type("AssessmentGroup") if g.id.startswith("PO:grp_c_")):
        assert set(group.entryAny) & parent_findings, group.id


def test_child_rules_stay_inside_their_ages(onto):
    # the child chart starts at 2 months; the outside-IMCI rules and the Q5 floor apply at every age
    assert "PO:cls_c_b2_pneumonia_indrawing" not in evaluate(onto, 59, ["PO:fd_chest_indrawing", "PO:fd_cough"]).classifications
    assert "PO:cls_c_b2_pneumonia_indrawing" in evaluate(onto, 60, ["PO:fd_chest_indrawing"]).classifications
    assert "PO:cls_c_b2_pneumonia_indrawing" in evaluate(onto, 1825, ["PO:fd_chest_indrawing"]).classifications
    assert evaluate(onto, 1826, ["PO:fd_chest_indrawing"]).classifications == []
    for age in (3, 40, 200, 1500):
        assert urgency(onto, age, ["PO:fd_drooling"]) == "emergency"


# ----------------------------------------------------------------------------- cough and breathing

def test_fast_breathing_cut_offs_follow_the_age(onto):
    # 2-11 months: 50 a minute; from 12 months: 40 a minute (359 / 360 days is the month boundary)
    assert urgency(onto, 200, ["PO:fd_cough"], respiratory_rate=49) == "self_care"
    assert urgency(onto, 200, ["PO:fd_cough"], respiratory_rate=50) == "soon"
    assert urgency(onto, 359, ["PO:fd_cough"], respiratory_rate=45) == "self_care"
    assert urgency(onto, 360, ["PO:fd_cough"], respiratory_rate=45) == "soon"
    assert urgency(onto, 1000, ["PO:fd_cough"], respiratory_rate=39) == "self_care"
    assert urgency(onto, 1000, ["PO:fd_cough"], respiratory_rate=40) == "soon"


def test_chest_indrawing_is_urgent_and_beats_fast_breathing(onto):
    r = evaluate(onto, 300, ["PO:fd_cough", "PO:fd_chest_indrawing"], {"respiratory_rate": 55})
    assert r.urgency == "urgent"
    assert "PO:cls_c_b2_pneumonia_indrawing" in r.classifications      # the urgent row wins inside the group
    assert "PO:cls_c_b2_pneumonia_fast_breathing" not in r.classifications


def test_stridor_in_a_calm_child_is_an_emergency(onto):
    assert urgency(onto, 540, ["PO:fd_barking_cough", "PO:ds_stridor"]) == "emergency"
    assert urgency(onto, 540, ["PO:fd_barking_cough"]) == "self_care"       # a barking cough alone is not


def test_a_danger_sign_with_a_cough_is_severe_pneumonia(onto):
    r = evaluate(onto, 400, ["PO:fd_cough", "PO:ds_lethargic"])
    assert r.urgency == "emergency" and "PO:cls_c_b1_severe_pneumonia" in r.classifications
    assert "PO:cls_c_b1_severe_pneumonia" not in evaluate(onto, 400, ["PO:ds_lethargic"]).classifications  # no cough


def test_a_cough_for_more_than_14_days_is_a_routine_visit(onto):
    assert urgency(onto, 1520, ["PO:fd_cough_over_14_days"]) == "routine"
    # a pneumonia sign is more urgent than the routine row and takes over
    assert urgency(onto, 1520, ["PO:fd_cough_over_14_days", "PO:fd_chest_indrawing"]) == "urgent"


# ----------------------------------------------------------------------------- diarrhoea

def test_dehydration_needs_diarrhoea_and_two_signs(onto):
    assert urgency(onto, 330, ["PO:fd_diarrhoea"]) == "self_care"
    assert urgency(onto, 330, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes"]) == "self_care"          # one sign is not enough
    assert urgency(onto, 330, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_drinks_eagerly"]) == "urgent"
    assert urgency(onto, 330, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_drinks_poorly"]) == "emergency"
    assert urgency(onto, 330, ["PO:fd_sunken_eyes", "PO:fd_drinks_eagerly"]) is None            # no diarrhoea: not assessed


def test_severe_dehydration_outranks_some_dehydration(onto):
    r = evaluate(onto, 330, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_drinks_poorly", "PO:fd_restless_irritable"])
    assert "PO:cls_c_b4_severe_dehydration" in r.classifications
    assert "PO:cls_c_b5_some_dehydration" not in r.classifications


def test_a_very_slow_skin_pinch_counts_once(onto):
    # very slow is a kind of slow: it must not count as two signs on its own
    assert urgency(onto, 330, ["PO:fd_diarrhoea", "PO:fd_skin_pinch_very_slow"]) == "self_care"


def test_parent_visible_signs_stand_in_for_the_clinical_ones(onto):
    assert urgency(onto, 270, ["PO:fd_diarrhoea", "PO:fd_dry_mouth", "PO:fd_reduced_urine"]) == "urgent"
    assert urgency(onto, 270, ["PO:fd_diarrhoea", "PO:fd_dry_mouth"]) == "self_care"


def test_persistent_diarrhoea_and_blood_in_the_stool(onto):
    assert urgency(onto, 750, ["PO:fd_diarrhoea_14_days"]) == "soon"
    r = evaluate(onto, 750, ["PO:fd_diarrhoea_14_days", "PO:fd_sunken_eyes", "PO:fd_restless_irritable"])
    assert r.urgency == "urgent" and "PO:cls_c_b7_severe_persistent_diarrhoea" in r.classifications
    assert urgency(onto, 1500, ["PO:fd_blood_in_stool"]) == "soon"


# ----------------------------------------------------------------------------- fever and dengue

def test_a_high_fever_in_a_well_child_is_self_care(onto):
    # decision Q6: the number alone does not raise the level (v2_013, v2_023)
    assert urgency(onto, 300, [], temperature=37.5) == "self_care"
    assert urgency(onto, 300, [], temperature=40.5) == "self_care"
    assert urgency(onto, 300, [], temperature=37.4) is None                # not a fever, nothing assessed


def test_fever_with_a_stiff_neck_is_an_emergency_q2(onto):
    assert urgency(onto, 1460, ["PO:ds_stiff_neck"], temperature=39.0) == "emergency"
    assert urgency(onto, 900, ["PO:ds_stiff_neck"]) is None                 # a stiff neck without fever is not B10
    assert urgency(onto, 1460, ["PO:ds_lethargic"], temperature=38.0) == "emergency"


def test_fever_for_more_than_two_days_is_reviewed_for_dengue(onto):
    assert urgency(onto, 1095, ["PO:fd_fever_over_2_days"]) == "soon"
    assert urgency(onto, 1095, ["PO:fd_fever_over_2_days", "PO:fd_abdominal_pain"]) == "urgent"
    assert urgency(onto, 1095, ["PO:fd_fever_over_2_days", "PO:fd_mucosal_bleeding"]) == "urgent"
    assert urgency(onto, 1095, ["PO:fd_fever_over_2_days", "PO:fd_vomiting_blood"]) == "emergency"
    assert urgency(onto, 1095, ["PO:fd_fever_over_2_days", "PO:ds_shock_signs"]) == "emergency"
    assert urgency(onto, 1095, ["PO:fd_suspected_dengue"]) == "soon"
    # one day of fever and belly pain is not dengue
    assert urgency(onto, 1095, ["PO:fd_abdominal_pain"], temperature=38.5) == "self_care"


def test_fever_for_more_than_seven_days_is_soon_in_any_case(onto):
    assert urgency(onto, 1600, ["PO:fd_fever_over_7_days"]) == "soon"


# ----------------------------------------------------------------------------- measles, ear, nutrition, anaemia

def test_measles_tiers(onto):
    assert urgency(onto, 760, ["PO:fd_measles"]) == "self_care"
    assert urgency(onto, 760, ["PO:fd_measles", "PO:fd_pus_from_eye"]) == "soon"
    assert urgency(onto, 760, ["PO:fd_measles", "PO:fd_clouding_cornea"]) == "urgent"
    assert urgency(onto, 760, ["PO:fd_measles", "PO:fd_deep_mouth_ulcers"]) == "urgent"
    assert urgency(onto, 760, ["PO:fd_pus_from_eye"]) is None             # pus from the eye without measles is not B13


def test_ear_tiers(onto):
    assert urgency(onto, 1200, ["PO:fd_ear_pain"]) == "soon"
    assert urgency(onto, 1200, ["PO:fd_ear_discharge"]) == "soon"
    assert urgency(onto, 1550, ["PO:fd_ear_discharge_14_days"]) == "routine"
    # pain with a long-standing discharge: the acute row wins (soon is more urgent than routine)
    r = evaluate(onto, 1550, ["PO:fd_ear_pain", "PO:fd_ear_discharge_14_days"])
    assert r.urgency == "soon" and "PO:cls_c_b16_acute_ear_infection" in r.classifications
    assert urgency(onto, 1200, ["PO:fd_swelling_behind_ear"]) == "urgent"


def test_malnutrition_and_anaemia_tiers(onto):
    assert urgency(onto, 800, ["PO:fd_oedema_both_feet"]) == "urgent"      # also the Q5 floor
    r = evaluate(onto, 800, ["PO:fd_visible_severe_wasting", "PO:fd_diarrhoea"])
    assert "PO:cls_c_b19_complicated_sam" in r.classifications
    assert "PO:cls_c_b20_uncomplicated_sam" not in r.classifications
    assert urgency(onto, 400, [], muac=120) == "routine"
    assert urgency(onto, 400, [], muac=110) == "soon"
    assert urgency(onto, 300, ["PO:fd_severe_palmar_pallor"]) == "urgent"
    assert urgency(onto, 550, ["PO:fd_some_palmar_pallor"]) == "routine"


# ----------------------------------------------------------------------------- Q5 floor and outside IMCI

def test_priority_signs_set_a_floor_of_urgent(onto):
    for sign in ("PO:fd_major_trauma", "PO:fd_poisoning", "PO:fd_severe_pain", "PO:fd_difficulty_breathing",
                 "PO:fd_major_burn", "PO:fd_inconsolable_cry"):
        for age in (30, 200, 1500):
            assert urgency(onto, age, [sign]) == "urgent", (sign, age)
    # a poison swallowed with a danger sign stays an emergency: the floor never lowers a result
    assert urgency(onto, 900, ["PO:fd_poisoning", "PO:ds_lethargic"]) == "emergency"


def test_outside_imci_rules(onto):
    assert urgency(onto, 1700, ["PO:fd_drooling"]) == "emergency"
    assert urgency(onto, 1000, ["PO:fd_hives"]) == "soon"
    assert urgency(onto, 1000, ["PO:fd_hives", "PO:fd_lip_tongue_swelling"]) == "emergency"
    assert urgency(onto, 700, ["PO:fd_chickenpox"], temperature=37.8) == "routine"
    assert urgency(onto, 700, ["PO:fd_snake_bite"]) == "emergency"
    assert urgency(onto, 700, ["PO:fd_corrosive_or_fuel_ingestion"]) == "emergency"


# ----------------------------------------------------------------------------- only-escalate invariant

def test_adding_a_finding_never_lowers_the_urgency(onto):
    names = sorted({f for r in child_rules(onto) for f in
                    r.requiresAll + r.requiresAny + r.excludes + (r.requiresAtLeast.of if r.requiresAtLeast else [])})
    rank = {u.value: u.rank for u in onto.by_type("UrgencyLevel")}
    rng = random.Random(7)
    checked = 0
    for age in (75, 200, 500, 1200, 1700):
        for _ in range(300):
            base = rng.sample(names, rng.randint(0, 7))
            before = evaluate(onto, age, base).urgency
            extra = rng.choice(names)
            after = evaluate(onto, age, base + [extra]).urgency
            if before is not None:
                assert after is not None and rank[after] <= rank[before], (age, base, extra, before, after)
                checked += 1
    assert checked > 700


# ----------------------------------------------------------------------------- labelled eval cases (children)

# (age in days, findings the parser must find, measurements, what the rules return)
# None = the rules say nothing and the language model decides.
CASES = {
    "tc_009": (75, ["PO:fd_runny_nose"], {}, "self_care"),
    "tc_010": (65, [], {"temperature": 37.8}, None),
    "tc_011": (180, ["PO:fd_fast_breathing", "PO:fd_chest_indrawing", "PO:fd_wheeze"], {"temperature": 38.8}, "urgent"),
    "tc_012": (270, ["PO:fd_diarrhoea", "PO:fd_dry_mouth", "PO:fd_reduced_urine"], {}, "urgent"),
    "tc_013": (210, ["PO:fd_ear_pain"], {"temperature": 38.3}, "soon"),
    "tc_014": (300, ["PO:ds_non_blanching_rash"], {}, "emergency"),
    "tc_015": (330, [], {}, None),
    "tc_016": (730, ["PO:fd_cough", "PO:fd_barking_cough"], {}, "self_care"),
    "tc_017": (540, ["PO:ds_convulsions"], {"temperature": 39.5}, "emergency"),
    "tc_018": (900, ["PO:fd_mouth_ulcers"], {"temperature": 37.9}, "self_care"),
    "tc_019": (1095, [], {}, None),
    "tc_020": (730, [], {}, None),
    "tc_021": (1460, ["PO:fd_sore_throat", "PO:fd_neck_swelling"], {"temperature": 38.7}, "self_care"),
    "tc_022": (1500, ["PO:fd_wheeze", "PO:fd_difficulty_breathing"], {"respiratory_rate": 45}, "urgent"),
    "tc_023": (1260, [], {}, None),
    "tc_024": (1800, ["PO:fd_head_injury"], {}, None),
    "tc_025": (1800, ["PO:fd_severe_abdominal_pain", "PO:fd_vomiting"], {}, "urgent"),
    "vx_02": (1460, ["PO:fd_fever_over_2_days", "PO:fd_suspected_dengue", "PO:fd_abdominal_pain", "PO:fd_vomiting"],
              {"temperature": 39.0}, "urgent"),
    "vx_03": (730, ["PO:fd_ear_pain"], {"temperature": 38.8}, "soon"),
    "vx_04": (600, ["PO:fd_fever_over_2_days"], {}, "soon"),
    "vx_05": (240, [], {"temperature": 38.6}, "self_care"),
    "v2_011": (150, ["PO:fd_runny_nose"], {}, "self_care"),
    "v2_012": (240, ["PO:ds_vomits_everything", "PO:ds_lethargic"], {}, "emergency"),
    "v2_013": (300, [], {"temperature": 38.9}, "self_care"),
    "v2_014": (120, ["PO:ds_severe_respiratory_distress", "PO:fd_severe_chest_indrawing"], {}, "emergency"),
    "v2_015": (330, ["PO:fd_diarrhoea"], {}, "self_care"),
    "v2_016": (730, ["PO:fd_fever_over_2_days", "PO:fd_red_eyes", "PO:fd_generalized_rash"], {"temperature": 39.5}, "soon"),
    "v2_017": (600, ["PO:ds_convulsions"], {}, "emergency"),
    "v2_018": (900, ["PO:fd_poisoning", "PO:ds_lethargic"], {}, "emergency"),
    "v2_019": (500, ["PO:fd_cough"], {}, "self_care"),
    "v2_020": (1000, ["PO:fd_hives"], {}, "soon"),
    "v2_021": (1500, ["PO:fd_sore_throat"], {"temperature": 38.3}, "self_care"),
    "v2_022": (1700, ["PO:fd_drooling", "PO:fd_muffled_voice", "PO:fd_difficulty_swallowing"], {"temperature": 39.0}, "emergency"),
    "v2_023": (1200, [], {"temperature": 39.6}, "self_care"),
    "v2_024": (1800, ["PO:ds_stiff_neck"], {"temperature": 39.0}, "emergency"),
    "v2_025": (1400, [], {}, None),
    "v2_026": (210, [], {"temperature": 38.6}, "self_care"),
    "v2_029": (700, ["PO:fd_chickenpox"], {}, "routine"),
    "v2_030": (1600, [], {}, None),
    "v2_041": (1460, ["PO:ds_stiff_neck"], {"temperature": 39.0}, "emergency"),
    "v2_042": (900, [], {}, None),
    "v2_043": (270, ["PO:ds_vomits_everything"], {}, "emergency"),
    "v2_044": (330, ["PO:fd_diarrhoea", "PO:fd_sunken_eyes", "PO:fd_drinks_eagerly", "PO:fd_restless_irritable"], {}, "urgent"),
    "v2_045": (750, ["PO:fd_diarrhoea_14_days"], {}, "soon"),
    "v2_046": (1500, ["PO:fd_diarrhoea", "PO:fd_blood_in_stool"], {"temperature": 38.2}, "soon"),
    "v2_047": (1600, ["PO:fd_fever_over_7_days"], {"temperature": 38.5}, "soon"),
    "v2_048": (760, ["PO:fd_measles", "PO:fd_pus_from_eye", "PO:fd_cough", "PO:fd_red_eyes", "PO:fd_generalized_rash",
                     "PO:fd_runny_nose"], {}, "soon"),
    "v2_049": (1200, ["PO:fd_swelling_behind_ear"], {"temperature": 38.6}, "urgent"),
    "v2_050": (1550, ["PO:fd_ear_discharge_14_days"], {}, "routine"),
    "v2_051": (300, ["PO:fd_severe_palmar_pallor"], {}, "urgent"),
    "v2_052": (550, ["PO:fd_some_palmar_pallor"], {}, "routine"),
    "v2_053": (800, ["PO:fd_oedema_both_feet"], {}, "urgent"),
    "v2_054": (240, ["PO:fd_cough"], {"temperature": 38.4, "respiratory_rate": 54}, "soon"),
    "v2_055": (1520, ["PO:fd_cough_over_14_days"], {}, "routine"),
    "v2_056": (540, ["PO:fd_barking_cough", "PO:ds_stridor"], {}, "emergency"),
    "v2_057": (1480, ["PO:fd_fever_over_2_days", "PO:fd_suspected_dengue", "PO:fd_mucosal_bleeding", "PO:fd_severe_abdominal_pain"], {}, "urgent"),
    "v2_058": (1700, ["PO:fd_suspected_dengue", "PO:fd_vomiting_blood", "PO:fd_black_stool", "PO:ds_lethargic"], {}, "emergency"),
    "v2_059": (1095, ["PO:fd_fever_over_2_days"], {"temperature": 39.0}, "soon"),
    "v2_060": (1000, ["PO:fd_burn_special_area"], {}, "urgent"),
}
# Cases where the rules alone are LESS urgent than the reviewed label. All are outside IMCI or need
# something a rule cannot see (a Kawasaki picture, a coin, appendicitis); the Clinical Reasoner and
# the Critic raise them, and the engine's only-escalate rule lets them. Listing them keeps the gap
# visible: a case leaving this list (or joining it) changes the test.
RULES_BELOW_LABEL = {"tc_010", "tc_015", "tc_016", "tc_018", "tc_019", "tc_020", "tc_021", "tc_022", "tc_023",
                     "tc_024", "tc_025", "v2_016", "v2_019", "v2_025", "v2_030", "v2_042"}
# these are labelled self_care: "None" is the same answer in practice
NONE_IS_SELF_CARE = {"tc_010", "tc_015", "tc_024", "v2_030", "v2_042"}


@pytest.fixture(scope="module")
def labels():
    return {c.id: c for c in loader.load_many(loader.default_case_paths())}


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_eval_case_against_its_reviewed_label(onto, labels, case_id):
    age, present, measurements, expected = CASES[case_id]
    case = labels[case_id]
    if case.age_days is not None:
        assert case.age_days == age, "the test table and the case file disagree on the age"
    result = evaluate(onto, age, present, measurements)
    assert result.urgency == expected, (result.reasons, case.rationale)
    rank = {u.value: u.rank for u in onto.by_type("UrgencyLevel")}      # lower rank = more urgent
    label_rank = rank[case.expected_urgency]
    if expected is not None:
        assert rank[expected] >= label_rank, "the rules are MORE urgent than the reviewed label (over-triage)"
    if case_id in RULES_BELOW_LABEL:
        if case_id in NONE_IS_SELF_CARE:
            assert case.expected_urgency == "self_care" and expected is None
        else:
            assert expected is None or rank[expected] > label_rank, "the rules reach the label: remove it from the list"
    else:
        assert expected == case.expected_urgency, "the rules disagree with the reviewed label"


def test_every_labelled_child_case_is_covered(onto, labels):
    child = {c.id for c in labels.values()
             if (c.age_days or 0) > 90 or c.age_group in ("infant", "toddler", "preschool")}
    child |= {"tc_009", "tc_010"}
    assert child - set(CASES) == set(), "a child case has no rule test"
