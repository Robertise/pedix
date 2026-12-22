"""
The three nodes that run in parallel after Intake (task T3.3): rules, evidence, medication cautions.

Every one has its own timeout and a safe fallback: a slow retriever must never delay or block the rules,
and a failing node leaves its part of the state empty instead of failing the whole answer. The nodes write
different state keys, so LangGraph merges their updates without a reducer except for `trace`.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from common.age_utils import map_age_to_group

from .deps import Deps
from .interview import STAND_IN_AGE_DAYS

logger = logging.getLogger(__name__)

SNIPPET_CHARS = 700


def with_timeout(fn, seconds: float, fallback: dict[str, Any]):
    """Wrap a node: on timeout or error return `fallback` plus a note for the trace (never raises)."""
    async def run(state: dict[str, Any]) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(fn(state), timeout=seconds)
        except asyncio.TimeoutError:
            logger.warning("node timed out after %.1fs", seconds)
            return {**fallback, "_note": "timeout"}
        except Exception as exc:  # noqa: BLE001
            logger.warning("node failed: %s", exc)
            return {**fallback, "_note": f"error: {type(exc).__name__}"}
    return run


def make_triage_rules(deps: Deps):
    async def triage_rules(state: dict[str, Any]) -> dict[str, Any]:
        age = state.get("age_days")
        if age is None:
            # The rules need an age, but an emergency sign is an emergency at any age (as in the safety screen).
            a = deps.engine.assess(STAND_IN_AGE_DAYS, state.get("findings") or {}, state.get("measurements") or {},
                                   with_questions=False)
            return {"rule_result": {"fired": [], "classification": None, "age_missing": True,
                                    "floor_urgency": "emergency" if a.emergency_signs else None,
                                    "emergency_signs": list(a.emergency_signs)},
                    "_note": "age unknown"}
        a = deps.engine.assess(age, state.get("findings") or {}, state.get("measurements") or {}, with_questions=False)
        return {"rule_result": {
            "fired": [f.rule for f in a.fired_rules],
            "classifications": list(a.classifications),
            "classification": a.classifications[0] if a.classifications else None,
            "floor_urgency": a.urgency,
            "urgency_if_unmentioned_absent": a.urgency_if_unmentioned_absent,
            "emergency_signs": list(a.emergency_signs),
            "general_danger_sign": a.general_danger_sign,
            "matched": sorted({m for f in a.fired_rules for m in f.matched}),
            "conflicts": len(a.conflicts),
            "sources": [list(s) for s in a.sources],
            "ontology_version": a.ontology_version,
            "ontology_fingerprint": a.ontology_fingerprint,
        }}
    return with_timeout(triage_rules, deps.timeouts["triage_rules"],
                        {"rule_result": {"fired": [], "classification": None, "floor_urgency": None}})


def compact_chunk(chunk: dict[str, Any]) -> dict[str, Any]:
    return {"chunk_id": chunk.get("chunk_id"), "source_authority": chunk.get("source_authority", "Unknown"),
            "text": (chunk.get("text") or "")[:SNIPPET_CHARS], "matched_concepts": chunk.get("matched_concepts", [])}


def make_evidence(deps: Deps):
    async def evidence(state: dict[str, Any]) -> dict[str, Any]:
        age = state.get("age_days")
        if age is None or deps.retrieve is None:
            return {"evidence": [], "_note": "skipped"}
        query = state.get("symptom_summary_en") or state.get("message", "")
        chunks = await deps.retrieve(query, state.get("lang", "en"), age)
        return {"evidence": [compact_chunk(c) for c in chunks]}
    return with_timeout(evidence, deps.timeouts["evidence"], {"evidence": []})


def make_med_safety(deps: Deps):
    async def med_safety(state: dict[str, Any]) -> dict[str, Any]:
        age = state.get("age_days")
        meds = state.get("medications") or []
        if age is None or not meds or not deps.has_ontology:
            return {"med_alerts": []}
        present = [c for c, s in (state.get("findings") or {}).items() if s == "present"]
        alerts = []
        for med in meds:
            reasons = deps.onto.medication_cautions(med, age, present)
            if reasons:
                alerts.append({"medication": med, "label": deps.onto.label(med, state.get("lang", "en")
                                                                          if state.get("lang") in ("en", "vi") else "en"),
                               "reasons": reasons})
        return {"med_alerts": alerts}
    return with_timeout(med_safety, deps.timeouts["med_safety"], {"med_alerts": []})


def age_group_of(age_days: int):
    return map_age_to_group(age_days)
