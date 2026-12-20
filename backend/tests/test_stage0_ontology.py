"""T2.6: the ontology-based Stage 0 (agent/stage0_ontology.py) and the PEDIX_STAGE0 flag."""
import asyncio
import re
import socket
from pathlib import Path

import pytest
from agent.orchestrator import build_safety_screen
from agent.stage0_ontology import GENERIC_FLAG, OntologyScreen
from agent.stage0_safety import PediatricEmergencyScreen
from localization import get_locale
from localization.catalog import _load
from pipeline_config import selected_stage0

ROOT = Path(__file__).resolve().parents[2]
COVERAGE = ROOT / "ontology" / "reports" / "stage0_coverage.md"


@pytest.fixture(scope="module")
def screen():
    return OntologyScreen()


def run(screen, message, locale=None, dob=None):
    return asyncio.run(screen.screen(message, dob, locale))


def flag(screen, message, **kw):
    red, _ = run(screen, message, **kw)
    return red.triggered_pattern if red else None


# ── 1. every legacy keyword: same flag, or a documented looser decision ──────
def _coverage_rows():
    rows = []
    for line in COVERAGE.read_text(encoding="utf-8").splitlines():
        if line.startswith("| ") and not line.startswith(("| Lang", "| ---")):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


ROWS = _coverage_rows()


def test_coverage_table_has_all_196_keywords():
    assert len(ROWS) == 196


@pytest.mark.parametrize("lang,old_flag,keyword,old,concept,new,change", [r for r in ROWS if r[6] != "looser"],
                         ids=lambda v: v if isinstance(v, str) and len(v) < 25 else None)
def test_keyword_gives_the_same_flag_as_before(screen, lang, old_flag, keyword, old, concept, new, change):
    message = f"My 6-month-old baby has {keyword}." if lang == "en" else f"Bé 6 tháng tuổi bị {keyword}."
    assert flag(screen, message) == old_flag


def test_looser_keywords_are_decided_by_rules_not_forced(screen):
    """A 'looser' keyword alone is no longer forced to an emergency (dengue, mild breathing, dehydration)."""
    looser = [r for r in ROWS if r[6] == "looser" and r[1] in ("dengue", "severe_dehydration", "inconsolable_cry")]
    assert looser
    for lang, _flag, keyword, *_ in looser:
        message = f"My 6-month-old baby has {keyword}." if lang == "en" else f"Bé 6 tháng tuổi bị {keyword}."
        assert flag(screen, message) is None, keyword


# ── 2. negation: the A0 over-triage cases ────────────────────────────────────
@pytest.mark.parametrize("message", [
    "My 3-day-old has no fever, no vomiting and is feeding well, but has a few tiny white spots on the nose.",   # v2_003
    "Bé 3 ngày tuổi không sốt, không nôn, bú tốt, nhưng có vài chấm trắng nhỏ trên mũi.",
    "Bé 5 tháng tuổi sổ mũi, hắt hơi. Không sốt, không thở nhanh, không rút lõm ngực và bú bình thường.",       # v2_011 vi
    "Bé đập trán vào bàn cách đây 1 tiếng. Khóc 2 phút, không nôn, không ngất, đang chơi bình thường.",          # tc_024 vi
    "Bé 16 tháng ho nhẹ đã 2 ngày. Không sốt, không khó thở, ăn chơi bình thường.",                              # v2_019 vi
    "Bé 4 tuổi sốt 38,3°C và đau họng từ sáng nhưng vẫn ăn chơi, không nuốt đau nhiều, không khó thở.",         # v2_021 vi
    "My baby has no seizure and no blue lips, he is 4 months old and playing.",
])
def test_negated_signs_do_not_short_circuit(screen, message):
    assert flag(screen, message) is None


def test_hedged_danger_sign_still_counts_but_a_guess_does_not(screen):
    assert flag(screen, "My 8-month-old seems extremely lethargic.") == "unresponsive"
    assert flag(screen, "Bé 8 tháng hình như hơi li bì, mình không chắc.") is None


# ── 3. age ──────────────────────────────────────────────────────────────────
def test_fever_of_a_young_infant_is_an_emergency_but_not_of_an_older_child(screen):
    assert flag(screen, "My 45-day-old baby has a fever of 38.5°C and is not feeding at all.") is not None
    assert flag(screen, "My 3-year-old has a fever of 38.5°C but plays and drinks well.") is None


