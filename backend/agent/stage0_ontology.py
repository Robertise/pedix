"""
Stage 0 built on PedOnto (task T2.6) — the deterministic safety screen without any LLM.

Same contract as `PediatricEmergencyScreen.screen`: it returns `(RedFlag | None, age_days)`, so the
orchestrator needs no change beyond choosing the class (flag `PEDIX_STAGE0=ontology`).

How it decides, in order:
  1. `resolve_age_days` reads the age (the same helper the legacy screen uses).
  2. `Matcher.default()` reads the message: every concept is present, absent (negated) or unknown.
  3. `Engine.assess` applies the reviewed rules (three-valued: only a rule that is TRUE fires).
  4. The message is a red flag only when the urgency is `emergency`.

What it does NOT do, on purpose:
  * It never calls Bedrock, Qdrant or the network. A negated sign ("không ngất", "no fever") is
    absent, so nothing short-circuits, and no fail-safe-to-emergency path exists.
  * A sign that is only "unknown" (hedged: "maybe", "hình như") does not short-circuit. The rest of
    the pipeline asks about it; the engine already lists it as a next question.
  * Cases that the legacy screen forced to emergency but PedOnto rates lower (dengue, mild difficulty
    breathing, ...) continue into the pipeline. See ontology/reports/stage0_coverage.md.

Unknown age: the rules need an age, so the child is assessed as a child (one year). A danger sign
that is an emergency in the young-infant band counts too (assessed at 30 days), but a rule that
needs a young age to fire (fever of a young infant) does not, exactly as in the legacy screen.
"""

from __future__ import annotations

from typing import Optional

from localization import Locale, get_locale

from agent.models import RedFlag
from common.age_utils import resolve_age_days

# Old flag names (they select the reason/action text and are what analytics already records).
GENERIC_FLAG = "ontology_emergency"
_CHILD_DAYS = 365
_YOUNG_INFANT_DAYS = 30


class OntologyScreen:
    """Drop-in replacement for PediatricEmergencyScreen with no LLM."""

    def __init__(self, bedrock_client=None, *, engine=None, matcher=None) -> None:
        # `bedrock_client` is accepted so both classes are built the same way; it is never used.
        from pedonto.engine import Engine
        from pedonto.matcher import Matcher

        self._matcher = matcher or Matcher.default()
        self._engine = engine or Engine(self._matcher.onto)
        self._onto = self._engine.onto

    # -- public ---------------------------------------------------------------------------------

    async def screen(
        self,
        message: str,
        profile_dob: Optional[str] = None,
        locale: Optional[Locale] = None,
    ) -> tuple[Optional[RedFlag], Optional[int]]:
        locale = locale or get_locale("en")
        age_days = resolve_age_days(message, profile_dob)
        result = self._matcher.match(message)
        statuses, measurements = result.statuses(), result.measurements

        if age_days is not None:
            assessment = self._engine.assess(age_days, statuses, measurements, with_questions=False)
            if assessment.urgency == "emergency":
                return self._red_flag(assessment, locale), age_days
            return None, age_days

        assessment = self._engine.assess(_CHILD_DAYS, statuses, measurements, with_questions=False)
        if assessment.urgency == "emergency":
            return self._red_flag(assessment, locale), age_days
        young = self._engine.assess(_YOUNG_INFANT_DAYS, statuses, measurements, with_questions=False)
        if young.urgency == "emergency" and young.emergency_signs:
            return self._red_flag(young, locale), age_days
        return None, age_days

    # -- helpers --------------------------------------------------------------------------------

    def trigger(self, assessment) -> tuple[Optional[str], str]:
        """(main concept, old flag name) for an emergency answer. `signs` lists everything to name to the parent.

        A danger sign wins. For a fired rule the old flag is used only when every finding that made the
        rule true points at the same old flag (a young infant with fever); otherwise the generic flag
        points at the most specific finding (the one with no old flag, such as a stiff neck).
        """
        if assessment.emergency_signs:
            concept = assessment.emergency_signs[0]
            return concept, self.legacy_flag(concept)
        for fired in assessment.fired_rules:
            if fired.urgency != "emergency" or not fired.matched:
                continue
            flags = {self.legacy_flag(c) for c in fired.matched}
            if len(flags) == 1:
                return fired.matched[0], flags.pop()
            plain = [c for c in fired.matched if self.legacy_flag(c) == GENERIC_FLAG]
            return (plain or list(fired.matched))[0], GENERIC_FLAG
        return None, GENERIC_FLAG

    def signs(self, assessment) -> list[str]:
        """Every concept that made this an emergency, so that the reason is complete: "fever and poor feeding",
        not only "fever" (a fever alone would not have been an emergency at that age)."""
        if assessment.emergency_signs:
            return list(assessment.emergency_signs)
        for fired in assessment.fired_rules:
            if fired.urgency == "emergency" and fired.matched:
                return list(fired.matched)
        return []

    def legacy_flag(self, concept: Optional[str]) -> str:
        """Old flag name for a concept (from `legacyFlags` in the ontology), else the generic flag."""
        if concept is not None and concept in self._onto:
            flags = getattr(self._onto.get(concept), "legacyFlags", None) or []
            if flags:
                return flags[0]
        return GENERIC_FLAG

    def _red_flag(self, assessment, locale: Locale) -> RedFlag:
        _, name = self.trigger(assessment)
        lang = locale.lang if locale.lang in ("en", "vi") else "en"
        labels = list(dict.fromkeys(self._onto.label(c, lang) for c in self.signs(assessment)))
        sign = locale.t("list_and").join([", ".join(labels[:-1]), labels[-1]] if len(labels) > 1 else labels)
        return RedFlag(
            detected=True,
            reason=locale.t(f"flag_{name}_reason", sign=sign),
            immediate_action=locale.t(f"flag_{name}_action"),
            triggered_pattern=name,
        )
