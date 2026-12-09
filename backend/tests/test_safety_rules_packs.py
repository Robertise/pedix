"""Structural checks on the EN/VN keyword packs and flag definitions."""
from agent.safety_rules import flag_keywords, flag_names, load_packs
from agent.stage0_safety import (
    AGE_DEPENDENT_FLAGS,
    CONTEXT_SENSITIVE_FLAGS,
    UNAMBIGUOUS_FLAGS,
)
from common.text_normalize import fold
from localization.catalog import _load


def _defined_flags():
    return set(UNAMBIGUOUS_FLAGS) | set(CONTEXT_SENSITIVE_FLAGS) | {f["name"] for f in AGE_DEPENDENT_FLAGS}


def test_packs_cover_the_same_flags_and_sections():
    packs = load_packs()
    assert set(packs) >= {"en", "vi"}
    assert set(packs["en"]["flags"]) == set(packs["vi"]["flags"]) == _defined_flags()
    assert set(packs["en"]["content_check"]) == set(packs["vi"]["content_check"])


def test_every_flag_has_keywords_in_every_language():
    for lang, pack in load_packs().items():
        for name, keywords in pack["flags"].items():
            assert keywords, f"{lang}/{name} has no keywords"


def test_every_flag_has_localized_reason_and_action():
    for lang in ("en", "vi"):
        catalog = _load(lang)
        for name in _defined_flags():
            assert f"flag_{name}_reason" in catalog, (lang, name)
            assert f"flag_{name}_action" in catalog, (lang, name)


def test_no_keyword_belongs_to_two_flags():
    owner: dict[str, str] = {}
    for name in flag_names():
        for kw in flag_keywords(name):
            assert owner.setdefault(kw, name) == name, f"{kw!r} is in both {owner[kw]} and {name}"


def test_owner_decisions_are_respected():
    vi_all = {fold(k) for kws in load_packs()["vi"]["flags"].values() for k in kws}
    assert "tho nhanh" not in vi_all and "tho gap" not in vi_all   # fast breathing: LLM decides
    assert "li bi" not in set(flag_keywords("unresponsive"))        # li bì not a flag
    assert "sot xuat huyet" in set(flag_keywords("dengue"))         # dengue has its own flag
