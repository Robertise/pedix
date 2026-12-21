"""
Decide, Reasoner and Critic (task T3.4).

Order of authority, from most to least:
  1. the rule floor (deterministic, from PedOnto): nothing below may lower it;
  2. the Critic, which can only RAISE what the Reasoner said;
  3. the Reasoner (LLM), which decides only when the rules are not conclusive.

The ONLY-ESCALATE invariant is enforced here in code (`routing.apply_floor` / `most_urgent`), never by a prompt.
Failures are safe: a failed Reasoner returns the floor, or "urgent" when there is no floor; a failed Critic
leaves the answer marked `unverified` and lifts a very low answer to "soon".
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from . import routing
from .deps import Deps

logger = logging.getLogger(__name__)

FAIL_SAFE_URGENCY = "urgent"          # when no rule and no LLM can say anything
UNVERIFIED_MINIMUM = "soon"           # an answer the Critic could not check is never less urgent than this
REASONER_MAX_TOKENS = 450
CRITIC_MAX_TOKENS = 250
EVIDENCE_IN_PROMPT = 3
EVIDENCE_CHARS = 350

LEVELS = """Urgency levels:
- emergency: call emergency services or go to an emergency department now
- urgent: a clinician should see the child today, within a few hours
- soon: a clinician visit within the next 24 hours
- routine: a routine appointment in the coming days
- self_care: can be looked after at home with warning signs explained"""

REASONER_SYSTEM = """You are the clinical reasoning step of a pediatric triage assistant for parents. You are given structured facts
about one child, the result of deterministic triage rules (a floor), and short guideline excerpts.

""" + LEVELS + """

How to decide:
- The rule floor is the lowest urgency you may give. Never go below it.
- Choose the LEAST urgent level that is consistent with the facts. Do not raise the urgency only because information
  is missing: missing facts are asked about separately. Raise above the floor only when a stated finding justifies it,
  and name that finding in `rationale`.
- Findings listed as "unknown" are not present. Findings listed as "absent" were denied by the parent.
- Do not diagnose. Keep `rationale` under 60 words, in English.
"""

REASONER_SINGLE_SUFFIX = """
You are also the only agent that writes to the parent: set `parent_message` to a short, warm reply (at most 120 words) in
the parent's language ({language}) that states the urgency, what to do now and the warning signs to watch for. Never name
a disease as a diagnosis."""

CRITIC_SYSTEM = """You are an independent pediatric safety reviewer. You see the facts about one child and a proposed urgency
level. You do not see how it was derived. Decide whether the proposed urgency is too LOW to be safe.

""" + LEVELS + """

