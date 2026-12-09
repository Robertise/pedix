"""
Offline checks for the EN/VI paired evaluation data (scripts/eval_data/vi_paired_cases.json).
No network or Bedrock: this guards the dataset itself and the deterministic part of Stage 0.
"""
import asyncio
import json
import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.stage0_safety import PediatricEmergencyScreen
from common.age_utils import AgeGroup, extract_age_days_from_text
from common.text_normalize import has_vietnamese_diacritics
from localization import detect_language, get_locale

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CASES = json.load(open(os.path.join(ROOT, "scripts", "eval_data", "vi_paired_cases.json"), encoding="utf-8"))
EN_CASES = {c["id"]: c for c in json.load(open(os.path.join(ROOT, "scripts", "eval_data", "rag_testcases.json"), encoding="utf-8"))}
URGENCY = {"emergency", "urgent", "soon", "routine", "self_care"}


def test_dataset_shape():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) >= 25
    for c in CASES:
        assert c["expected_urgency"] in URGENCY
        AgeGroup(c["age_group"])
        assert c["en_query"].strip() and c["vi_query"].strip() and c["expected_keywords"]


def test_translation_cases_match_the_english_benchmark():
    for c in CASES:
        if c["kind"] != "translation":
            continue
        en = EN_CASES[c["id"]]
        assert c["en_query"] == en["query"]
        assert (c["age_group"], c["expected_urgency"]) == (en["age_group"], en["expected_urgency"])


def test_vietnamese_queries_are_detected_as_vietnamese():
    for c in CASES:
        assert detect_language(c["vi_query"]) == "vi", c["id"]
        assert detect_language(c["en_query"]) == "en", c["id"]
        if c["kind"] != "accent_free":
            assert has_vietnamese_diacritics(c["vi_query"]), c["id"]


def test_age_parsing_agrees_between_languages():
    """Where the sentence states an age, EN and VI must resolve to the same age group."""
    ambiguous = {"tc_010"}  # EN "2-month vaccines" names a schedule, VI "lúc 2 tháng tuổi" names an age
    checked = 0
    for c in CASES:
        if c["id"] in ambiguous:
            continue
        en_days = extract_age_days_from_text(c["en_query"])
        vi_days = extract_age_days_from_text(c["vi_query"])
        if en_days is None and vi_days is None:
            continue
        assert en_days == vi_days, (c["id"], en_days, vi_days)
        checked += 1
    assert checked >= 15


def _screen(query, lang):
    llm = MagicMock()
    llm.ainvoke_text = AsyncMock(return_value="emergency")  # context checks default to "yes"
    screen = PediatricEmergencyScreen(llm)
    flag, _ = asyncio.run(screen.screen(query, None, get_locale(lang)))
    return flag.triggered_pattern if flag and flag.detected else None


@pytest.mark.parametrize("case_id", ["tc_002", "vx_01"])
def test_unambiguous_red_flags_fire_in_both_languages(case_id):
    c = next(x for x in CASES if x["id"] == case_id)
    assert _screen(c["en_query"], "en") is not None
    assert _screen(c["vi_query"], "vi") is not None


# Recall gaps found by the paired cases. The keyword packs are the user-reviewed source of
# truth, so these are documented here (xfail) instead of silently changing the lists.
# Stage 1/3 still see these messages; only the Stage 0 safety net misses them.
KNOWN_STAGE0_GAPS = [
    ("tc_003", "en", "soft spot ... is bulging (word order not in en.yaml)"),
    ("tc_014", "vi", "'chấm tím nhỏ' / 'ép cốc thủy tinh' not in vi.yaml"),
]


@pytest.mark.parametrize("case_id,lang,why", KNOWN_STAGE0_GAPS)
@pytest.mark.xfail(strict=True, reason="keyword pack recall gap, awaiting user decision")
def test_known_stage0_recall_gaps(case_id, lang, why):
    c = next(x for x in CASES if x["id"] == case_id)
    assert _screen(c["en_query" if lang == "en" else "vi_query"], lang) is not None


@pytest.mark.parametrize("case_id", ["tc_009", "tc_015", "tc_019", "vx_04"])
def test_benign_cases_raise_no_flag_in_either_language(case_id):
    c = next(x for x in CASES if x["id"] == case_id)
    assert _screen(c["en_query"], "en") is None
    assert _screen(c["vi_query"], "vi") is None
