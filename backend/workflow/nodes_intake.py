"""
Safety Gate, Intake and the clarification interrupt (tasks T2.6, T3.2, T3.6).

  safety_gate   deterministic. Full / single variants: OntologyScreen (PedOnto). No-ontology variant:
                the legacy keyword + Haiku screen, because that variant has no ontology.
  intake        ONE LLM call replaces the legacy intent detection + Stage 1. The model must answer with
                ontology concept ids (an enum in the tool schema), so what it returns is machine-checkable;
                the deterministic Matcher reads the same text first and the two are merged on the safe side
                (present beats unknown beats absent). If the LLM fails, the Matcher result alone is used.
  ask_parent    LangGraph `interrupt`: the run pauses here and resumes with the parent's reply.

The questions asked come from the rule engine (findings whose answer could raise the urgency), not from
the LLM, and are asked at most once per conversation.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agent.stage_content_check import ContentCheck
from langgraph.types import interrupt
from localization import get_locale

from common.age_utils import resolve_age_days

from . import routing
from .deps import Deps

logger = logging.getLogger(__name__)

PRESENT, ABSENT, UNKNOWN = "present", "absent", "unknown"
SEVERITY = {PRESENT: 0, UNKNOWN: 1, ABSENT: 2}
MAX_LLM_QUESTIONS = 3   # only the no-ontology variant (A2): its questions come from the model, not from the rule engine
INTAKE_MAX_TOKENS = 700

INTAKE_SYSTEM = """You are the intake step of a pediatric triage assistant. A parent describes a sick child, in English or Vietnamese.
Your job is ONLY to record what the parent said as structured facts. Do not diagnose, do not advise.

Rules:
- intent: "triage" when the parent describes THIS child's symptoms or asks what to do now; "general" for a general health
  question not about a current illness; "high_stakes_general" for a general question about a dangerous topic
  (poisoning, overdose, medicine doses, injuries) that is not clearly about a child who is ill right now.
- findings: list only concepts the parent stated or clearly implied, using ids from the list below. state = "present" when
  stated, "absent" ONLY when the parent explicitly denies it, "unknown" when the parent is unsure ("maybe", "not sure").
- age_days: the child's age in days if it can be worked out from the message (1 month = 30 days, 1 year = 365), else null.
- summary_en: one plain English sentence (at most 40 words) about the child's symptoms, for searching English guidelines.
- medications: ids of medicines the parent says they gave or plan to give.

Concept ids (id: English name):
{concepts}
"""

NO_ONTO_SYSTEM = """You are the intake step of a pediatric triage assistant. A parent describes a sick child, in English or Vietnamese.
Record what was said; do not diagnose or advise.
- intent: "triage" for this child's symptoms; "general" for a general health question; "high_stakes_general" for a
  general question about a dangerous topic (poisoning, overdose, doses) not clearly about a child who is ill now.
- age_days: the child's age in days if known (1 month = 30 days, 1 year = 365), else null.
- summary_en: one plain English sentence (at most 40 words) about the symptoms.
- needs_clarification: true only when a key fact is missing that changes how urgent this is; then give at most 3
  short questions in the parent's language and at most 4 short quick-tap answers.
