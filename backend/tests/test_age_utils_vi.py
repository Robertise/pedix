"""Vietnamese age extraction (phase 1)."""
import pytest

from common.age_utils import extract_age_days_from_text


@pytest.mark.parametrize("text,days", [
    ("bé nhà tôi 3 tháng tuổi", 90),
    ("con 2 tuần tuổi bị sốt", 14),
    ("bé 10 ngày tuổi", 10),
    ("bé 2 tuổi", 730),
    ("bé 1 tuổi rưỡi", 365 + 182),
    ("bé 2 tuổi 3 tháng", 730 + 90),
    ("bé 3 tháng", 90),
    ("con 2 tuần", 14),
    ("trẻ sơ sinh", 14),
    ("bé mới sinh", 14),
    # accent-free typing
    ("be 3 thang tuoi", 90),
    ("con toi 2 tuoi", 730),
    ("be so sinh", 14),
])
def test_vi_ages(text, days):
    assert extract_age_days_from_text(text) == days


@pytest.mark.parametrize("text", [
    "bé sốt 3 ngày rồi",        # duration of fever, NOT an age
    "con ho 2 tuần nay",        # duration of cough, NOT an age
    "bé bị tiêu chảy 5 ngày",
    "bé nhà tôi bị sốt",
])
def test_vi_durations_are_not_ages(text):
    assert extract_age_days_from_text(text) is None


def test_english_unchanged():
    assert extract_age_days_from_text("my 2 week old has a fever") == 14
    assert extract_age_days_from_text("3-month-old") == 90
    assert extract_age_days_from_text("newborn baby") == 14
