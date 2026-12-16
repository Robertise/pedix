"""The rule review sheet (T1.10) is current and complete."""

import pytest

from ontology import load_ontology, review


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def text(onto):
    return review.build(onto)


def test_sheet_is_up_to_date(text):
    assert review.REPORT.read_text(encoding="utf-8") == text, "run: python -m ontology.review --write"


def test_every_rule_and_classification_appears(onto, text):
    for r in onto.records.values():
        if r.type == "TriageRule":
            assert f"`{r.id[3:]}`" in text, r.id
        elif r.type == "Classification":
            assert r.label.en in text, r.id


def test_pedix_only_rules_are_marked(onto, text):
    only = [r for r in onto.records.values()
            if r.type == "TriageRule" and all(c.source == review.PEDIX for c in r.supportedBy)]
    assert len(only) == 7
    assert text.count("**[Pedix only]**") == len(only) + 1     # one more in the introduction


def test_check_mode_exit_codes(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "REPORT", tmp_path / "rule_review.md")
    assert review.main(["--check"]) == 1
    assert review.main(["--write"]) == 0
    assert review.main(["--check"]) == 0