"""


# ---- helpers -----------------------------------------------------------------------------------

def merge_findings(*maps: dict[str, str]) -> dict[str, str]:
    """Merge status maps on the safe side: present beats unknown beats absent."""
    out: dict[str, str] = {}
    for m in maps:
        for concept, status in m.items():
            if status not in SEVERITY:
                continue
            if concept not in out or SEVERITY[status] < SEVERITY[out[concept]]:
                out[concept] = status
    return out


def concept_list(onto) -> list[tuple[str, str]]:
    return [(r.id, r.label.en) for r in onto.by_type("Finding", "DangerSign")]


def intake_tool(onto) -> dict:
    """Tool schema whose `id` fields are enums of the ontology: the model cannot invent a concept."""
    ids = [i for i, _ in concept_list(onto)]
    meds = [r.id for r in onto.by_type("Medication")]
    return {
        "name": "record_intake",
        "description": "Record the parent's message as structured facts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": ["triage", "general", "high_stakes_general"]},
                "summary_en": {"type": "string"},
                "age_days": {"type": ["integer", "null"], "minimum": 0},
                "findings": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string", "enum": ids},
                                   "state": {"type": "string", "enum": [PRESENT, ABSENT, UNKNOWN]}},
                    "required": ["id", "state"]}},
                "medications": {"type": "array", "items": {"type": "string", "enum": meds}},
            },
            "required": ["intent", "summary_en", "findings"],
        },
    }


def no_onto_tool() -> dict:
    return {
        "name": "record_intake",
        "description": "Record the parent's message as structured facts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": ["triage", "general", "high_stakes_general"]},
                "summary_en": {"type": "string"},
                "age_days": {"type": ["integer", "null"], "minimum": 0},
                "needs_clarification": {"type": "boolean"},
                "questions": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_LLM_QUESTIONS},
                "options": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
            },
            "required": ["intent", "summary_en", "needs_clarification"],
        },
    }


def clean_llm_findings(raw: Any, valid: set[str]) -> dict[str, str]:
    """Keep only well-formed entries whose id is a known concept (the enum should guarantee it; this is the
    second line of defence against a model that ignores the schema)."""
    out: dict[str, str] = {}
    for item in raw or []:
        if isinstance(item, dict) and item.get("id") in valid and item.get("state") in SEVERITY:
            out = merge_findings(out, {item["id"]: item["state"]})
    return out


def pick_questions(assessment, onto, lang: str) -> list[dict[str, Any]]:
    """Every finding whose answer could raise the urgency, most serious first.

    There is no cap: the parent may answer any of them, none are required, and an unanswered one stays "unknown"
    for the rule engine (the card in the UI scrolls and lets the parent skip)."""
    template = get_locale(lang).t
    chosen = sorted(assessment.questions, key=lambda q: (routing.rank(q.raises_to), q.finding))
    items = []
    for q in chosen:
        label = onto.label(q.finding, lang if lang in ("en", "vi") else "en")
        items.append({"id": q.finding, "question": template("clarify_item_question", symptom=label), "symptom": label,
                      "options": get_locale(lang).tl("clarify_item_options"), "raises_to": q.raises_to})
    return items


def _intent_for_turn(intent: str, state: dict[str, Any]) -> str:
    """After a clarification the conversation is a triage by definition: a short reply such as "No, none of those"
    must never be read as a general question (that would hand the whole case to the legacy handlers)."""
    return "triage" if state.get("turn", 1) >= 2 else intent


def user_text_of(state: dict[str, Any]) -> str:
    return state.get("user_text") or state.get("message", "")


# ---- nodes -------------------------------------------------------------------------------------

def make_safety_gate(deps: Deps):
    async def safety_gate(state: dict[str, Any]) -> dict[str, Any]:
        locale = get_locale(state.get("lang"))
        # The legacy screen runs a Haiku check per keyword, so it sees only the newest message;
        # the ontology screen is deterministic and reads the whole conversation (age may be in turn 1).
        text = state["message"] if deps.variant == routing.NO_ONTO else user_text_of(state)
        red, age = await deps.safety.screen(text, state.get("profile_dob"), locale)
        if age is None:
            age = resolve_age_days(user_text_of(state), state.get("profile_dob"))
        safety = {"triggered": bool(red and red.detected), "pattern": red.triggered_pattern if red else None}
        out: dict[str, Any] = {"safety": safety, "age_days": age}
        if red and red.detected:
            safety.update(reason=red.reason, action=red.immediate_action)
            return out
        # Content check (greeting / too vague) only after the safety screen, like the legacy order.
        check = ContentCheck.check(message=state["message"], history=state.get("history", []))
        out["content_check"] = {"passed": check.should_pass, "reason": check.reason}
        if not check.should_pass:
            out["intent"] = "greeting"
        return out
    return safety_gate


def make_intake(deps: Deps, *, use_llm: bool = True):
    """`use_llm=False` is the single-agent variant (A1): the Matcher reads the message, no intake call."""
    tool = intake_tool(deps.onto) if (use_llm and deps.has_ontology) else None
    valid = {i for i, _ in concept_list(deps.onto)} if deps.has_ontology else set()
    system = None
    if tool is not None:
        system = INTAKE_SYSTEM.format(concepts="\n".join(f"{i}: {label}" for i, label in concept_list(deps.onto)))

    async def intake(state: dict[str, Any]) -> dict[str, Any]:
        text = user_text_of(state)
        lang = state.get("lang", "en")
        out: dict[str, Any] = {"intent": "triage"}
        note = ""

        # --- no-ontology variant: the LLM alone reads the message (this is the A2 baseline) ---
        if not deps.has_ontology:
            data: dict[str, Any] = {}
            try:
                messages = [{"role": m["role"], "content": m["content"]} for m in state.get("history", [])]
                messages.append({"role": "user", "content": state["message"]})
                data = await asyncio.wait_for(
                    deps.llm.ainvoke_with_tools(system=NO_ONTO_SYSTEM, messages=messages,
                                                tools=[no_onto_tool()], max_tokens=INTAKE_MAX_TOKENS),
                    deps.timeouts["intake"])
                out["llm_calls"] = 1
            except Exception as exc:  # noqa: BLE001 - any failure falls back to "ask for details"
                logger.warning("intake LLM failed: %s", exc)
                note = f"error: {type(exc).__name__}"
            age = state.get("age_days")
            if age is None and isinstance(data.get("age_days"), int):
                age = data["age_days"]
            out.update(intent=_intent_for_turn(data.get("intent", "triage"), state), age_days=age,
                       symptom_summary_en=data.get("summary_en") or text, findings={}, measurements={}, medications=[])
            first_turn = state.get("turn", 1) == 1 and not state.get("history")
            ask = first_turn and (age is None or bool(data.get("needs_clarification")))
            if ask:
                locale = get_locale(lang)
                if age is None:
                    questions, options = [locale.t("age_question_short")], locale.tl("age_options")
                else:
                    questions = list(data.get("questions") or [locale.t("clarify_default_question")])[:MAX_LLM_QUESTIONS]
                    options = list(data.get("options") or locale.tl("clarify_default_options"))[:4]
                out.update(needs_clarification=True, clarification_items=[],
                           clarification={"intro": locale.t("age_question") if age is None else locale.t("clarify_intro"),
                                          "questions": questions, "options": options})
            else:
                out["needs_clarification"] = False
            if note:
                out["_note"] = note
            return out

        # --- ontology variants: Matcher first, LLM adds what the Matcher could not read ---
        result = deps.matcher.match(text)
        findings = result.statuses()
        measurements = dict(result.measurements)
        meds = sorted(c for c in findings if c in deps.onto and deps.onto.get(c).type == "Medication")
        findings = {c: s for c, s in findings.items() if c in valid}
        summary = text
        age = state.get("age_days")
        if age is None:
            age = result.age_days
        if system is not None:
            try:
                messages = [{"role": m["role"], "content": m["content"]} for m in state.get("history", [])]
                messages.append({"role": "user", "content": state["message"]})
                data = await asyncio.wait_for(
                    deps.llm.ainvoke_with_tools(system=system, messages=messages, tools=[tool],
                                                max_tokens=INTAKE_MAX_TOKENS),
                    deps.timeouts["intake"])
                out["llm_calls"] = 1
                findings = merge_findings(findings, clean_llm_findings(data.get("findings"), valid))
                meds = sorted(set(meds) | {m for m in data.get("medications") or [] if m in deps.onto})
                summary = (data.get("summary_en") or "").strip() or text
                if age is None and isinstance(data.get("age_days"), int) and data["age_days"] >= 0:
                    age = data["age_days"]
                if data.get("intent") in ("triage", "general", "high_stakes_general"):
                    out["intent"] = _intent_for_turn(data["intent"], state)
            except Exception as exc:  # noqa: BLE001 - the Matcher result stands on its own
                logger.warning("intake LLM failed, using the matcher alone: %s", exc)
                note = f"fallback: {type(exc).__name__}"
        out.update(findings=findings, measurements=measurements, medications=meds,
                   symptom_summary_en=summary, age_days=age)
        if out["intent"] != "triage":
            out["needs_clarification"] = False
            return out

        first_turn = state.get("turn", 1) == 1 and not state.get("history")
        out["needs_clarification"] = False
        if first_turn:
            locale = get_locale(lang)
            if age is None:
                out.update(needs_clarification=True, clarification_items=[],
                           clarification={"intro": locale.t("age_question"),
                                          "questions": [locale.t("age_question_short")],
                                          "options": locale.tl("age_options")})
            else:
                assessment = deps.engine.assess(age, findings, measurements)
                if assessment.urgency is None and assessment.questions:
                    items = pick_questions(assessment, deps.onto, lang)
                    out.update(needs_clarification=True, clarification_items=items,
                               clarification={"intro": locale.t("clarify_intro"),
                                              "questions": [i["question"] for i in items],
                                              "options": locale.tl("clarify_item_options")})
        if note:
            out["_note"] = note
        return out
    return intake


def make_ask_parent(deps: Deps):
    async def ask_parent(state: dict[str, Any]) -> dict[str, Any]:
        reply = interrupt(state.get("clarification") or {})
        reply = str(reply or "").strip()
        asked = state.get("clarification") or {}
        history = list(state.get("history", []))
        history.append({"role": "user", "content": state["message"]})
        history.append({"role": "assistant", "content": "\n".join([asked.get("intro", ""), *asked.get("questions", [])])})
        return {
            "history": history, "message": reply, "turn": 2,
            "user_text": (user_text_of(state) + "\n" + reply).strip(),
            "needs_clarification": False, "clarification_items": [],
        }
    return ask_parent