def test_unknown_age_uses_danger_signs_only(screen):
    assert flag(screen, "My baby is having convulsions.") == "febrile_seizure"
    assert flag(screen, "Con tôi sốt 39 độ từ sáng.") is None
    # a rule that needs a young age (fever + poor feeding up to 90 days) must not fire when the age is unknown
    assert flag(screen, "Con tôi sốt 38,5 độ và bú ít.") is None
    # a sign that is an emergency from 2 months on counts when the age is unknown (assessed as a child)
    assert flag(screen, "My baby is extremely lethargic and hard to wake.") == "unresponsive"
    red, age = run(screen, "My baby is having convulsions.")
    assert age is None and red.detected


def test_age_comes_from_the_same_resolver_as_the_legacy_screen(screen):
    assert run(screen, "My 6-month-old is having convulsions.")[1] == 180


# ── 4. text shown to the parent ─────────────────────────────────────────────
def test_stiff_neck_uses_the_generic_flag_and_names_the_sign(screen):
    en = run(screen, "My 4-year-old has a fever of 39°C and a stiff neck.", get_locale("en"))[0]
    vi = run(screen, "Bé 4 tuổi sốt 39 độ và cứng cổ.", get_locale("vi"))[0]
    assert en.triggered_pattern == vi.triggered_pattern == GENERIC_FLAG
    assert "stiff neck" in en.reason.lower() and "911" in en.immediate_action
    assert "cứng cổ" in vi.reason.lower() and "115" in vi.immediate_action


def test_every_flag_the_screen_can_return_has_text_in_both_languages():
    onto = OntologyScreen()._onto
    names = {GENERIC_FLAG}
    for record in onto.by_type("Finding", "DangerSign"):
        names.update(getattr(record, "legacyFlags", None) or [])
    for lang in ("en", "vi"):
        catalog = _load(lang)
        for name in names:
            assert f"flag_{name}_reason" in catalog and f"flag_{name}_action" in catalog, (lang, name)


# ── 5. no LLM, no network ───────────────────────────────────────────────────
def test_screen_makes_no_network_call_and_ignores_the_client(monkeypatch):
    class Boom:
        def __getattr__(self, name):
            raise AssertionError("the client was used")

    def refuse(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    s = OntologyScreen(Boom())
    assert flag(s, "My 6-month-old has been having convulsions for 5 minutes.") == "febrile_seizure"
    assert flag(s, "My 6-month-old has no fever and is playing.") is None
    assert not hasattr(s, "_haiku_context_check")


# ── 6. the flag ─────────────────────────────────────────────────────────────
def test_default_is_ontology_and_legacy_is_opt_in(monkeypatch):
    monkeypatch.delenv("PEDIX_STAGE0", raising=False)
    assert selected_stage0() == "ontology"
    assert isinstance(build_safety_screen(None), OntologyScreen)
    monkeypatch.setenv("PEDIX_STAGE0", "legacy")
    assert isinstance(build_safety_screen(None), PediatricEmergencyScreen)


def test_unknown_stage0_value_is_an_error(monkeypatch):
    monkeypatch.setenv("PEDIX_STAGE0", "onthology")
    with pytest.raises(ValueError):
        selected_stage0()
    assert selected_stage0({"PEDIX_STAGE0": " Ontology "}) == "ontology"


def test_orchestrator_has_no_other_screen_wiring():
    src = (ROOT / "backend" / "agent" / "orchestrator.py").read_text(encoding="utf-8")
    assert len(re.findall(r"PediatricEmergencyScreen\(", src)) == 1
    assert "build_safety_screen(bedrock)" in src


# ── 7. floors on the labelled cases (same numbers as scripts/reports/stage0_trial.md) ──
@pytest.fixture(scope="module")
def trial():
    from scripts.stage0_trial import collect, summarize

    return summarize(collect())


def test_trial_floors(trial):
    caught, _ = trial["table"]["ontology"]
    assert trial["emergencies"] == 46 and trial["others"] == 134
    assert caught >= 35
    assert len(trial["false_alarms"]) <= 1


def test_ontology_screen_keeps_every_certain_legacy_catch(trial):
    """What the legacy screen flags without asking Haiku (seizure, cyanosis, ...) must still be flagged."""
    assert trial["legacy_certain_missed"] == []


def test_trial_report_is_up_to_date():
    from scripts.stage0_trial import main

    assert main(["--check"]) == 0
