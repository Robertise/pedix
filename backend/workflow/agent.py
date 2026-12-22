"""
GraphAgent: the LangGraph pipelines behind the same two methods the API already calls
(`run` and `run_streaming` of PedixAgent), so routes and the eval harness need no change.

  PEDIX_PIPELINE=graph          A3  multi-agent + ontology
  PEDIX_PIPELINE=graph_no_onto  A2  multi-agent, no ontology
  PEDIX_PIPELINE=single_onto    A1  one reasoning agent that receives the ontology facts

What stays with the legacy agent: the confirmation / general-intro buttons and every question that is not
about a sick child (general health questions). Those are delegated, unchanged.

A clarification pauses the graph with `interrupt` (LangGraph checkpointer, in memory). The next message of the
same session resumes it, and the graph may pause again for another round. A reply may carry `answers` (what was
ticked on the card, as data) and `note` (what the parent typed) beside the readable `message`. If the process restarted in between, there is no paused run and the message is simply
processed from the stored history, so nothing is lost.
"""

from __future__ import annotations

import logging
import uuid
from collections import OrderedDict
from typing import Any, AsyncIterator, Optional

from agent.models import (
    AgentResponse,
    CarePathway,
    ChildProfile,
    ReasoningTrace,
    SSEEventType,
    SSEStageEvent,
    UrgencyLevel,
)
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from localization import resolve_locale

from common.age_utils import map_age_to_group

from . import routing
from .builder import build_graph
from .deps import Deps
from .interview import AGE
from .live_events import HEARTBEAT, live_detail, urgency_hint, with_heartbeat
from .nodes_intake import asked_text

logger = logging.getLogger(__name__)

# node name -> UI stage name; nodes without an entry are shown under their own name
NODE_LABELS = {"safety_gate": "Safety gate", "intake": "Intake", "interview": "Interview", "ask_parent": "Clarification",
               "triage_rules": "Triage rules", "evidence": "Evidence", "med_safety": "Medication safety",
               "decide": "Decision", "reasoner": "Clinical reasoner", "critic": "Critic",
               "communicator": "Communicator"}
MAX_REMEMBERED_SESSIONS = 2000


