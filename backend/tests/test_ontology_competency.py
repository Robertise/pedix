"""Competency questions and consistency checks (T1.9)."""

import copy

import pytest

from ontology import checks, competency, load_ontology
from ontology.rdf import to_graph


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def results(onto):
    return {r.question.id: r for r in competency.run_all(to_graph(onto))}


QUESTIONS = competency.load_questions()


def test_there_are_about_thirty_questions_with_unique_ids():
    ids = [q.id for q in QUESTIONS]
    assert len(ids) == len(set(ids)) >= 30


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q.id)
def test_the_ontology_answers_the_question_as_expected(q, results):
    r = results[q.id]
    assert r.ok, f"{q.id} {q.question}: {r.detail}"


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q.id)
def test_each_question_is_well_formed(q):
    assert q.question.endswith("?")
    assert q.consumer in {"engine", "safety", "evidence", "meds", "explorer", "reviewer", "quality"}
    assert len(q.expect) == 1 and next(iter(q.expect)) in competency.EXPECT_KINDS
    assert "SELECT" in q.sparql


def test_quality_questions_expect_nothing_to_be_found():
    quality = [q for q in QUESTIONS if q.consumer == "quality"]
    assert len(quality) >= 6
    assert all(q.expect == {"empty": True} for q in quality)


def test_check_reports_a_wrong_expectation():
    q = competency.Question("X", "Is it?", "quality", "SELECT ?a WHERE { ?a a po:Finding }", {"empty": True})
    ok, detail = competency.check(q, [("PO:fd_fever",)])
    assert not ok and "expected no rows" in detail
    q.expect = {"rows": [["PO:a"], ["PO:b"]]}
    ok, detail = competency.check(q, [("PO:a",), ("PO:c",)])
    assert not ok and "PO:b" in detail and "PO:c" in detail
    q.expect = {"count": 1, "empty": True}
    assert not competency.check(q, [])[0]


def test_questions_notice_a_change_in_the_ontology(onto):
    """Flip one rule's conclusion and the question about that rule must fail."""
    changed = copy.deepcopy(onto)
    changed.records["PO:rule_c_b10_fever_with_stiff_neck"].concludes = "PO:cls_c_b1_severe_pneumonia"
    got = {r.question.id: r.ok for r in competency.run_all(to_graph(changed))}
    assert got["CQ05"] is False and got["CQ28"] is False


def test_report_lists_every_question(onto):
    text = competency.report_markdown(to_graph(onto), onto)
    for q in QUESTIONS:
        assert f"## {q.id}." in text
    assert f"{len(QUESTIONS)} of {len(QUESTIONS)} questions answered as expected" in text


# ---- checks.py -------------------------------------------------------------------------------------------

def test_no_two_rules_have_the_same_conditions_for_the_same_ages(onto):
    assert checks.rule_conflicts(onto) == []


def test_rules_with_the_same_conditions_in_different_age_bands_are_not_a_conflict(onto):
    # fast breathing means pneumonia (2 m to 5 y), possible SBI (first week) and pneumonia (7 to 59 days)
    a, b, c = ("PO:rule_c_b2_fast_breathing", "PO:rule_yi_a2_fast_breathing_first_week", "PO:rule_yi_a3_pneumonia")
    sigs = {checks._signature(onto.records[x]) for x in (a, b, c)}
    assert len(sigs) == 1


def test_a_duplicated_rule_is_found(onto):
    changed = copy.deepcopy(onto)
    other = copy.deepcopy(changed.records["PO:rule_c_b3_chronic_cough"])
    other.id = "PO:rule_c_b3_chronic_cough_copy"
    other.concludes = "PO:cls_c_b3_cough_or_cold"
    changed.records[other.id] = other
    assert ("PO:rule_c_b3_chronic_cough", "PO:rule_c_b3_chronic_cough_copy") in checks.rule_conflicts(changed)


def test_age_groups_cover_every_day_exactly_once(onto):
    assert checks.age_gaps(onto, "pedix") == []
    assert checks.age_gaps(onto, "imci") == []


def test_age_gaps_are_found(onto):
    changed = copy.deepcopy(onto)
    changed.records["PO:age_infant"].min_days = 100
    assert checks.age_gaps(changed, "pedix") == [(91, 100)]
