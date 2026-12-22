"""The live reasoning trace: what the browser receives WHILE the graph is running (no Bedrock, no Qdrant, no network)."""

import asyncio

import pytest
from agent.models import SSEEventType
from workflow import live_events
from workflow.live_events import HEARTBEAT, live_detail, urgency_hint, with_heartbeat

from .test_graph_agent import FEVER_YOUNG, MILD, ScriptedLLM, critic, intake_ok, make_agent, reasoner, stack  # noqa: F401

UPDATE, FINAL, DONE = SSEEventType.STAGE_UPDATE, SSEEventType.FINAL_RESPONSE, SSEEventType.DONE


def full_llm(urgency="soon", verdict="agree", critic_urgency="soon"):
    return ScriptedLLM(record_intake=intake_ok(findings=[{"id": "PO:fd_cough", "state": "present"}]),
                       decide_urgency=reasoner(urgency), review_urgency=critic(verdict, critic_urgency))


def collect(agent, message, sid="live", lang=None):
    async def go():
        return [e async for e in agent.run_streaming(message, sid, lang=lang)]
    return asyncio.run(go())


def result_of(events, stage):
    return next(e for e in events if e.stage == stage and e.status == "done")


# ---- order and timing ----------------------------------------------------------------------------------------

def test_every_node_announces_its_start_before_its_result(stack):  # noqa: F811
    events = [e for e in collect(make_agent(stack, full_llm())[0], MILD) if e.event == UPDATE]
    finished = [e.stage for e in events if e.status == "done"]
    assert {"safety_gate", "intake", "interview", "triage_rules", "evidence", "med_safety", "decide", "reasoner", "critic",
            "communicator"} == set(finished)
    for stage in finished:
        states = [e.status for e in events if e.stage == stage]
        assert states == ["running", "done"], stage


def test_results_arrive_while_a_later_agent_is_still_working(stack):  # noqa: F811
    """The point of the feature: hold the Reasoner's model call open and check what has already been sent."""
    agent, _ = make_agent(stack, full_llm())
    gate = asyncio.Event()
    answer = agent.deps.llm.ainvoke_with_tools

    async def slow(system, messages, tools, max_tokens):
        if tools[0]["name"] == "decide_urgency":
            await gate.wait()
        return await answer(system, messages, tools, max_tokens)
    agent.deps.llm.ainvoke_with_tools = slow

    async def go():
        before, after = [], []
        async for e in agent.run_streaming(MILD, "live"):
            (after if gate.is_set() else before).append(e)
            if e.stage == "reasoner" and e.status == "running":
                gate.set()
        return before, after
    before, after = asyncio.run(asyncio.wait_for(go(), 10))
    assert {e.stage for e in before if e.status == "done"} >= {"safety_gate", "intake", "triage_rules", "evidence", "decide"}
    assert not any(e.event == FINAL for e in before)
    assert [e.event for e in after][-2:] == [FINAL, DONE]


# ---- content of the results ----------------------------------------------------------------------------------

def test_each_result_carries_what_the_agent_found(stack):  # noqa: F811
    events = collect(make_agent(stack, full_llm())[0], MILD)
    detail = {e.stage: e.data["detail"] for e in events if e.event == UPDATE and e.status == "done"}
    assert detail["safety_gate"] == {"red_flag": False}
    assert detail["intake"]["age_days"] and "PO:fd_cough" in detail["intake"]["present"]
    assert detail["evidence"] == {"passages": 2, "sources": ["WHO"]}
    assert detail["med_safety"] == {"cautions": 0}
    assert detail["reasoner"] == {"confidence": "high", "failed": False}
    assert detail["critic"] == {"verdict": "agree"}


def test_the_reasoners_level_is_not_announced_before_the_critic_has_checked_it(stack):  # noqa: F811
    events = collect(make_agent(stack, full_llm("self_care", "raise", "urgent"))[0], MILD)
    assert "self_care" not in result_of(events, "reasoner").model_dump_json()
    assert result_of(events, "critic").data["urgency"] == "urgent"


