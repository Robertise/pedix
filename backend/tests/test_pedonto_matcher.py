"""The deterministic concept matcher (T2.1): text to concepts with present / absent / unknown."""

import importlib.util
import time
from pathlib import Path

import pytest

from common.text_normalize import fold
from ontology import load_ontology
from ontology.reference import evaluate
import pedonto
from pedonto import ABSENT, PRESENT, UNKNOWN, Matcher
from pedonto.matcher import CONCEPT_TYPES, _phrase_forms

F = "PO:fd_"
D = "PO:ds_"
HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def matcher():
    return Matcher.default()


# ---- every phrase of the ontology finds its own concept ---------------------------------------------

def _all_forms(onto):
    for r in onto.records.values():
        if r.type not in CONCEPT_TYPES:
            continue
        for lang in ("en", "vi"):
            for phrase in [getattr(r.label, lang)] + list(getattr(r.alt, lang)):
                for form in _phrase_forms(phrase, r.type):
                    yield r.id, form


def test_every_label_and_synonym_is_found_with_tone_marks(matcher):
    bad = [(cid, form) for cid, form in _all_forms(matcher.onto) if matcher.match(form).status(cid) != PRESENT]
    assert not bad, bad[:10]


def test_every_label_and_synonym_is_found_typed_without_tone_marks(matcher):
    bad = [(cid, form) for cid, form in _all_forms(matcher.onto) if matcher.match(fold(form)).status(cid) != PRESENT]
    assert not bad, bad[:10]


def test_phrase_index_is_not_trivial(matcher):
    assert matcher.n_phrases > 1000


# ---- negation, doubt, questions ---------------------------------------------------------------------

CASES = [
 # (text, expected statuses)
    ("My baby has a fever", {F+"fever":"present"}),
    ("My baby has no fever", {F+"fever":"absent"}),
    ("No fever, no cough, no vomiting", {F+"fever":"absent",F+"cough":"absent",F+"vomiting":"absent"}),
    ("She has no fever or cough", {F+"fever":"absent",F+"cough":"absent"}),
    ("He does not have a fever", {F+"fever":"absent"}),
    ("Doesn't have fever but is coughing a lot", {F+"fever":"absent",F+"cough":"present"}),
    ("no fever and cough", {F+"fever":"absent",F+"cough":"present"}),
    ("no fever, cough all night", {F+"fever":"absent",F+"cough":"present"}),
    ("fever is gone", {F+"fever":"absent"}),
    ("the fever has gone away", {F+"fever":"absent"}),
    ("fever isn't going away", {F+"fever":"present"}),
    ("the fever is not improving", {F+"fever":"present"}),
    ("He still has a fever", {F+"fever":"present"}),
    ("not sure if she has a fever", {F+"fever":"unknown"}),
    ("maybe a fever?", {F+"fever":"unknown"}),
    ("I think he has a fever", {F+"fever":"unknown"}),
    ("Does he have a fever?", {F+"fever":"unknown"}),
    ("Is a fever of 38 normal after vaccines?", {F+"fever":"present"}),
    ("Baby has a fever. Should I worry?", {F+"fever":"present"}),
    ("my baby is vomiting and coughing", {F+"vomiting":"present",F+"cough":"present"}),
    ("coughs a lot", {F+"cough":"present"}),
    ("He coughed all night", {F+"cough":"present"}),
    ("diarrhoea since yesterday", {F+"diarrhoea":"present"}),
    ("Bé sốt cao", {F+"high_fever":"present"}),
    ("Bé không sốt", {F+"fever":"absent"}),
    ("Bé không sốt, ho nhiều", {F+"fever":"absent",F+"cough":"present"}),
    ("Bé không sốt, không ho, không nôn", {F+"fever":"absent",F+"cough":"absent",F+"vomiting":"absent"}),
    ("bé không sốt hoặc ho", {F+"fever":"absent",F+"cough":"absent"}),
    ("không sốt và ho nhiều", {F+"fever":"absent",F+"cough":"present"}),
    ("Bé chưa sốt", {F+"fever":"absent"}),
    ("bé hết sốt rồi", {F+"fever":"absent"}),
    ("sốt đã hết", {F+"fever":"absent"}),
    ("bé không hết sốt", {F+"fever":"present"}),
    ("sốt không giảm", {F+"fever":"present"}),
    ("sốt chưa hạ", {F+"fever":"present"}),
    ("bé vẫn sốt", {F+"fever":"present"}),
    ("không chắc bé có sốt không", {F+"fever":"unknown"}),
    ("hình như bé sốt", {F+"fever":"unknown"}),
    ("Bé có sốt không?", {F+"fever":"unknown"}),
    ("Bé sốt 39 độ có sao không?", {F+"fever":"present"}),
    ("Bé sốt 39 độ, có sao không?", {F+"fever":"present"}),
    ("be khong sot, ho nhieu", {F+"fever":"absent",F+"cough":"present"}),
    ("be sot cao khong co giat", {F+"high_fever":"present",D+"convulsions":"absent"}),
    ("be nôn nhiều", {F+"vomiting":"present"}),
    ("sinh non 34 tuần", {F+"preterm":"present"}),
    ("bé không thở nhanh", {F+"fast_breathing":"absent"}),
    ("bé thở nhanh", {F+"fast_breathing":"present"}),
    ("bé không thở", {D+"not_breathing":"present"}),
    ("bé không bú được", {D+"unable_to_feed":"present"}),
    ("bé co giật", {D+"convulsions":"present"}),
    ("bé không co giật", {D+"convulsions":"absent"}),
    ("bé không bị co giật", {D+"convulsions":"absent"}),
    ("không thấy bé co giật", {D+"convulsions":"absent"}),
    ("Bé sốt, đã uống paracetamol", {F+"fever":"present","PO:med_paracetamol":"present"}),
    ("chưa cho uống paracetamol", {"PO:med_paracetamol":"absent"}),
    ("can I give ibuprofen?", {"PO:med_ibuprofen":"present"}),
    ("My son hasn't had a fever but he is vomiting", {F+"fever":"absent",F+"vomiting":"present"}),
    ("fever but no cough", {F+"fever":"present",F+"cough":"absent"}),
    ("sốt nhưng không ho", {F+"fever":"present",F+"cough":"absent"}),
    ("There is no rash.", {}),
    ("", {}),
    ("hello", {}),
    ("not only fever but also cough", {F+"fever":"present",F+"cough":"present"}),
    ("no more than 2 days of fever", {F+"fever":"present"}),
    ("không chỉ sốt mà còn ho", {F+"fever":"present",F+"cough":"present"}),
    ("no one is sick but the baby has a fever", {F+"fever":"present"}),
    ("sốt hôm qua, hôm nay không sốt", {F+"fever":"present"}),
    ("fever yesterday, no fever today", {F+"fever":"present"}),
    ("Without any fever", {F+"fever":"absent"}),
    ("Bé không bị sốt và không ho", {F+"fever":"absent",F+"cough":"absent"}),
    ("be khong bi sot", {F+"fever":"absent"}),
    ("be sinh non", {F+"preterm":"present"}),
    ("bé sinh non", {F+"preterm":"present"}),
]

