import pytest

from localization import detect_language, resolve_locale, get_locale


@pytest.mark.parametrize("text,expected", [
    ("my baby has a fever", "en"),
    ("Fever", "en"),
    ("hello", "en"),
    ("con tôi bị sốt", "vi"),
    ("con toi bi sot 2 ngay", "vi"),
    ("2 tháng", "vi"),
    ("2 thang", "vi"),
    ("toi can giup con toi", "vi"),
    ("the rat ran away", "en"),
    ("12345", "unknown"),
    ("", "unknown"),
])
def test_detect_language(text, expected):
    assert detect_language(text) == expected


def test_explicit_choice_beats_detection():
    assert resolve_locale("en", "con tôi bị sốt").lang == "en"
    assert resolve_locale("vi", "my baby has a fever").lang == "vi"
    assert resolve_locale("vi-VN", "x").lang == "vi"


def test_auto_and_missing_use_detection_then_english():
    assert resolve_locale("auto", "con tôi bị sốt").lang == "vi"
    assert resolve_locale(None, "con tôi bị sốt").lang == "vi"
    assert resolve_locale(None, "12345").lang == "en"
    assert resolve_locale("fr", "bonjour").lang == "en"


def test_emergency_numbers():
    assert get_locale("en").emergency_number == "911"
    assert get_locale("vi").emergency_number == "115"