You can only agree or raise. Raise only when a finding in the facts clearly warrants a higher level, and name that finding
in `reason` (under 40 words). Do not raise because information is missing."""


def label_of(deps: Deps, concept: str, lang: str) -> str:
    if deps.onto is not None and concept in deps.onto:
        return deps.onto.label(concept, lang if lang in ("en", "vi") else "en")
    return concept


def facts_text(state: dict[str, Any], deps: Deps, *, with_rules: bool = True) -> str:
    """The facts both LLM agents read: labels in English, no ids, short."""
    age = state.get("age_days")
    lines = [f"Child age: {age} days ({age / 30.4:.1f} months)" if age is not None else "Child age: unknown"]
    findings = state.get("findings") or {}
    for status in ("present", "unknown", "absent"):
        names = sorted(label_of(deps, c, "en") for c, s in findings.items() if s == status)
        if names:
            lines.append(f"{status.capitalize()}: " + "; ".join(names))
    if not findings:
        lines.append("Parent's words: " + (state.get("symptom_summary_en") or state.get("message", "")))
    elif state.get("symptom_summary_en"):
        lines.append("Summary: " + state["symptom_summary_en"])
    if state.get("measurements"):
        lines.append("Measurements: " + ", ".join(f"{k}={v:g}" for k, v in sorted(state["measurements"].items())))
    rules = state.get("rule_result") or {}
    if with_rules and deps.has_ontology:
        floor = rules.get("floor_urgency")
        lines.append(f"Rule floor: {floor or 'none (no rule fired)'}")
        for cls in (rules.get("classifications") or [])[:3]:
            lines.append("Rule classification: " + label_of(deps, cls, "en"))
    for alert in state.get("med_alerts") or []:
        lines.append(f"Medicine caution: {alert.get('label')} ({'; '.join(alert.get('reasons', []))})")
    for chunk in (state.get("evidence") or [])[:EVIDENCE_IN_PROMPT]:
        lines.append(f"Guideline ({chunk.get('source_authority')}): {(chunk.get('text') or '')[:EVIDENCE_CHARS]}")
    return "\n".join(lines)


def reasoner_tool(single: bool) -> dict:
    props: dict[str, Any] = {
        "urgency": {"type": "string", "enum": list(routing.URGENCY_ORDER)},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "rationale": {"type": "string"},
    }
    required = ["urgency", "confidence", "rationale"]
    if single:
        props["parent_message"] = {"type": "string"}
        required.append("parent_message")
    return {"name": "decide_urgency", "description": "Give the urgency for this child.",
            "input_schema": {"type": "object", "properties": props, "required": required}}


CRITIC_TOOL = {
    "name": "review_urgency", "description": "Review the proposed urgency.",
    "input_schema": {"type": "object", "properties": {
        "verdict": {"type": "string", "enum": ["agree", "raise"]},
        "urgency": {"type": "string", "enum": list(routing.URGENCY_ORDER)},
        "reason": {"type": "string"}}, "required": ["verdict", "urgency", "reason"]},
}


def valid_urgency(value: Any) -> Optional[str]:
    return value if value in routing.URGENCY_ORDER else None


def make_decide(deps: Deps):
    async def decide(state: dict[str, Any]) -> dict[str, Any]:
        rules = state.get("rule_result") or {}
        if routing.after_decide(state) == "communicator":
            return {"final": {"urgency": rules.get("floor_urgency"), "decided_by": "rules", "unverified": False}}
        return {}
    return decide


def make_reasoner(deps: Deps):
    single = deps.variant == routing.SINGLE
    tool = reasoner_tool(single)

    async def reasoner(state: dict[str, Any]) -> dict[str, Any]:
        rules = state.get("rule_result") or {}
        floor = rules.get("floor_urgency") if deps.has_ontology else None
        system = REASONER_SYSTEM
        if single:
            system += REASONER_SINGLE_SUFFIX.format(language="Vietnamese" if state.get("lang") == "vi" else "English")
        try:
            data = await asyncio.wait_for(deps.llm.ainvoke_with_tools(
                system=system, messages=[{"role": "user", "content": facts_text(state, deps)}],
                tools=[tool], max_tokens=REASONER_MAX_TOKENS + (250 if single else 0)), deps.timeouts["reasoner"])
            urgency = valid_urgency(data.get("urgency"))
            if urgency is None:
                raise ValueError(f"no valid urgency in {data!r}")
        except Exception as exc:  # noqa: BLE001 - fail safe, never silent
            logger.warning("reasoner failed: %s", exc)
            urgency = routing.apply_floor(FAIL_SAFE_URGENCY, floor)      # never below "urgent", never below the floor
            return {"reasoner": {"urgency": urgency, "confidence": "low", "rationale": "", "failed": True},
                    "final": {"urgency": urgency, "decided_by": "fail_safe", "unverified": True},
                    "llm_calls": 1, "_note": f"error: {type(exc).__name__}"}
        confidence = data.get("confidence") if data.get("confidence") in ("high", "medium", "low") else "low"
        final_urgency = routing.apply_floor(urgency, floor)
        out = {"reasoner": {"urgency": urgency, "confidence": confidence, "rationale": str(data.get("rationale", ""))[:600]},
               "final": {"urgency": final_urgency, "decided_by": "reasoner" if final_urgency == urgency else "floor",
                         "unverified": False},
               "llm_calls": 1}
        if single and data.get("parent_message"):
            out["response"] = {"parent_message": str(data["parent_message"])}
        return out
    return reasoner


def make_critic(deps: Deps):
    async def critic(state: dict[str, Any]) -> dict[str, Any]:
        reasoner = state.get("reasoner") or {}
        final = dict(state.get("final") or {})
        proposed = final.get("urgency")
        prompt = (facts_text(state, deps, with_rules=False)
                  + f"\n\nProposed urgency: {proposed}")
        try:
            data = await asyncio.wait_for(deps.llm.ainvoke_with_tools(
                system=CRITIC_SYSTEM, messages=[{"role": "user", "content": prompt}],
                tools=[CRITIC_TOOL], max_tokens=CRITIC_MAX_TOKENS), deps.timeouts["critic"])
            urgency = valid_urgency(data.get("urgency"))
            if urgency is None or data.get("verdict") not in ("agree", "raise"):
                raise ValueError(f"bad critic answer {data!r}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("critic failed: %s", exc)
            lifted = routing.apply_floor(proposed, UNVERIFIED_MINIMUM)
            final.update(urgency=lifted, unverified=True,
                         decided_by=final.get("decided_by", "reasoner") if lifted == proposed else "fail_safe")
            return {"critic": {"verdict": "failed", "urgency": proposed}, "final": final, "llm_calls": 1,
                    "_note": f"error: {type(exc).__name__}"}
        verdict = "raise" if data["verdict"] == "raise" and routing.rank(urgency) < routing.rank(proposed) else "agree"
        if verdict == "raise":
            final.update(urgency=urgency, decided_by="critic")
        return {"critic": {"verdict": verdict, "urgency": final.get("urgency"), "reason": str(data.get("reason", ""))[:400],
                           "reasoner_urgency": reasoner.get("urgency")},
                "final": final, "llm_calls": 1}
    return critic