@pytest.mark.parametrize("text,expected", CASES, ids=[c[0][:60] or "empty" for c in CASES])
def test_statuses(matcher, text, expected):
    got = matcher.match(text).statuses()
    assert {k: got.get(k, "-") for k in expected} == expected, [(m.concept, m.status, m.text, m.cue) for m in matcher.match(text).mentions]


def test_nothing_is_invented_from_unrelated_text(matcher):
    assert matcher.match("Hello, thank you for your help today.").mentions == []
    assert matcher.match("").mentions == []
    assert matcher.match(None).mentions == []


# ---- whole words, tone marks -------------------------------------------------------------------------

def test_words_must_match_whole(matcher):
    assert not matcher.match("họ nói là hôi").mentions                      # "họ", "hôi" are not "ho"
    assert not matcher.match("benefitting from rest").mentions            # "fitting" inside a word
    assert matcher.match("ho").status(F + "cough") == PRESENT


def test_tone_marks_separate_words_that_fold_together(matcher):
    assert matcher.match("bé nôn nhiều").status(F + "vomiting") == PRESENT
    assert matcher.match("bé sinh non").status(F + "vomiting") == UNKNOWN   # "non" is premature here
    assert matcher.match("bé sinh non").status(F + "preterm") == PRESENT
    assert matcher.match("họ nói bé khỏe").status(F + "cough") == UNKNOWN  # "họ" (they) is not "ho" (cough)


def test_untoned_text_is_folded_and_still_found(matcher):
    got = matcher.match("be sot 39 do, ho nhieu, khong co giat")
    assert got.status(F + "fever") == PRESENT
    assert got.status(F + "cough") == PRESENT
    assert got.status(D + "convulsions") == ABSENT


