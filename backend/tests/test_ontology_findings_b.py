"""PedOnto findings, part 2 (T1.5b): ear, throat, skin, feeding, newborn, injury and medicines.

Checks the new cut-offs against their sources, the subClassOf links a rule will rely on,
and that the medicine cautions say "not at home" for the cases the eval set and the WHO /
FDA sources describe. Pedix never computes a dose, so no test does either.
"""

import pytest

from common.age_utils import extract_age_days_from_text
from common.text_normalize import fold
from ontology import load_ontology
from ontology.loader import DEFAULT_SRC_DIR

T15B_FILES = {"findings_ent.yaml", "findings_skin.yaml", "findings_feeding.yaml",
              "findings_newborn.yaml", "findings_injury.yaml"}


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


def ids_in(files):
    import yaml
    return {r["id"] for f in files for r in yaml.safe_load((DEFAULT_SRC_DIR / f).read_text(encoding="utf-8"))}


def met(onto, finding, value, age_days=400):
    return onto.threshold_for(finding, age_days).met(value)


# ----------------------------------------------------------------------------- inventory

def test_t15b_adds_plain_findings_only(onto):
    new = [onto.get(i) for i in ids_in(T15B_FILES)]
    assert len(new) == 47
    # emergencies stay the reviewed D1 set; these never short-circuit on their own
    assert all(r.type == "Finding" and not r.legacyFlags for r in new)
    assert all(r.supportedBy for r in new)


def test_outside_imci_findings_say_so(onto):
    # Pedix scope notes (decision D3) are cited to the Pedix decisions source, never to WHO.
    d3 = {"PO:fd_sore_throat", "PO:fd_drooling", "PO:fd_muffled_voice", "PO:fd_hives",
          "PO:fd_lip_tongue_swelling", "PO:fd_chickenpox", "PO:fd_spitting_up",
          "PO:fd_umbilical_stump_concern"}
    for i in d3:
        assert [c.source for c in onto.get(i).supportedBy] == ["PO:src_pedix_decisions"], i


# ----------------------------------------------------------------------------- cut-offs

@pytest.mark.parametrize("finding, value, present", [
    ("PO:fd_ear_discharge_14_days", 13, False), ("PO:fd_ear_discharge_14_days", 14, True),   # "2 weeks or longer"
    ("PO:fd_prolonged_jaundice", 14, False), ("PO:fd_prolonged_jaundice", 15, True),         # "longer than 14 days"
    ("PO:fd_low_birth_weight", 2.0, False), ("PO:fd_low_birth_weight", 1.9, True),          # "less than 2 kg"
    ("PO:fd_few_breastfeeds", 8, False), ("PO:fd_few_breastfeeds", 7, True),                # "less than 8"
    ("PO:fd_major_burn", 10, False), ("PO:fd_major_burn", 11, True),                        # "> 10%"
    ("PO:fd_high_fever", 38.9, False), ("PO:fd_high_fever", 39.0, True),                    # "39 C or more"
])
def test_cutoffs_match_the_source_wording(onto, finding, value, present):
    assert met(onto, finding, value) is present


@pytest.mark.parametrize("muac, severe, moderate", [
    (114, True, False), (115, False, True), (124, False, True), (125, False, False),
])
def test_muac_bands_do_not_overlap(onto, muac, severe, moderate):
    assert met(onto, "PO:fd_low_muac", muac) is severe
    assert met(onto, "PO:fd_moderately_low_muac", muac) is moderate


def test_high_fever_is_a_fever_at_every_age(onto):
    assert "PO:fd_fever" in onto.ancestors("PO:fd_high_fever")
    for age in (10, 400):          # 39 C is above both Q4 fever cut-offs
        assert onto.threshold_for("PO:fd_fever", age).met(39.0)


# ----------------------------------------------------------------------------- structure

