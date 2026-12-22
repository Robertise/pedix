"""
Safety Gate, Intake, the interview loop and its interrupt (tasks T2.6, T3.2, T3.6).

  safety_gate   deterministic. Full / single variants: OntologyScreen (PedOnto). No-ontology variant:
                the legacy keyword + Haiku screen, because that variant has no ontology.
  intake        ONE LLM call replaces the legacy intent detection + Stage 1. The model must answer with
                ontology concept ids (an enum in the tool schema), so what it returns is machine-checkable;
                the deterministic Matcher reads the same text first and the two are merged on the safe side
                (present beats unknown beats absent). If the LLM fails, the Matcher result alone is used.
  interview     deterministic (interview.py): asks the next few questions, or decides there is enough to answer.
  ask_parent    LangGraph `interrupt`: the run pauses here and resumes with the parent's reply, then Intake reads it.

The questions come from the rule engine (findings whose answer could raise the urgency). The model may point at the
ones that fit the complaint best, but only among those. No question is asked twice in a conversation.
When the parent only ticks answers on the card, Intake reads them directly and makes no LLM call.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agent.stage_content_check import ContentCheck
from langgraph.types import interrupt
from localization import get_locale

from common.age_utils import resolve_age_days
from ontology.interview import load_interview

from . import routing
from .deps import Deps
from .interview import ABSENT, AGE, PRESENT, UNKNOWN, Interviewer, update_findings

logger = logging.getLogger(__name__)

SEVERITY = {PRESENT: 0, UNKNOWN: 1, ABSENT: 2}
MAX_LLM_QUESTIONS = 3   # no-ontology variant (A2): questions come from the model, not the rule engine
MAX_SUGGESTED = 4       # concepts the model may propose to ask about next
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
- about_this_child: true when the message describes a particular child who has a symptom, an injury or took something
  now, even if the parent only asks about a medicine or a dose; false for a question about children in general.
- ask_next: at most 4 ids of concepts NOT yet known that an experienced pediatric nurse would ask about first for
  this complaint, most useful first. Leave out what the parent already answered.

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
                "about_this_child": {"type": "boolean"},
                "ask_next": {"type": "array", "maxItems": MAX_SUGGESTED, "items": {"type": "string", "enum": ids}},
            },
            "required": ["intent", "summary_en", "findings", "about_this_child"],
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


def _intent_for_turn(intent: str, state: dict[str, Any]) -> str:
    """After a clarification the conversation is a triage by definition: a short reply such as "No, none of those"
    must never be read as a general question (that would hand the whole case to the legacy handlers)."""
    return "triage" if state.get("turn", 1) >= 2 else intent


def _is_about_this_child(data: dict[str, Any], findings: dict[str, str], meds: list[str], age: Any) -> bool:
    """A sick child must never leave the triage path because the parent phrased the message as a question
    ("how much ibuprofen can I give?"). The model's own flag decides; without it, or for a dangerous topic, a known
    age together with a symptom or a medicine is enough."""
    if data.get("about_this_child") is True:
        return True
    concrete = age is not None and (PRESENT in findings.values() or bool(meds))
    return concrete and (data.get("about_this_child") is None or data.get("intent") == "high_stakes_general")


def user_text_of(state: dict[str, Any]) -> str:
    return state.get("user_text") or state.get("message", "")


# ---- nodes -------------------------------------------------------------------------------------

def _interviewer(deps: Deps) -> Interviewer:
    return Interviewer(deps.onto, deps.engine, load_interview(deps.onto), deps.question_limits)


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
    interviewer = _interviewer(deps) if deps.has_ontology else None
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
        reply = state.get("reply") or {}
        items = state.get("clarification_items") or []
        answers = reply.get("answers")
        ticked_only = answers is not None and not reply.get("note")       # nothing typed: no model call needed
        if answers is None and reply:
            answers = interviewer.answers_from_text(items, state["message"])

        result = deps.matcher.match(text)
        read = result.statuses()
        measurements = {**(state.get("measurements") or {}), **result.measurements}
        meds = sorted({c for c in read if c in deps.onto and deps.onto.get(c).type == "Medication"}
                      | set(state.get("medications") or []))
        read = {c: s for c, s in read.items() if c in valid}
        summary = state.get("symptom_summary_en") or text
        suggested = list(state.get("ask_next") or [])
        age = state.get("age_days")
        if age is None:
            age = result.age_days
        if system is not None and not ticked_only:
            try:
                messages = [{"role": m["role"], "content": m["content"]} for m in state.get("history", [])]
                messages.append({"role": "user", "content": state["message"]})
                data = await asyncio.wait_for(
                    deps.llm.ainvoke_with_tools(system=system, messages=messages, tools=[tool],
                                                max_tokens=INTAKE_MAX_TOKENS),
                    deps.timeouts["intake"])
                out["llm_calls"] = 1
                read = merge_findings(read, clean_llm_findings(data.get("findings"), valid))
                meds = sorted(set(meds) | {m for m in data.get("medications") or [] if m in deps.onto})
                summary = (data.get("summary_en") or "").strip() or text
                suggested = [c for c in data.get("ask_next") or [] if c in valid][:MAX_SUGGESTED] or suggested
                if age is None and isinstance(data.get("age_days"), int) and data["age_days"] >= 0:
                    age = data["age_days"]
                if data.get("intent") in ("triage", "general", "high_stakes_general"):
                    out["intent"] = _intent_for_turn(data["intent"], state)
                    if out["intent"] != "triage" and _is_about_this_child(data, read, meds, age):
                        out["intent"] = "triage"
            except Exception as exc:  # noqa: BLE001 - the Matcher result stands on its own
                logger.warning("intake LLM failed, using the matcher alone: %s", exc)
                note = f"fallback: {type(exc).__name__}"

        before = state.get("findings") or {}
        findings = update_findings(before, read)
        if answers:
            told, measured, told_age = interviewer.read_answers(items, answers)
            findings = update_findings(findings, told)
            measurements.update(measured)
            age = told_age if age is None else age
        if ticked_only:
            new = [deps.onto.label(c, "en") for c, s in findings.items() if s == PRESENT and before.get(c) != PRESENT]
            summary += f" Also: {', '.join(new)}." if new else ""
        out.update(findings=findings, measurements=measurements, medications=meds, ask_next=suggested,
                   symptom_summary_en=summary, age_days=age, needs_clarification=False)
        if note:
            out["_note"] = note
        return out
    return intake


def make_interview(deps: Deps):
    interviewer = _interviewer(deps)

    async def interview(state: dict[str, Any]) -> dict[str, Any]:
        locale = get_locale(state.get("lang"))
        so_far = state.get("interview") or {}
        rounds, total, asked = so_far.get("round", 0), so_far.get("total", 0), list(so_far.get("asked") or [])
        plan = interviewer.plan(
            age_days=state.get("age_days"), findings=state.get("findings") or {},
            measurements=state.get("measurements") or {}, locale=locale, asked=asked,
            suggested=state.get("ask_next") or [], rounds=rounds, total=total,
            skipped=_skipped(state.get("reply") or {"text": state.get("message", "")}, locale))
        count = len(plan.items)
        out: dict[str, Any] = {
            "needs_clarification": bool(plan.items), "clarification_items": plan.items,
            "interview": {"round": rounds + (1 if count else 0), "count": count, "total": total + count,
                          "asked": asked + plan.keys, "stop": plan.stop, "extended": plan.extended,
                          "unknown": plan.unknown, "danger_unknown": plan.danger_unknown}}
        if plan.items:
            questions = [i["question"] for i in plan.items]
            only_age = [i["id"] for i in plan.items] == [AGE]
            intro = "age_question" if only_age else "clarify_intro" if rounds == 0 else "clarify_intro_more"
            out["clarification"] = {"intro": locale.t(intro), "questions": questions,
                                    "options": _flat_options(plan.items[0])}
        return out
    return interview


def _flat_options(item: dict[str, Any]) -> list[str]:
    """Quick-tap texts of one item, for clients that do not draw the card."""
    return [o["label"] if isinstance(o, dict) else o for o in item.get("options") or []]


def _skipped(reply: dict[str, Any], locale) -> bool:
    """Skip sends an empty answer list; an older client sends only the fixed sentence of the button."""
    if reply.get("answers") is not None:
        return not reply["answers"] and not reply.get("note")
    return reply.get("text", "").strip() in locale.tl("clarify_skip_replies")


def asked_text(asked: dict[str, Any], items: list[dict[str, Any]]) -> str:
    """The questions as the model should see them in the history, with the options of a tick-list."""
    lines = [asked.get("intro", ""), ""] if asked.get("intro") else []
    by_question = {i["question"]: i for i in items}
    for q in asked.get("questions", []):
        item = by_question.get(q) or {}
        listed = _flat_options(item) if item.get("kind") in ("multi", "choice") else []
        lines.append(f"- {q} ({'; '.join(listed)})" if listed else f"- {q}")
    return "\n".join(lines)


def make_ask_parent(deps: Deps):
    async def ask_parent(state: dict[str, Any]) -> dict[str, Any]:
        answer = interrupt(state.get("clarification") or {})
        # {"text", "answers", "note"} from GraphAgent; a plain string is a typed reply
        reply = dict(answer) if isinstance(answer, dict) else {"text": str(answer or "")}
        text = str(reply.get("text") or "").strip()
        reply["text"] = text
        history = list(state.get("history", []))
        history.append({"role": "user", "content": state["message"]})
        history.append({"role": "assistant",
                        "content": asked_text(state.get("clarification") or {}, state.get("clarification_items") or [])})
        # Ticked answers are read as data; only what the parent typed is matched as text.
        typed = text if reply.get("answers") is None else str(reply.get("note") or "").strip()
        return {
            "history": history, "message": text, "turn": state.get("turn", 1) + 1, "reply": reply,
            "user_text": (user_text_of(state) + "\n" + typed).strip(), "needs_clarification": False,
        }
    return ask_parent