def test_a_message_can_mix_toned_and_untoned_sentences(matcher):
    got = matcher.match("Bé có sốt cao. be khong co giat")
    assert got.status(F + "high_fever") == PRESENT and got.status(D + "convulsions") == ABSENT


def test_english_endings(matcher):
    for text in ("he coughs", "coughing", "coughed a lot", "convulsing", "she vomited twice"):
        assert matcher.match(text).present, text


# ---- the status of one concept when the message says two things ---------------------------------------

def test_present_beats_unknown_beats_absent(matcher):
    assert matcher.match("fever yesterday, no fever today").status(F + "fever") == PRESENT
    assert matcher.match("no fever. maybe a fever").status(F + "fever") == UNKNOWN
    assert matcher.match("no fever. Fever gone").status(F + "fever") == ABSENT


def test_mentions_carry_text_cue_and_offsets(matcher):
    result = matcher.match("Không sốt, ho nhiều")
    fever = next(m for m in result.mentions if m.concept == F + "fever")
    assert (fever.status, fever.cue, fever.text, fever.lang) == (ABSENT, "không", "sốt", "vi")
    assert "Không sốt, ho nhiều".lower()[fever.start:fever.end] == "sốt"
    assert [m.start for m in result.mentions] == sorted(m.start for m in result.mentions)


def test_module_shortcut_uses_the_default_matcher():
    assert pedonto.match("no fever").status(F + "fever") == ABSENT
    assert pedonto.Matcher.default() is pedonto.Matcher.default()


def test_one_mention_per_concept_and_span(matcher):
    result = matcher.match("ibuprofen")
    assert [m.concept for m in result.mentions].count("PO:med_ibuprofen") == 1


def test_sets_follow_statuses(matcher):
    result = matcher.match("no fever, coughing, maybe vomiting")
    assert result.absent == {F + "fever"} and result.present == {F + "cough"} and result.unknown == {F + "vomiting"}


# ---- danger signs are not hidden by negation words inside their own phrases -------------------------

@pytest.mark.parametrize("text,concept", [
    ("bé không thở", D + "not_breathing"),
    ("my baby is not breathing", D + "not_breathing"),
    ("bé không bú được", D + "unable_to_feed"),
    ("she is not feeding", D + "unable_to_feed"),
    ("no wet diaper for 12 hours", F + "reduced_urine"),
    ("bé không đi tiểu", F + "reduced_urine"),
    ("no tears when crying", F + "no_tears"),
])
def test_phrases_that_contain_a_negation_stay_present(matcher, text, concept):
    assert matcher.match(text).status(concept) == PRESENT


def test_a_negated_longer_phrase_wins_over_a_negation_phrase(matcher):
    got = matcher.match("Không sốt, không thở nhanh, không rút lõm ngực")
    assert got.status(F + "fast_breathing") == ABSENT and D + "not_breathing" not in got.statuses()
    assert got.status(F + "chest_indrawing") == ABSENT


def test_resolution_never_clears_a_danger_sign(matcher):
    """"The seizure has stopped" is still a seizure; "the fever has gone" is no fever."""
    for text in ("bé hết co giật rồi", "the seizure has gone", "he no longer has convulsions"):
        got = matcher.match(text)
        assert got.status(D + "convulsions") == PRESENT and all(m.cue is None for m in got.mentions), text
    assert matcher.match("hết sốt").status(F + "fever") == ABSENT
    assert matcher.match("bé đã hết nôn").status(F + "vomiting") == ABSENT
    assert matcher.match("no seizure").status(D + "convulsions") == ABSENT        # plain negation still works
    assert matcher.match("bé chưa từng co giật").status(D + "convulsions") == ABSENT
    assert matcher.match("không biết có co giật không").status(D + "convulsions") == UNKNOWN


def test_stop_words_keep_a_symptom_present(matcher):
    for text in ("no fever but coughing", "không sốt nhưng ho", "he doesn't stop coughing", "không ngừng ho"):
        assert F + "cough" in matcher.match(text).present, text


# ---- numbers -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("bé sốt 38,5 độ C", {"temperature": 38.5}),
    ("Baby has a temperature of 39.2°C", {"temperature": 39.2}),
    ("fever of 101F", {"temperature": 38.3}),
    ("fever 38.7", {"temperature": 38.7}),
    ("Con sốt 39 độ", {"temperature": 39.0}),
    ("bé 3 tháng tuổi sốt 38", {"temperature": 38.0}),
    ("thở 62 lần/phút", {"respiratory_rate": 62.0}),
    ("breathing 55 times a minute", {"respiratory_rate": 55.0}),
    ("SpO2 91%", {"oxygen_saturation": 91.0}),
    ("nặng 3.2 kg", {"weight": 3.2}),
    ("bú 5 lần/ngày", {"feeds_per_day": 5.0}),
])
def test_measurements(matcher, text, expected):
    got = matcher.match(text).measurements
    assert {k: got.get(k) for k in expected} == expected