def test_subclass_links_rules_will_use(onto):
    assert {"PO:fd_jaundice"} <= onto.ancestors("PO:fd_yellow_palms_soles")
    assert {"PO:fd_jaundice"} <= onto.ancestors("PO:fd_jaundice_first_day")
    assert {"PO:fd_burn", "PO:fd_major_burn"} <= onto.ancestors("PO:fd_burn_special_area")
    assert "PO:fd_injury" in onto.ancestors("PO:fd_head_injury")
    assert "PO:fd_poisoning" in onto.ancestors("PO:fd_corrosive_or_fuel_ingestion")
    assert "PO:fd_pallor" in onto.ancestors("PO:fd_severe_palmar_pallor")
    # two parents: a dengue warning sign and an ETAT priority sign
    assert {"PO:fd_abdominal_pain", "PO:fd_severe_pain"} <= onto.ancestors("PO:fd_severe_abdominal_pain")


def test_synonyms_unique_across_findings_and_medicines(onto):
    owners = {}
    for r in onto.by_type("Finding", "DangerSign", "Medication"):
        for word in {fold(w) for w in (r.label.en, r.label.vi, *r.alt.en, *r.alt.vi)}:
            assert owners.setdefault(word, r.id) == r.id, f"{word!r}: {owners[word]} and {r.id}"


def test_short_words_that_collide_when_folded_are_not_listed_alone(onto):
    # folded, "hóc" = "học" (study), "đẹn" = "đen" (black), "kẽm" = "kem" (cream)
    words = {fold(w) for r in onto.by_type("Finding", "DangerSign", "Medication") for w in (*r.alt.vi, r.label.vi)}
    assert not {"hoc", "den", "kem", "sac"} & words


# ----------------------------------------------------------------------------- medicines

def age(text):
    return extract_age_days_from_text(text)


def test_eval_case_v2_008_no_home_antipyretic_at_ten_weeks(onto):
    # 70 days, fever, "can I give paracetamol?" -> seek care (D2c), not a dose
    assert onto.medication_cautions("PO:med_paracetamol", 70)
    assert onto.medication_cautions("PO:med_paracetamol", 91) == []


def test_eval_case_v2_059_no_ibuprofen_in_suspected_dengue(onto):
    # fever for more than 2 days in Vietnam = suspected dengue (T1.2 C9)
    assert onto.medication_cautions("PO:med_ibuprofen", 1200, ["PO:fd_fever_over_7_days"]) == [
        "avoid with: PO:fd_fever_over_2_days"]
    assert onto.medication_cautions("PO:med_ibuprofen", 1200, ["PO:fd_black_stool"]) == [
        "avoid with: PO:fd_bleeding"]
    assert onto.medication_cautions("PO:med_ibuprofen", 1200, ["PO:fd_fever"]) == []
    assert onto.medication_cautions("PO:med_paracetamol", 1200, ["PO:fd_suspected_dengue"]) == []


@pytest.mark.parametrize("text, allowed", [
    ("My 23-month-old has a cold", False),
    ("Bé 24 tháng tuổi bị ho", True),
    ("My 2 year old has a cough", True),
])
def test_cough_cold_medicine_under_two_years(onto, text, allowed):
    assert (onto.medication_cautions("PO:med_cough_cold_combination", age(text)) == []) is allowed


def test_codeine_never_under_five(onto):
    for days in (10, 400, 1825):
        assert onto.medication_cautions("PO:med_codeine", days) == ["age: under 4380 days"]


def test_no_antidiarrhoeal_or_antiemetic_with_diarrhoea(onto):
    for med in ("PO:med_antidiarrhoeal", "PO:med_antiemetic"):
        assert onto.medication_cautions(med, 300, ["PO:fd_diarrhoea_14_days"])
        assert onto.medication_cautions(med, 300, ["PO:fd_blood_in_stool"])
    assert onto.medication_cautions("PO:med_ors", 300, ["PO:fd_diarrhoea"]) == []
    assert onto.medication_cautions("PO:med_zinc", 300, ["PO:fd_diarrhoea"]) == []


def test_every_medicine_cites_who_or_fda(onto):
    allowed = {"PO:src_who_pocket_book_2013", "PO:src_who_imci_2014", "PO:src_fda_codeine_2017",
               "PO:src_fda_cough_cold_children", "PO:src_fda_benzocaine_2018"}
    for m in onto.by_type("Medication"):
        assert {c.source for c in m.supportedBy} & allowed, m.id