class GraphAgent:
    CONFIRM_GENERAL_PREFIX = "[CONFIRM_GENERAL]"
    CONFIRM_TRIAGE_PREFIX = "[CONFIRM_TRIAGE]"
    accepts_card_answers = True          # the routes pass `answers` and `note` only to an agent that has this

    def __init__(self, *, legacy, deps: Deps, graph=None, checkpointer=None) -> None:
        self.legacy = legacy
        self.deps = deps
        self.checkpointer = checkpointer or MemorySaver()
        self.graph = graph or build_graph(deps.variant, deps=deps, checkpointer=self.checkpointer)
        self._pending: dict[str, str] = {}            # session_id -> thread id of a paused run
        self._asked: OrderedDict[str, list[str]] = OrderedDict()   # session_id -> questions already asked
        self.CONFIRM_GENERAL_PREFIX = getattr(legacy, "CONFIRM_GENERAL_PREFIX", self.CONFIRM_GENERAL_PREFIX)
        self.CONFIRM_TRIAGE_PREFIX = getattr(legacy, "CONFIRM_TRIAGE_PREFIX", self.CONFIRM_TRIAGE_PREFIX)
        self.GENERAL_INTRO_PREFIX = getattr(legacy, "GENERAL_INTRO_PREFIX", "[GENERAL_INTRO]")

    # The harness and the routes swap the stores on the agent: keep the legacy agent (used for delegation) in step.
    @property
    def session_store(self):
        return self.legacy.session_store

    @session_store.setter
    def session_store(self, value) -> None:
        self.legacy.session_store = value

    @property
    def analytics_store(self):
        return self.legacy.analytics_store

    @analytics_store.setter
    def analytics_store(self, value) -> None:
        self.legacy.analytics_store = value

    @property
    def safety_screen(self):
        return self.deps.safety

    # ---- public API (same as PedixAgent) ---------------------------------------------------------------

    async def run(self, message: str, session_id: str, child_profile: Optional[ChildProfile] = None,
                  user_id: Optional[str] = None, lang: Optional[str] = None,
                  answers: Optional[list[dict[str, Any]]] = None, note: Optional[str] = None) -> AgentResponse:
        result: Optional[AgentResponse] = None
        async for kind, payload in self._execute(message, session_id, child_profile, user_id, lang, answers, note):
            if kind == "delegate":
                result = await self.legacy.run(payload, session_id, child_profile, user_id, lang)
            elif kind == "result":
                result = payload
        assert result is not None
        return result

    async def run_streaming(self, message: str, session_id: str, child_profile: Optional[ChildProfile] = None,
                            user_id: Optional[str] = None, lang: Optional[str] = None,
                            answers: Optional[list[dict[str, Any]]] = None,
                            note: Optional[str] = None) -> AsyncIterator[SSEStageEvent]:
        """One "running" event when a node starts, one "done" event with its result when it ends, then the answer."""
        events = self._stream_events(message, session_id, child_profile, user_id, lang, answers, note)
        try:
            async for event in with_heartbeat(events):
                yield SSEStageEvent(event=SSEEventType.HEARTBEAT) if event is HEARTBEAT else event
            yield SSEStageEvent(event=SSEEventType.DONE)
        except Exception as exc:  # noqa: BLE001 - the stream must end with an error event, not a broken connection
            logger.exception("graph stream failed")
            yield SSEStageEvent(event=SSEEventType.ERROR, message=f"{type(exc).__name__}: {exc}")

    async def _stream_events(self, message, session_id, child_profile, user_id, lang, answers=None,
                             note=None) -> AsyncIterator[SSEStageEvent]:
        async for kind, payload in self._execute(message, session_id, child_profile, user_id, lang, answers, note):
            if kind == "start":
                yield SSEStageEvent(event=SSEEventType.STAGE_UPDATE, stage=payload, status="running",
                                    message=NODE_LABELS.get(payload, payload))
            elif kind == "node":
                name, update = payload
                entry = (update.get("trace") or [{}])[-1]
                data = {k: entry[k] for k in ("kind", "note", "llm_calls") if k in entry}
                detail = live_detail(name, update)
                if detail:
                    data["detail"] = detail
                urgency = urgency_hint(name, update)
                if urgency:
                    data["urgency"] = urgency
                yield SSEStageEvent(event=SSEEventType.STAGE_UPDATE, stage=name, status="done", data=data,
                                    latency_ms=int(entry.get("ms", 0)), message=NODE_LABELS.get(name, name))
            elif kind == "asking":
                # The run pauses here, so this node never reports "done" by itself: say what it is waiting for.
                yield SSEStageEvent(event=SSEEventType.STAGE_UPDATE, stage="ask_parent", status="done",
                                    data={"kind": "deterministic", "detail": {"questions": payload}},
                                    message=NODE_LABELS["ask_parent"])
            elif kind == "delegate":
                async for event in self.legacy.run_streaming(payload, session_id, child_profile, user_id, lang):
                    if event.event != SSEEventType.DONE:          # run_streaming sends the only DONE
                        yield event
            elif kind == "result":
                yield SSEStageEvent(event=SSEEventType.FINAL_RESPONSE, data=payload.model_dump(mode="json"))

    # ---- execution -------------------------------------------------------------------------------------

    async def _execute(self, message, session_id, child_profile, user_id, lang, answers=None, note=None):
        locale = resolve_locale(lang, message)
        if message.startswith((self.CONFIRM_GENERAL_PREFIX, self.GENERAL_INTRO_PREFIX)):
            yield "delegate", message
            return
        if message.startswith(self.CONFIRM_TRIAGE_PREFIX):
            message = message[len(self.CONFIRM_TRIAGE_PREFIX):].strip()

        thread = self._pending.pop(session_id, None)
        if thread is not None:
            config = {"configurable": {"thread_id": thread}}
            graph_input: Any = Command(resume={"text": message, "answers": answers, "note": note})
        else:
            thread = f"{session_id}:{uuid.uuid4().hex[:8]}"
            config = {"configurable": {"thread_id": thread}}
            session = await self.session_store.get_session(session_id)
            history = [{"role": m.role, "content": m.content} for m in session.messages]
            user_text = "\n".join([m["content"] for m in history if m["role"] == "user"] + [message])
            graph_input = {"message": message, "history": history, "user_text": user_text, "lang": locale.lang,
                           "profile_dob": child_profile.dob if child_profile else None, "turn": 1,
                           "variant": self.deps.variant}
            if session_id in self._asked:                 # a later message only leads to questions about new things
                graph_input["interview"] = {"asked": self._asked[session_id]}

        interrupted = None
        # "tasks" announces a node when it starts, "updates" gives its result when it ends
        async for mode, chunk in self.graph.astream(graph_input, config, stream_mode=["tasks", "updates"]):
            if mode == "tasks":
                if "triggers" in chunk:                           # start entries have triggers, end entries a result
                    yield "start", chunk["name"]
                continue
            for name, update in chunk.items():
                if name == "__interrupt__":
                    interrupted = update[0].value if update else {}
                    yield "asking", len(interrupted.get("questions") or [])
                elif isinstance(update, dict):
                    yield "node", (name, update)
        values = (await self.graph.aget_state(config)).values

        if interrupted is not None:
            self._pending[session_id] = thread
            yield "result", await self._clarification_response(message, session_id, interrupted, values, locale)
            return
        await self._forget(thread)
        self._remember_asked(session_id, values)
        if values.get("delegate"):
            yield "delegate", message
            return
        yield "result", await self._answer_response(message, session_id, user_id, values, locale)

    def _remember_asked(self, session_id: str, values: dict[str, Any]) -> None:
        asked = [k for k in (values.get("interview") or {}).get("asked") or [] if k != AGE]
        if asked:
            self._asked[session_id] = asked
            self._asked.move_to_end(session_id)
            while len(self._asked) > MAX_REMEMBERED_SESSIONS:
                self._asked.popitem(last=False)

    async def _forget(self, thread: str) -> None:
        try:
            await self.checkpointer.adelete_thread(thread)
        except Exception:  # noqa: BLE001 - freeing memory is best effort
            logger.debug("could not delete checkpoint thread %s", thread)

    # ---- response assembly -----------------------------------------------------------------------------

    def _trace(self, values: dict[str, Any]) -> ReasoningTrace:
        rules = values.get("rule_result") or {}
        final = values.get("final") or {}
        nodes = list(values.get("trace") or [])
        graph = {
            "variant": self.deps.variant,
            "nodes": nodes,
            "total_ms": round(sum(n.get("ms", 0) for n in nodes), 1),
            "llm_calls": sum(n.get("llm_calls", 0) for n in nodes),
            "rules": {k: rules.get(k) for k in ("fired", "classifications", "floor_urgency", "emergency_signs",
                                                 "ontology_version", "ontology_fingerprint") if k in rules},
            "findings": values.get("findings") or {},
            "interview": values.get("interview"),
            "final": final,
            "reasoner": values.get("reasoner"), "critic": values.get("critic"),
            "med_alerts": values.get("med_alerts") or [],
        }
        safety = values.get("safety") or {}
        stage0 = {"checked": True, "red_flag_detected": bool(safety.get("triggered")),      # same keys as the legacy Stage 0
                  "triggered_pattern": safety.get("pattern"), "age_days_resolved": values.get("age_days")}
        return ReasoningTrace(stage0=stage0, content_check=values.get("content_check"),
                              stage1={"age_days": values.get("age_days"), "summary_en": values.get("symptom_summary_en")},
                              iterations=1, graph=graph)

    async def _clarification_response(self, message, session_id, payload, values, locale) -> AgentResponse:
        questions = list(payload.get("questions") or [locale.t("clarify_default_question")])
        text = "\n\n".join([payload.get("intro", ""), "\n".join(f"- {q}" for q in questions)]).strip()
        await self.session_store.append_message(session_id, "user", message)
        await self.session_store.append_message(session_id, "assistant", asked_text(
            payload, values.get("clarification_items") or []))
        return AgentResponse(type="clarification", clarification_questions=questions,
                             clarification_options=list(payload.get("options") or []),
                             clarification_items=list(values.get("clarification_items") or []) or None,
                             parent_message=text, reasoning_trace=self._trace(values), session_id=session_id)

    async def _answer_response(self, message, session_id, user_id, values, locale) -> AgentResponse:
        resp = values.get("response") or {}
        trace = self._trace(values)
        text = resp.get("parent_message", "")
        rtype = resp.get("type", "recommendation")
        await self.session_store.append_message(session_id, "user", message)
        await self.session_store.append_message(session_id, "assistant", text)
        final = values.get("final") or {}
        age = values.get("age_days")
        await self.analytics_store.log_query(
            session_id=session_id, user_id=user_id,
            urgency_level=final.get("urgency") or ("n/a" if rtype == "greeting" else "emergency"),
            age_group=map_age_to_group(age).value if age is not None else None, iterations=1,
            intent_type={"greeting": "greeting", "emergency": "emergency"}.get(rtype),
            symptoms=message[:500])
        if rtype == "greeting":
            return AgentResponse(type="greeting", parent_message=text, reasoning_trace=trace, session_id=session_id)
        urgency = UrgencyLevel(final["urgency"]) if final.get("urgency") in routing.URGENCY_ORDER else None
        pathway = CarePathway(**resp["care_pathway"]) if resp.get("care_pathway") else None
        return AgentResponse(type=rtype, urgency_level=urgency, care_pathway=pathway, parent_message=text,
                             pre_visit_checklist=resp.get("pre_visit_checklist") or None,
                             warning_signs=resp.get("warning_signs") or None,
                             cited_sources=resp.get("cited_sources") or None,
                             reasoning_trace=trace, session_id=session_id)