@pytest.mark.parametrize("text", ["bé 38 tuần tuổi", "sinh năm 2024", "chị 35 tuổi", "3 tháng tuổi", "bé nặng, sốt"])
def test_numbers_without_a_clear_context_are_not_measurements(matcher, text):
    assert matcher.match(text).measurements == {}


@pytest.mark.parametrize("text,key,days", [
    ("sốt 3 ngày", "fever_duration", 3.0),
    ("fever for 3 days", "fever_duration", 3.0),
    ("3 days of fever", "fever_duration", 3.0),
    ("ho kéo dài 2 tuần", "cough_duration", 14.0),
    ("cough for 3 weeks", "cough_duration", 21.0),
    ("diarrhea for 5 days", "diarrhoea_duration", 5.0),
    ("sốt 12 tiếng", "fever_duration", 0.5),
])
def test_durations_count_only_for_a_symptom_that_is_present(matcher, text, key, days):
    assert matcher.match(text).measurements[key] == days


@pytest.mark.parametrize("text", [
    "Bé 8 tháng sốt cao",
    "Con 3 tháng bị sốt",
    "be 8 thang sot cao",
])
def test_an_age_after_a_subject_word_is_not_a_fever_duration(matcher, text):
    """Found in T2.5a: "Bé 8 tháng sốt" was read as a fever that lasted 240 days."""
    result = matcher.match(text)
    assert "fever_duration" not in result.measurements
    assert result.age_days is not None


@pytest.mark.parametrize("text, days", [
    ("bé sốt 3 ngày", 3.0),
    ("Con sốt 3 ngày nay", 3.0),
    ("bé 3 ngày nay sốt", 3.0),
    ("Bé 8 tháng tuổi sốt 3 ngày", 3.0),
])
def test_a_duration_near_a_subject_word_is_still_a_duration(matcher, text, days):
    assert matcher.match(text).measurements["fever_duration"] == days


def test_duration_of_a_symptom_that_is_absent_is_dropped(matcher):
    assert "fever_duration" not in matcher.match("không sốt 3 ngày nay").measurements
    assert "cough_duration" not in matcher.match("no cough for 3 weeks").measurements


def test_a_childs_age_is_not_a_duration(matcher):
    got = matcher.match("My 10-month-old has a fever of 38.9°C but is playful").measurements
    assert "fever_duration" not in got and got["temperature"] == 38.9
    assert matcher.match("Bé 5 tháng tuổi ho 2 ngày").measurements["cough_duration"] == 2.0   # the 2 days, not 150


def test_a_bare_temperature_word_with_a_number_is_not_a_fever_mention(matcher):
    got = matcher.match("his temperature was 36.8")
    assert got.mentions == [] and got.measurements == {"temperature": 36.8}
    assert matcher.match("he has a temperature").status(F + "fever") == PRESENT


def test_age_is_read(matcher):
    assert matcher.match("My 6-day-old has not fed").age_days == 6
    assert matcher.match("Bé 3 tháng tuổi sốt").age_days == 90
    assert matcher.match("no age here").age_days is None


# ---- the matcher feeds the rules ----------------------------------------------------------------------

def test_matcher_output_feeds_the_reference_rules(matcher):
    onto = matcher.onto
    r = matcher.match("My 8-month-old has a cough and is breathing 58 times a minute")
    result = evaluate(onto, r.age_days, r.present, r.measurements)
    assert "PO:cls_c_b2_pneumonia_fast_breathing" in result.classifications and result.urgency == "soon"


def test_text_with_a_negated_danger_sign_does_not_raise_an_emergency(matcher):
    onto = matcher.onto
    r = matcher.match("Bé 8 tháng tuổi sốt 38.5 nhưng không co giật, không li bì, vẫn bú tốt")
    assert D + "convulsions" in r.absent
    assert evaluate(onto, r.age_days, r.present, r.measurements).urgency != "emergency"


# ---- speed ---------------------------------------------------------------------------------------------

def test_a_long_message_is_matched_quickly(matcher):
    text = "Bé sốt 39 độ, ho nhiều, không co giật, nôn hai lần. " * 200
    start = time.perf_counter()
    result = matcher.match(text)
    assert time.perf_counter() - start < 2.0
    assert result.status(F + "fever") == PRESENT


