"""
Communicator (task T3.5): turns the decision into the parent-facing answer.

  * red flag from the Safety Gate  -> the fixed emergency text, no LLM;
  * a decision                     -> a CarePathway built from the ontology (care setting, actions) and the
                                      parent message written by the existing Stage 5 prose generator, checked by
                                      the OutputValidator; if the LLM fails or the text is flagged, a plain
                                      deterministic template is used, so the parent always gets an answer;
  * not a triage question          -> `delegate`: the legacy handlers (general questions, confirmations) answer.

When the interview stopped before everything relevant was known (the parent skipped, the question limit was reached,
the age is unknown), the answer says what is still unknown and which danger signs need emergency care.

The urgency in the answer is always `state["final"]["urgency"]`; the LLM only writes words around it.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from agent.models import CarePathway, ReasoningTrace, UrgencyLevel
from localization import Locale, get_locale

from ontology.interview import load_interview

from . import routing
from .deps import Deps
from .interview import DANGER, STOP_LIMIT, STOP_NO_AGE, STOP_SKIPPED
from .nodes_reason import FAIL_SAFE_URGENCY

logger = logging.getLogger(__name__)

# urgency -> (CareSetting id, Action ids) used when no rule gave a recommendation
DEFAULT_PLAN = {
    "emergency": ("PO:care_emergency_department", ["PO:act_call_emergency", "PO:act_go_to_er_now"]),
    "urgent": ("PO:care_hospital_same_day", ["PO:act_see_doctor_today", "PO:act_return_if_worse"]),
    "soon": ("PO:care_clinic_24h", ["PO:act_see_doctor_24h", "PO:act_return_if_worse"]),
    "routine": ("PO:care_clinic_routine", ["PO:act_book_routine_visit", "PO:act_return_if_worse"]),
    "self_care": ("PO:care_home", ["PO:act_monitor_at_home", "PO:act_return_if_worse"]),
}
# CareSetting id -> the care_setting words the rest of the app already uses
CARE_SETTING_NAME = {
    "PO:care_emergency_department": "Pediatric ED",
    "PO:care_hospital_same_day": "Urgent Care",
    "PO:care_clinic_24h": "Pediatrician",
    "PO:care_clinic_routine": "Pediatrician",
    "PO:care_home": "Home monitoring",
}
OFFLINE_NAME = {"emergency": "Pediatric ED", "urgent": "Urgent Care", "soon": "Pediatrician",
                "routine": "Pediatrician", "self_care": "Home monitoring"}


def plan_for(urgency: str, state: dict[str, Any], deps: Deps) -> tuple[str, list[str]]:
    """(care setting name, action texts in the parent's language)."""
    lang = state.get("lang") if state.get("lang") in ("en", "vi") else "en"
    if not deps.has_ontology:
        return OFFLINE_NAME[urgency], []
    setting_id, action_ids = DEFAULT_PLAN[urgency]
    rules = state.get("rule_result") or {}
    cls = rules.get("classification")
    # a rule's own recommendation wins when it agrees with the final urgency
    if cls and cls in deps.onto and (rules.get("floor_urgency") == urgency):
        rec = list(deps.onto.get(cls).recommends)
        settings = [r for r in rec if r.startswith("PO:care_")]
        actions = [r for r in rec if r.startswith("PO:act_")]
        if settings:
            setting_id = settings[0]
        if actions:
            action_ids = actions
    return CARE_SETTING_NAME.get(setting_id, OFFLINE_NAME[urgency]), [deps.onto.label(a, lang) for a in action_ids]


def guideline_refs(state: dict[str, Any]) -> list[str]:
    refs = [str(c.get("chunk_id")) for c in state.get("evidence") or [] if c.get("chunk_id")]
    for src, page in ((state.get("rule_result") or {}).get("sources") or [])[:3]:
        refs.append(f"{src} p.{page}" if page else str(src))
    return refs or ["Pedix triage rules"]


def reasoning_text(state: dict[str, Any], deps: Deps) -> str:
    """The short "why" shown under the answer, in the parent's language (labels, prefixes and the model's own text)."""
    lang = state.get("lang") if state.get("lang") in ("en", "vi") else "en"
    locale = get_locale(lang)
    rules = state.get("rule_result") or {}
    parts = []
    if rules.get("classifications") and deps.has_ontology:
        labels = "; ".join(deps.onto.label(c, lang) for c in rules["classifications"][:3])
        parts.append(f"{locale.t('graph_rules_prefix')}: {labels}.")
    if (state.get("reasoner") or {}).get("rationale"):
        parts.append(state["reasoner"]["rationale"])
    if (state.get("critic") or {}).get("reason") and state["critic"].get("verdict") == "raise":
        parts.append(f"{locale.t('graph_review_prefix')}: {state['critic']['reason']}")
    return " ".join(parts) or locale.t("graph_reasoning_default")


def template_text(urgency: str, setting: str, actions: list[str], locale: Locale, unverified: bool,
                  med_lines: list[str]) -> str:
    lines = [locale.t(f"graph_headline_{urgency}"), "", f"{locale.t('graph_care_label')}: {setting}", ""]
    lines += [f"- {a}" for a in actions]
    lines += [f"- {m}" for m in med_lines]
    lines += ["", locale.t("warning_worsening")]
    if unverified:
        lines += ["", locale.t("graph_unverified_note")]
    return "\n".join(lines).strip()


def open_points(state: dict[str, Any], deps: Deps, danger_labels: dict[str, Any], locale: Locale) -> str:
    """What the interview could not find out, for the parent. Empty when it ended with enough information."""
    interview = state.get("interview") or {}
    if interview.get("stop") not in (STOP_SKIPPED, STOP_LIMIT, STOP_NO_AGE):
        return ""
    lang = locale.lang if locale.lang in ("en", "vi") else "en"
    lines = []
    if state.get("age_days") is None:
        lines.append(locale.t("interview_no_age_note"))
    if interview.get("unknown"):
        lines.append(locale.t("interview_unknown_note",
                              signs=", ".join(deps.onto.label(f, lang) for f in interview["unknown"])))
    danger = [danger_labels[f].get(lang) for f in interview.get("danger_unknown") or [] if f in danger_labels]
    if danger:
        lines.append(locale.t("interview_danger_note", signs=", ".join(danger)))
    return "\n\n".join(lines)


def make_communicator(deps: Deps):
    danger_labels: dict[str, Any] = {}
    if deps.has_ontology:
        danger_labels = {o.id: o for g in load_interview(deps.onto).groups if g.id == DANGER for o in g.options}

    async def communicator(state: dict[str, Any]) -> dict[str, Any]:
        locale = get_locale(state.get("lang"))
        if state.get("intent") == "greeting":
            return {"response": {"type": "greeting", "parent_message": locale.t("greeting")}}
        if state.get("intent", "triage") != "triage":
            return {"delegate": True}

        safety = state.get("safety") or {}
        if safety.get("triggered"):
            text = f"⚠️ **{safety.get('reason')}**\n\n{safety.get('action')}\n\n{locale.t('emergency_footer')}"
            return {"final": {"urgency": "emergency", "decided_by": "safety_gate", "unverified": False},
                    "response": {"type": "emergency", "parent_message": text}}

        final = state.get("final") or {}
        urgency = final.get("urgency") if final.get("urgency") in routing.URGENCY_ORDER else FAIL_SAFE_URGENCY
        unverified = bool(final.get("unverified"))
        setting, actions = plan_for(urgency, state, deps)
        meds = state.get("med_alerts") or []
        med_lines = [locale.t("graph_med_caution", medication=m.get("label", "")) for m in meds]
        pathway = CarePathway(
            urgency_level=UrgencyLevel(urgency), care_setting=setting,
            immediate_actions=actions + med_lines, clinical_reasoning=reasoning_text(state, deps),
            supporting_guidelines=guideline_refs(state),
            medication_safety={"cautions": meds} if meds else None)
        chunks = [dict(c) for c in state.get("evidence") or []]

        text: Optional[str] = (state.get("response") or {}).get("parent_message")   # A1: written by the single agent
        checklist, warnings, cited = [], [], []
        note = ""
        if text is None and deps.stage5 is not None:
            try:
                out = await asyncio.wait_for(deps.stage5.generate(pathway, chunks, ReasoningTrace(), locale),
                                             deps.timeouts["communicator"])
                text, checklist, warnings, cited = out.text, out.pre_visit_checklist, out.warning_signs, out.cited_sources
                out_llm = 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("communicator LLM failed: %s", exc)
                note = f"fallback: {type(exc).__name__}"
                out_llm = 1
        else:
            out_llm = 0
        if text is not None and deps.validator is not None and not deps.validator.validate(text).safe:
            logger.warning("output validator flagged the answer; using the template")
            text, note = None, "fallback: validator"
        if text is None:
            text = template_text(urgency, setting, actions, locale, unverified, med_lines)
            warnings = warnings or [locale.t("warning_breathing"), locale.t("warning_blue"), locale.t("warning_seizure"),
                                    locale.t("warning_unresponsive"), locale.t("warning_worsening")]
            checklist = checklist or actions
        elif unverified:
            text += "\n\n" + locale.t("graph_unverified_note")
        missing = open_points(state, deps, danger_labels, locale) if urgency != "emergency" else ""
        if missing:
            text += "\n\n" + missing
        out_state: dict[str, Any] = {
            "final": {**final, "urgency": urgency},
            "response": {"type": "emergency" if urgency == "emergency" else "recommendation",
                         "parent_message": text, "care_pathway": pathway.model_dump(mode="json"),
                         "pre_visit_checklist": checklist, "warning_signs": warnings, "cited_sources": cited},
            "llm_calls": out_llm}
        if note:
            out_state["_note"] = note
        return out_state
    return communicator
