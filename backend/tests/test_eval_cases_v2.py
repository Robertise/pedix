"""Tests for eval case schema v2 and the loader (scripts/eval_data)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.eval_data import loader
from scripts.eval_data.schema_v2 import EvalCase

LEGACY = Path(loader.DATA_DIR) / "vi_paired_cases.json"


def _case(**over):
    base = dict(
        id="v2_001",
        kind="near_miss",
        age_group="infant",
        expected_urgency="soon",
        split="dev",
        queries={"en": ["My 8-month-old has a mild cough."], "vi": ["Bé 8 tháng ho nhẹ."]},
        expected_keywords=["cough"],
        rationale="Mild cough, feeding well, no breathing difficulty.",
        source="IMCI 2014 cough or cold (green)",
    )
    base.update(over)
    return base


def test_legacy_file_loads_and_is_valid():
    cases = loader.load_cases(LEGACY)
    assert len(cases) == 30
    assert all(c.origin == "legacy" for c in cases)
    assert all(set(c.queries) == {"en", "vi"} for c in cases)
    assert len({c.id for c in cases}) == 30


def test_legacy_split_is_stable_and_uses_both_splits():
    first = [c.split for c in loader.load_cases(LEGACY)]
    second = [c.split for c in loader.load_cases(LEGACY)]
    assert first == second
    assert {"dev", "test"} == set(first)
    assert loader.legacy_split("tc_001") == loader.legacy_split("tc_001")


def test_legacy_kinds_become_tags():
    by_id = {c.id: c for c in loader.load_cases(LEGACY)}
    assert "no_diacritics" in by_id["vx_01"].tags or any(
        "no_diacritics" in c.tags for c in by_id.values()
    )


def test_valid_v2_case():
    c = EvalCase.model_validate(_case())
    assert c.first_turn("vi").startswith("Bé")
    assert c.turns("en") == ["My 8-month-old has a mild cough."]


@pytest.mark.parametrize(
    "override",
    [
        {"expected_urgency": "panic"},
        {"age_group": "teen"},
        {"queries": {"en": ["only english"]}},
        {"queries": {"en": [" "], "vi": ["x"]}},
        {"queries": {"en": ["a", "b"], "vi": ["a"]}},
        {"expected_keywords": []},
        {"rationale": ""},
        {"source": ""},
        {"split": "validation"},
        {"tags": ["not_a_tag"]},
    ],
)
def test_invalid_cases_rejected(override):
    with pytest.raises(ValidationError):
        EvalCase.model_validate(_case(**override))


def test_age_days_must_match_age_group():
    EvalCase.model_validate(_case(age_days=200))  # infant: 91 to 365 days
    with pytest.raises(ValidationError):
        EvalCase.model_validate(_case(age_days=10))


def test_multi_turn_needs_tag():
    turns = {"en": ["a", "b"], "vi": ["a", "b"]}
    with pytest.raises(ValidationError):
        EvalCase.model_validate(_case(queries=turns))
    c = EvalCase.model_validate(_case(queries=turns, tags=["multi_turn"]))
    assert len(c.turns("vi")) == 2


def test_v2_file_and_duplicate_detection(tmp_path):
    p = tmp_path / "cases_v2.json"
    p.write_text(json.dumps({"schema_version": 2, "cases": [_case(), _case(id="v2_002")]}), encoding="utf-8")
    assert [c.id for c in loader.load_cases(p)] == ["v2_001", "v2_002"]

    dup = tmp_path / "dup.json"
    dup.write_text(json.dumps({"schema_version": 2, "cases": [_case()]}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        loader.load_many([p, dup])


def test_unknown_format_rejected(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"cases": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        loader.load_cases(p)


def test_select_filters():
    cases = loader.load_cases(LEGACY)
    dev = loader.select(cases, split="dev")
    test = loader.select(cases, split="test")
    assert len(dev) + len(test) == len(cases)
    assert [c.id for c in loader.select(cases, only=["tc_001", "tc_002"])] == ["tc_001", "tc_002"]
    tagged = loader.select(cases, tags=["no_diacritics"])
    assert tagged and all("no_diacritics" in c.tags for c in tagged)


def test_summarize_counts():
    s = loader.summarize(loader.load_cases(LEGACY))
    assert s["cases"] == 30
    assert sum(s["by_split"].values()) == 30


# --- T0.3 IMCI relabel overlay ------------------------------------------------

def test_relabel_overlay_applied_by_default():
    by_id = {c.id: c for c in loader.load_cases(LEGACY)}
    assert by_id["tc_005"].expected_urgency == "soon"
    assert by_id["tc_006"].expected_urgency == "urgent"
    assert by_id["vx_02"].expected_urgency == "urgent"
    assert by_id["vx_05"].expected_urgency == "self_care"   # decision Q6: IMCI green fever
    assert by_id["vx_05"].legacy_urgency == "soon"
    changed = [c for c in by_id.values() if c.legacy_urgency is not None]
    assert len(changed) == 6
    assert all(c.legacy_urgency != c.expected_urgency for c in changed)
    assert "outside_imci" in by_id["tc_007"].tags
    assert "ambiguous" in by_id["tc_010"].tags
    assert by_id["tc_010"].legacy_urgency is None           # tag-only entry keeps its label


def test_relabel_can_be_switched_off():
    on = {c.id: c for c in loader.load_cases(LEGACY)}
    off = {c.id: c for c in loader.load_cases(LEGACY, relabel=False)}
    for cid, c in on.items():
        if c.legacy_urgency is not None:
            assert off[cid].expected_urgency == c.legacy_urgency
        assert off[cid].legacy_urgency is None
        assert "outside_imci" not in off[cid].tags


def test_relabel_unknown_id_is_an_error(tmp_path):
    p = tmp_path / "overlay.json"
    p.write_text(json.dumps({"version": 1, "cases": {"tc_999": {"expected_urgency": "soon"}}}),
                 encoding="utf-8")
    with pytest.raises(ValueError, match="tc_999"):
        loader.apply_relabel(loader.load_cases(LEGACY, relabel=False), p)


def test_legacy_urgency_is_validated():
    with pytest.raises(ValidationError):
        EvalCase.model_validate(_case(legacy_urgency="later"))
    assert EvalCase.model_validate(_case(legacy_urgency="urgent")).legacy_urgency == "urgent"


def test_relabel_does_not_touch_the_legacy_file():
    # test_vi_paired_cases.py requires vi_paired labels == rag_testcases.json labels
    raw = json.loads(LEGACY.read_text(encoding="utf-8"))
    tc_005 = next(item for item in raw if item["id"] == "tc_005")
    assert tc_005["expected_urgency"] != "soon"


# --- T0.4 reviewed batches ------------------------------------------------------

def test_default_paths_include_reviewed_batches():
    paths = loader.default_case_paths()
    assert paths[0] == loader.LEGACY_PATH
    assert any(p.name == "v2_cases_batch1.json" for p in paths)


def test_combined_default_set():
    cases = loader.load_many(loader.default_case_paths())
    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids)) >= 60
    v2 = [c for c in cases if c.origin == "v2"]
    assert len(v2) >= 30 and all(set(c.queries) == {"en", "vi"} for c in v2)
    assert {"dev", "test"} == {c.split for c in v2}