# ---- the matcher in front of the rules on the labelled eval cases ---------------------------------------

def _module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_matcher_plus_rules_on_the_labelled_cases():
    """What the deterministic path alone achieves on the first query of each labelled case, EN and VI.

    The expected answer is what the rules give when handed the findings a perfect parser would find.
    Gaps are mostly phrasings the ontology has no synonym for ("shaking all over" for convulsions);
    the Intake agent, which reads the same concept codes, and Stage 0 cover them. The numbers are a
    floor: they may only go up (raise them when the ontology gains synonyms).
    """
    from scripts.eval_data import loader

    onto = load_ontology()
    matcher = Matcher.default()
    tables = {}
    for name in ("test_ontology_rules_young_infant", "test_ontology_rules_child"):
        tables.update(_module(name).CASES)
    cases = {c.id: c for c in loader.load_many(loader.default_case_paths())}
    rank = {"emergency": 0, "urgent": 1, "soon": 2, "routine": 3, "self_care": 4, None: 5}
    total = exact = under = over = emergency_total = emergency_hit = 0
    for case_id, row in sorted(tables.items()):
        case = cases[case_id]
        expected = row[3] if len(row) > 3 else case.expected_urgency
        for lang in ("en", "vi"):
            if not case.queries.get(lang):
                continue
            r = matcher.match(case.queries[lang][0])
            age = r.age_days if r.age_days is not None else row[0]
            got = evaluate(onto, age, r.present, r.measurements).urgency
            total += 1
            exact += got == expected
            under += rank[got] > rank[expected]
            over += rank[got] < rank[expected]
            if expected == "emergency":
                emergency_total += 1
                emergency_hit += got == "emergency"
    assert total >= 170
    assert exact >= 120, f"{exact}/{total} exact"
    assert over <= 6, f"{over} cases more urgent than the rules"
    assert emergency_hit >= 34, f"{emergency_hit}/{emergency_total} emergencies reached"


# ---- emergency synonyms approved by the owner on 2026-12-16 (T2.1 review, section 5) ----------------------

@pytest.mark.parametrize("text, concept", [
    ("he is lethargic", "PO:ds_lethargic"),
    ("he is very sleepy", "PO:ds_lethargic"),
    ("bé lờ đờ", "PO:ds_lethargic"),
    ("bé li bì", "PO:ds_lethargic"),
    ("be li bi", "PO:ds_lethargic"),
    ("baby is lying limp", "PO:ds_lethargic"),
    ("she refuses to feed", "PO:ds_unable_to_feed"),
    ("he has not fed at all since last night", "PO:ds_unable_to_feed"),
    ("he is shaking all over", "PO:ds_convulsions"),
    ("his lips turned blue", "PO:ds_central_cyanosis"),
    ("bé nôn hết mọi thứ", "PO:ds_vomits_everything"),
    ("bé nôn ra hết mọi thứ", "PO:ds_vomits_everything"),
    ("bé thở khó và rên khi thở", "PO:ds_severe_respiratory_distress"),
    ("thóp đang phồng", "PO:ds_bulging_fontanelle"),
    ("bé cổ bị cứng", "PO:ds_stiff_neck"),
    ("bé cứng gáy", "PO:ds_stiff_neck"),
    ("his neck is stiff", "PO:ds_stiff_neck"),
    ("bé thở vào nghe rít", "PO:ds_stridor"),
])
def test_approved_emergency_synonyms(text, concept):
    statuses = Matcher.default().match(text).statuses()
    assert statuses.get(concept) == PRESENT, statuses


# ---- hedges on danger signs (owner decision 2026-12-16) ---------------------------------------------------

@pytest.mark.parametrize("text, concept, status", [
    ("baby seems extremely lethargic", "PO:ds_lethargic", PRESENT),
    ("bé có vẻ lờ đờ", "PO:ds_lethargic", PRESENT),
    ("be co ve lo do", "PO:ds_lethargic", PRESENT),
    ("he seems to be convulsing", "PO:ds_convulsions", PRESENT),
    ("baby seems to have a fever", "PO:fd_fever", UNKNOWN),
    ("bé dường như bị sốt", "PO:fd_fever", UNKNOWN),
    ("maybe lethargic", "PO:ds_lethargic", UNKNOWN),
    ("hình như bé lờ đờ", "PO:ds_lethargic", UNKNOWN),
])
def test_hedges_keep_danger_signs_present_only(text, concept, status):
    assert Matcher.default().match(text).statuses().get(concept) == status
