"""Stage 0 safety screen: English + Vietnamese, with the LLM context check stubbed."""
import asyncio

import pytest

from agent.stage0_safety import PediatricEmergencyScreen
from localization import get_locale


class StubScreen(PediatricEmergencyScreen):
    """Screen whose LLM context check is replaced by a fixed answer (and records calls)."""

    def __init__(self, llm_says_real: bool = True):
        super().__init__(None)
        self.llm_says_real = llm_says_real
        self.calls: list[str] = []

    async def _haiku_context_check(self, keyword_or_pattern, message):
        self.calls.append(keyword_or_pattern)
        return self.llm_says_real


def run(screen, message, locale=None, dob=None):
    return asyncio.run(screen.screen(message, dob, locale))


# ── Unambiguous flags: no LLM call, accented or not ───────────────────────────
@pytest.mark.parametrize("message,flag", [
    ("bé nhà tôi bị co giật", "febrile_seizure"),
    ("be nha toi bi co giat", "febrile_seizure"),
    ("BÉ LÊN CƠN GIẬT", "febrile_seizure"),
    ("môi bé tím tái", "cyanosis"),
    ("moi be tim tai", "cyanosis"),
    ("thóp phồng lên", "bulging_fontanelle"),
    ("bé có chấm xuất huyết dưới da", "petechiae_purpura"),
    ("my child has blue lips", "cyanosis"),
    ("he had two seizures today", "febrile_seizure"),
    ("the soft spot looks like a bulging fontanelle", "bulging_fontanelle"),
    ("small purple spots that do not fade, petechiae", "petechiae_purpura"),
])
def test_unambiguous_flags(message, flag):
    screen = StubScreen()
    red, _ = run(screen, message)
    assert red is not None and red.triggered_pattern == flag
    assert screen.calls == []


# ── Context-sensitive flags: LLM decides ──────────────────────────────────────
def test_context_flag_fires_when_llm_confirms():
    screen = StubScreen(llm_says_real=True)
    red, _ = run(screen, "bé nhà tôi khó thở")
    assert red.triggered_pattern == "breathing_difficulty"
    assert screen.calls == ["kho tho"]


def test_context_flag_suppressed_when_llm_says_negated():
    screen = StubScreen(llm_says_real=False)
    red, _ = run(screen, "bé không khó thở, chỉ hơi sổ mũi")
    assert red is None
    assert screen.calls  # the LLM was consulted


@pytest.mark.parametrize("message,flag", [
    ("bé bị sốt xuất huyết", "dengue"),
    ("the doctor said it might be dengue", "dengue"),
    ("bé không đi tiểu từ sáng", "severe_dehydration"),
    ("bé khóc thét không dỗ được", "inconsolable_cry"),
    ("bé gọi không dậy", "unresponsive"),
])
def test_context_flags_bilingual(message, flag):
    red, _ = run(StubScreen(True), message)
    assert red is not None and red.triggered_pattern == flag


# ── Age-dependent flags ───────────────────────────────────────────────────────
@pytest.mark.parametrize("message", [
    "bé 2 tuần tuổi bị sốt",
    "con toi 2 tuan tuoi bi sot",
    "my 2 week old has a fever",
    "my 2 week old is 38.5C",
    "my 2 week old reads 38C on the thermometer",
    "my 3 week old temp 100.4F",
    "bé 2 tuần tuổi đo được 38,5 độ",
    "bé 2 tháng tuổi nhiệt độ 38.5°",
])
def test_fever_in_young_infant(message):
    red, _ = run(StubScreen(True), message)
    assert red is not None and red.triggered_pattern == "fever_young_infant"


@pytest.mark.parametrize("message", [
    "bé 2 tuổi bị sốt",
    "bé 6 tháng bị sốt",
    "my 3 year old has a fever",
    "my 6 month old has a fever of 38.5C",
])
def test_fever_in_older_child_is_not_an_emergency_flag(message):
    red, _ = run(StubScreen(True), message)
    assert red is None


def test_fever_duration_is_not_mistaken_for_age():
    # Previously "for 3 days" was parsed as a 3-day-old newborn => false emergency.
    red, age = run(StubScreen(True), "my baby has had a fever for 3 days")
    assert age is None and red is None
    red, age = run(StubScreen(True), "bé sốt 3 ngày rồi")
    assert age is None and red is None


def test_newborn_feeding_refusal_both_languages():
    for message in ("my 10 day old is not feeding", "bé 10 ngày tuổi bỏ bú"):
        red, _ = run(StubScreen(True), message)
        assert red is not None and red.triggered_pattern == "not_feeding_newborn"


# ── Matching quality ──────────────────────────────────────────────────────────
def test_whole_word_matching_avoids_false_positives():
    red, _ = run(StubScreen(True), "he is benefitting from the new formula")
    assert red is None


def test_existing_english_false_positive_cases_still_pass():
    for message in (
        "my toddler had a fit of crying when I left the room",
        "my child is limping after the fall at the playground",
        "my baby keeps grunting while pooping",
    ):
        red, _ = run(StubScreen(True), message)
        assert red is None, message


# ── Localized output ──────────────────────────────────────────────────────────
def test_text_follows_locale_not_message_language():
    red, _ = run(StubScreen(), "bé nhà tôi bị co giật", get_locale("vi"))
    assert "115" in red.immediate_action and "co giật" in red.reason.lower()
    red, _ = run(StubScreen(), "bé nhà tôi bị co giật", get_locale("en"))
    assert "911" in red.immediate_action and "Seizure" in red.reason  # EN UI, VN message: still flagged
    red, _ = run(StubScreen(), "my child is having a seizure")  # default locale = English
    assert "911" in red.immediate_action


def test_mixed_language_message_is_flagged():
    red, _ = run(StubScreen(), "bé bị seizure từ sáng")
    assert red is not None and red.triggered_pattern == "febrile_seizure"