def test_a_reassuring_rule_floor_is_not_announced_early():
    calm, serious = ({"rule_result": {"fired": [], "floor_urgency": f}} for f in ("self_care", "soon"))
    assert live_detail("triage_rules", calm)["floor"] is None and urgency_hint("triage_rules", calm) is None
    assert live_detail("triage_rules", serious)["floor"] == "soon" == urgency_hint("triage_rules", serious)


def test_a_conclusive_rule_is_announced_at_once(stack):  # noqa: F811
    events = collect(make_agent(stack, ScriptedLLM(record_intake=intake_ok()))[0], FEVER_YOUNG)
    rules = result_of(events, "triage_rules").data
    assert rules["detail"]["fired"] >= 1 and rules["urgency"] == rules["detail"]["floor"]
    assert result_of(events, "decide").data["detail"] == {"conclusive": True}


def test_a_pause_for_questions_is_reported_and_the_reply_continues_the_trace(stack):  # noqa: F811
    agent, _ = make_agent(stack, full_llm(), questions=True)

    async def go():
        first = [e async for e in agent.run_streaming("My child has a cough.", "live")]
        second = [e async for e in agent.run_streaming("3 years old", "live")]
        return first, second
    first, second = asyncio.run(go())
    assert result_of(first, "ask_parent").data["detail"]["questions"] >= 1
    assert first[-2].event == FINAL and first[-2].data["type"] == "clarification"
    assert [e.stage for e in second if e.status == "done" and e.event == UPDATE][:2] == ["ask_parent", "intake"]


def test_a_delegated_question_streams_the_other_handlers_steps_and_ends_once(stack):  # noqa: F811
    agent, legacy = make_agent(stack, ScriptedLLM(record_intake=intake_ok(intent="general", about_this_child=False)))
    events = collect(agent, "What is a normal temperature for a 3-year-old child?")
    assert legacy.delegated and "intent" in [e.stage for e in events]
    assert [e.event for e in events].count(DONE) == 1 and events[-1].event == DONE
    assert events[-2].event == FINAL and events[-2].data["type"] == "general"


def test_run_and_run_streaming_give_the_same_answer(stack):  # noqa: F811
    streamed = collect(make_agent(stack, full_llm())[0], MILD)[-2].data
    plain = asyncio.run(make_agent(stack, full_llm())[0].run(MILD, "live")).model_dump(mode="json")
    for answer in (streamed, plain):
        answer.pop("reasoning_trace")          # holds timings
    assert streamed == plain


def test_the_interview_reports_its_round_and_why_it_stopped():
    update = {"interview": {"round": 2, "count": 0, "total": 5, "stop": "enough", "asked": ["PO:fd_fever"]}}
    assert live_detail("interview", update) == {"round": 2, "questions": 0, "stop": "enough"}


def test_an_unknown_node_is_shown_without_a_result_line():
    assert live_detail("some_new_node", {"x": 1}) is None
    assert urgency_hint("reasoner", {"final": {"urgency": "self_care"}}) is None


# ---- keep-alive ----------------------------------------------------------------------------------------------

def test_heartbeats_fill_the_silence_and_keep_the_order():
    async def source():
        yield 1
        await asyncio.sleep(0.12)
        yield 2

    async def go():
        return [x async for x in with_heartbeat(source(), seconds=0.03)]
    items = asyncio.run(go())
    assert [x for x in items if x is not HEARTBEAT] == [1, 2]
    assert items[0] == 1 and items[-1] == 2 and items.count(HEARTBEAT) >= 2


def test_heartbeat_passes_errors_on():
    async def source():
        yield 1
        raise RuntimeError("x")

    async def go():
        return [x async for x in with_heartbeat(source())]
    with pytest.raises(RuntimeError):
        asyncio.run(go())


def test_the_work_stops_when_the_client_goes_away():
    state = []

    async def source():
        try:
            yield 1
            await asyncio.sleep(30)
        finally:
            state.append("stopped")

    async def go():
        stream = with_heartbeat(source())
        await stream.__anext__()
        await asyncio.sleep(0)
        await stream.aclose()
    asyncio.run(asyncio.wait_for(go(), 5))
    assert state == ["stopped"]


def test_heartbeat_is_well_below_the_proxy_limit():
    assert live_events.HEARTBEAT_SECONDS <= 10
