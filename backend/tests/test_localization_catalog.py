import string

import pytest

from localization.catalog import _load, available_languages, get_message
from localization.locale import SUPPORTED_LANGS, get_locale


def _placeholders(value):
    if isinstance(value, list):
        return set()
    return {f for _, f, _, _ in string.Formatter().parse(value) if f}


def test_every_supported_language_has_a_catalog():
    assert set(SUPPORTED_LANGS) <= set(available_languages())


def test_catalogs_have_identical_keys():
    en, vi = _load("en"), _load("vi")
    assert set(en) == set(vi), (set(en) ^ set(vi))


@pytest.mark.parametrize("key", sorted(_load("en")))
def test_placeholders_and_types_match(key):
    en, vi = _load("en")[key], _load("vi")[key]
    assert type(en) is type(vi)
    assert _placeholders(en) == _placeholders(vi)
    if isinstance(en, list):
        assert len(en) == len(vi) and all(vi)


def test_emergency_number_is_localized_in_fallback():
    assert "911" in get_locale("en").t("safe_fallback")
    assert "115" in get_locale("vi").t("safe_fallback")


def test_unknown_language_falls_back_to_english():
    assert get_message("fr", "greeting") == get_message("en", "greeting")


def test_vietnamese_is_really_vietnamese():
    assert "Xin chào" in get_locale("vi").t("greeting")
