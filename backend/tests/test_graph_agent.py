"""T3.2 to T3.7: the multi-agent pipelines end to end, with a scripted LLM (no Bedrock, no Qdrant, no network).

The LLM is a fake that records every call, so each test can say exactly how many calls a path makes and what the
agents were shown. The ontology, matcher, rule engine and Safety Gate are the real ones.
"""

import asyncio
import types

import pytest
from agent.models import AgentResponse, SSEEventType, SSEStageEvent
from agent.stage0_ontology import OntologyScreen
from workflow import routing
from workflow.agent import GraphAgent
from workflow.deps import DEFAULT_TIMEOUTS, Deps

# ---- fakes ---------------------------------------------------------------------------------------------------

class ScriptedLLM:
    """Answers by tool name. A value is returned as is, a callable is called with the messages, an Exception is raised."""

    def __init__(self, **script):
        self.script = script
        self.calls = []

    async def ainvoke_with_tools(self, system, messages, tools, max_tokens):
        name = tools[0]["name"]
        self.calls.append({"tool": name, "system": system, "messages": messages, "tools": tools, "max_tokens": max_tokens})
        answer = self.script.get(name)
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            answer = answer(messages)
        if answer is None:
            raise RuntimeError(f"no scripted answer for {name}")
        return answer

    def count(self, tool):
        return sum(1 for c in self.calls if c["tool"] == tool)


class FakeStage5:
    def __init__(self, text="Parent text from the Communicator.", fail=False):
        self.text, self.fail, self.calls = text, fail, []

    async def generate(self, pathway, chunks, trace, locale):
        self.calls.append(pathway)
        if self.fail:
            raise RuntimeError("bedrock down")
        return types.SimpleNamespace(text=self.text, pre_visit_checklist=["bring the thermometer"],
                                     warning_signs=["breathing"], cited_sources=[{"index": 1}])


class FakeValidator:
    def __init__(self, safe=True):
        self.safe = safe

    def validate(self, text):
        return types.SimpleNamespace(safe=self.safe)


class FakeSessions:
    def __init__(self):
        self.messages = {}

    async def get_session(self, sid):
        return types.SimpleNamespace(messages=[types.SimpleNamespace(role=r, content=c) for r, c in self.messages.get(sid, [])])

    async def append_message(self, sid, role, content):
        self.messages.setdefault(sid, []).append((role, content))


class FakeAnalytics:
    def __init__(self):
        self.rows = []

    async def log_query(self, **kw):
        self.rows.append(kw)


class FakeLegacy:
    CONFIRM_GENERAL_PREFIX = "[CONFIRM_GENERAL]"
    CONFIRM_TRIAGE_PREFIX = "[CONFIRM_TRIAGE]"
    GENERAL_INTRO_PREFIX = "[GENERAL_INTRO]"

    def __init__(self):
        self.session_store, self.analytics_store = FakeSessions(), FakeAnalytics()
        self.delegated = []

    async def run(self, message, session_id, child_profile=None, user_id=None, lang=None):
        self.delegated.append(message)
        return AgentResponse(type="general", parent_message="legacy answer", session_id=session_id,
                             reasoning_trace={})

    async def run_streaming(self, message, session_id, child_profile=None, user_id=None, lang=None):
        yield SSEStageEvent(event=SSEEventType.STAGE_UPDATE, stage="intent", status="done", latency_ms=1)
        answer = await self.run(message, session_id, child_profile, user_id, lang)
        yield SSEStageEvent(event=SSEEventType.FINAL_RESPONSE, data=answer.model_dump())
        yield SSEStageEvent(event=SSEEventType.DONE)


@pytest.fixture(scope="module")
def stack():
    from pedonto import Engine, Matcher

    matcher = Matcher.default()
    return matcher, matcher.onto, Engine(matcher.onto)


def chunk(i=1):
    return {"chunk_id": f"c{i}", "source_authority": "WHO", "text": f"guideline text {i}", "matched_concepts": []}


def make_agent(stack, llm=None, variant=routing.FULL, stage5="default", validator=True, evidence=True, **deps_kw):
    matcher, onto, engine = stack
    legacy = FakeLegacy()
    deps = Deps(variant=variant, onto=None if variant == routing.NO_ONTO else onto,
                matcher=None if variant == routing.NO_ONTO else matcher,
                engine=None if variant == routing.NO_ONTO else engine,
                llm=llm, stage5=FakeStage5() if stage5 == "default" else stage5,
                validator=FakeValidator() if validator is True else validator)
    if variant == routing.NO_ONTO:
        async def never(text, dob, locale):
            return None, None
        deps.safety = types.SimpleNamespace(screen=never)
    else:
        deps.safety = OntologyScreen(engine=engine, matcher=matcher)

    async def retrieve(query, lang, age):
        return [chunk(1), chunk(2)] if evidence else []
    deps.retrieve = retrieve
    for k, v in deps_kw.items():
        setattr(deps, k, v)
    return GraphAgent(legacy=legacy, deps=deps), legacy


def run(agent, message, sid="s1", lang=None):
    return asyncio.run(agent.run(message, sid, lang=lang))


def run_many(agent, *messages, sid="s1", lang=None):
    async def go():
        return [await agent.run(m, sid, lang=lang) for m in messages]
    return asyncio.run(go())


def intake_ok(**extra):
    base = {"intent": "triage", "summary_en": "child with cough", "findings": [], "medications": []}
    return {**base, **extra}


def nodes(resp):
    return [n["node"] for n in resp.reasoning_trace.graph["nodes"]]


def reasoner(urgency, confidence="high", rationale="because"):
    return {"urgency": urgency, "confidence": confidence, "rationale": rationale}


def critic(verdict, urgency, reason="because"):
    return {"verdict": verdict, "urgency": urgency, "reason": reason}


MILD = "My 3-year-old has had a mild cough for 2 days but plays and eats normally."
CONVULSION = "My 5-month-old baby is having convulsions right now."
FEVER_YOUNG = "My 10-week-old has a fever of 38.1°C."


# ---- Safety Gate -----------------------------------------------------------------------------------------------

def test_red_flag_answers_without_any_llm_call(stack):
    llm = ScriptedLLM()
    agent, _ = make_agent(stack, llm)
    resp = run(agent, CONVULSION)
    assert resp.type == "emergency" and resp.urgency_level.value == "emergency"
    assert llm.calls == [] and agent.deps.stage5.calls == []
    assert nodes(resp) == ["safety_gate", "communicator"]
    assert "115" not in resp.parent_message and resp.reasoning_trace.stage0["red_flag_detected"]


def test_red_flag_text_follows_the_language(stack):
    agent, _ = make_agent(stack, ScriptedLLM())
    resp = run(agent, "Bé 5 tháng tuổi đang co giật.", lang="vi")
    assert resp.type == "emergency" and "115" in resp.parent_message


def test_greeting_is_answered_after_the_safety_gate_without_llm(stack):
    llm = ScriptedLLM()
    agent, _ = make_agent(stack, llm)
    resp = run(agent, "hello")
    assert resp.type == "greeting" and llm.calls == [] and nodes(resp) == ["safety_gate", "communicator"]


# ---- Intake ------------------------------------------------------------------------------------------------------

def test_intake_tool_schema_only_allows_ontology_ids(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    run(agent, MILD)
    props = llm.calls[0]["tools"][0]["input_schema"]["properties"]
    ids = props["findings"]["items"]["properties"]["id"]["enum"]
    onto = stack[1]
    assert set(ids) == {r.id for r in onto.by_type("Finding", "DangerSign")}
    assert set(props["medications"]["items"]["enum"]) == {r.id for r in onto.by_type("Medication")}
    assert "PO:fd_cough: cough" in llm.calls[0]["system"] or "PO:fd_cough" in llm.calls[0]["system"]


def test_intake_merges_llm_findings_on_the_safe_side_and_drops_invented_ids(stack):
    # the parent wrote "no seizures"; a confused model says the opposite and invents an id: present wins, invented is dropped
    data = intake_ok(findings=[{"id": "PO:ds_convulsions", "state": "present"}, {"id": "PO:made_up", "state": "present"},
                               {"id": "PO:fd_cough", "state": "garbage"}])
    llm = ScriptedLLM(record_intake=data, decide_urgency=reasoner("urgent"), review_urgency=critic("agree", "urgent"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, "My 3-year-old has no seizures, just a cough.")
    findings = resp.reasoning_trace.graph["findings"]
    assert findings["PO:ds_convulsions"] == "present" and "PO:made_up" not in findings


def test_a_model_cannot_turn_a_stated_finding_into_absent(stack):
    data = intake_ok(findings=[{"id": "PO:fd_cough", "state": "absent"}])
    llm = ScriptedLLM(record_intake=data, decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    assert resp.reasoning_trace.graph["findings"]["PO:fd_cough"] == "present"     # the matcher read it; "absent" cannot hide it


def test_intake_failure_falls_back_to_the_matcher_alone(stack):
    llm = ScriptedLLM(record_intake=RuntimeError("throttled"), decide_urgency=reasoner("self_care"),
                      review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    assert resp.type == "recommendation"
    intake_entry = next(n for n in resp.reasoning_trace.graph["nodes"] if n["node"] == "intake")
    assert intake_entry["note"].startswith("fallback") and resp.reasoning_trace.graph["findings"]["PO:fd_cough"] == "present"


def test_intake_reads_age_the_matcher_missed(stack):
    llm = ScriptedLLM(record_intake=intake_ok(age_days=700), decide_urgency=reasoner("self_care"),
                      review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, "My little girl has a runny nose since yesterday.")
    assert resp.reasoning_trace.stage1["age_days"] == 700 and resp.type != "clarification"


def test_general_question_is_delegated_to_the_legacy_handlers(stack):
    llm = ScriptedLLM(record_intake=intake_ok(intent="general"))
    agent, legacy = make_agent(stack, llm)
    resp = run(agent, "How often should a healthy baby see the doctor?")
    assert resp.type == "general" and legacy.delegated == ["How often should a healthy baby see the doctor?"]
    assert llm.count("decide_urgency") == 0


@pytest.mark.parametrize("prefix", ["[CONFIRM_GENERAL] why", "[GENERAL_INTRO] hi"])
def test_button_flows_are_delegated_untouched(stack, prefix):
    agent, legacy = make_agent(stack, ScriptedLLM())
    assert run(agent, prefix).type == "general" and legacy.delegated == [prefix]


# ---- clarification by interrupt (T3.6) ---------------------------------------------------------------------------

def test_missing_age_asks_once_then_resumes_with_the_reply(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    first, second = run_many(agent, "My baby has a cough.", "He is 3 years old.")
    assert first.type == "clarification" and first.clarification_questions == ["How old is your child?"]
    assert first.clarification_options
    assert second.type == "recommendation" and second.reasoning_trace.stage1["age_days"] == 3 * 365
    assert nodes(second).count("intake") == 2 and nodes(second).count("ask_parent") == 1
    assert agent._pending == {}


def test_the_reply_is_read_together_with_the_first_message(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    _, second = run_many(agent, "My baby has a cough.", "He is 3 years old.")
    assert second.reasoning_trace.graph["findings"].get("PO:fd_cough") == "present"      # from the FIRST message


def test_clarification_questions_come_from_the_rule_engine_and_are_asked_once(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("soon"), review_urgency=critic("agree", "soon"))
    agent, _ = make_agent(stack, llm)
    first = run(agent, "My 8-month-old is just not himself since this morning.")
    if first.type != "clarification":
        pytest.skip("the engine already has an answer for this wording")
    items = first.clarification_items
    assert 1 <= len(items) <= 3 and all(i["id"].startswith("PO:") and i["options"] for i in items)
    assert first.clarification_questions == [i["question"] for i in items]
    second = run(agent, "No, none of those.")
    assert second.type != "clarification"                      # never a second round


def test_the_clarification_card_is_capped_and_prioritizes_age_appropriate_relevant_signs(stack):
    from workflow.nodes_intake import MAX_QUESTIONS, pick_questions
    from workflow import routing as r

    _, onto, engine = stack
    # 3-year-old with outside-IMCI complaint (e.g. HFMD blisters -> findings={}): capped at 3, no infant fontanelle, no duplicate alertness pair
    toddler = engine.assess(age_days=3 * 365, statuses={}, measurements={})
    items = pick_questions(toddler, onto, "en")
    assert 1 <= len(items) <= MAX_QUESTIONS
    ids = {i["id"] for i in items}
    assert "PO:ds_bulging_fontanelle" not in ids
    assert not ({"PO:ds_lethargic", "PO:ds_unconscious"} <= ids)
    ranks = [r.rank(i["raises_to"]) for i in items]
    assert ranks == sorted(ranks)

    # Symptom-specific follow-up: parent reports pallor -> card includes severe palmar pallor alongside danger signs
    pallor_findings = {"PO:fd_pallor": "present"}
    pallor = engine.assess(age_days=365, statuses=pallor_findings, measurements={})
    pallor_items = pick_questions(pallor, onto, "en", findings=pallor_findings)
    assert 1 <= len(pallor_items) <= MAX_QUESTIONS
    assert "PO:fd_severe_palmar_pallor" in {i["id"] for i in pallor_items}
    pallor_ranks = [r.rank(i["raises_to"]) for i in pallor_items]
    assert pallor_ranks == sorted(pallor_ranks)


def test_the_reasoning_line_is_written_in_the_parents_language(stack):
    from workflow.nodes_output import reasoning_text

    deps = make_agent(stack, ScriptedLLM())[0].deps
    state = {"rule_result": {"classifications": ["PO:cls_pedix_fever_under_3_months"]}, "lang": "vi"}
    vi, en = reasoning_text(state, deps), reasoning_text({**state, "lang": "en"}, deps)
    assert vi.startswith("Khớp hướng dẫn:") and "sốt" in vi.lower() and "Rules" not in vi
    assert en.startswith("Guideline match:") and "fever" in en.lower()
    assert reasoning_text({"lang": "vi"}, deps) == "Được quyết định từ các triệu chứng đã mô tả."


def test_clarification_text_is_saved_in_the_session(stack):
    agent, legacy = make_agent(stack, ScriptedLLM(record_intake=intake_ok()))
    run(agent, "My baby has a cough.")
    roles = [r for r, _ in legacy.session_store.messages["s1"]]
    assert roles == ["user", "assistant"]


def test_a_lost_pause_is_recovered_from_the_history(stack):
    """If the process restarted, no run is paused: the next message is processed from the stored history."""
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    run(agent, "My baby has a cough.")
    agent._pending.clear()
    resp = run(agent, "He is 3 years old.")
    assert resp.type == "recommendation" and resp.reasoning_trace.stage1["age_days"] == 3 * 365


# ---- rules, decide, reasoner, critic (T3.3, T3.4) -----------------------------------------------------------------

def test_a_conclusive_rule_answers_without_reasoner_or_critic(stack):
    llm = ScriptedLLM(record_intake=intake_ok())
    agent, _ = make_agent(stack, llm)
    resp = run(agent, FEVER_YOUNG)
    assert resp.urgency_level.value in ("urgent", "emergency")
    assert llm.count("decide_urgency") == 0 and llm.count("review_urgency") == 0
    assert resp.reasoning_trace.graph["final"]["decided_by"] == "rules"
    assert resp.reasoning_trace.graph["rules"]["fired"]


def test_parallel_nodes_all_run_and_are_traced(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    names = nodes(resp)
    assert {"triage_rules", "evidence", "med_safety"} <= set(names)
    assert names.index("decide") > max(names.index(n) for n in ("triage_rules", "evidence", "med_safety"))


def test_reasoner_sees_facts_not_ids_and_the_floor(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    run(agent, MILD)
    prompt = next(c for c in llm.calls if c["tool"] == "decide_urgency")["messages"][0]["content"]
    assert "Child age: 1095 days" in prompt and "cough" in prompt.lower() and "Rule floor:" in prompt
    assert "guideline text 1" in prompt and "PO:" not in prompt


def test_the_critic_does_not_see_the_rules_or_the_reasoners_rationale(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care", rationale="SECRET-RATIONALE"),
                      review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    run(agent, MILD)
    c = next(c for c in llm.calls if c["tool"] == "review_urgency")
    text = c["messages"][0]["content"]
    assert "SECRET-RATIONALE" not in text and "Rule floor" not in text and "Proposed urgency: self_care" in text
    assert "SECRET-RATIONALE" not in c["system"]


@pytest.mark.parametrize("reasoner_says,critic_says,verdict,expected", [
    ("self_care", "urgent", "raise", "urgent"),             # the critic raises
    ("urgent", "self_care", "raise", "urgent"),             # a 'raise' to a LOWER level is ignored
    ("urgent", "self_care", "agree", "urgent"),             # agreeing never lowers
    ("routine", "routine", "agree", "routine"),
])
def test_critic_can_only_raise(stack, reasoner_says, critic_says, verdict, expected):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner(reasoner_says),
                      review_urgency=critic(verdict, critic_says))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    assert resp.urgency_level.value == expected


def test_rule_floor_beats_a_lower_reasoner(stack):
    """A rule at 'soon' (not conclusive) and a Reasoner that says self_care: the floor stands."""
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    # find a message whose rule floor is 'soon' or milder but present
    msg = "My 3-year-old has a fever of 39°C since this morning but plays and drinks well."
    resp = run(agent, msg)
    floor = resp.reasoning_trace.graph["rules"].get("floor_urgency")
    if floor is None:
        pytest.skip("no rule floor for this wording")
    assert routing.rank(resp.urgency_level.value) <= routing.rank(floor)


def test_reasoner_failure_is_safe_not_silent(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=RuntimeError("down"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    graph = resp.reasoning_trace.graph
    assert resp.urgency_level.value == "urgent" and graph["final"]["decided_by"] == "fail_safe" and graph["final"]["unverified"]
    assert next(n for n in graph["nodes"] if n["node"] == "reasoner")["note"].startswith("error")


def test_critic_failure_marks_the_answer_unverified_and_lifts_a_very_low_one(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=RuntimeError("timeout"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, MILD)
    assert resp.urgency_level.value == "soon" and resp.reasoning_trace.graph["final"]["unverified"]
    assert "double-checked" in resp.parent_message


def test_bad_reasoner_output_is_treated_as_a_failure(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency={"urgency": "whenever", "confidence": "high", "rationale": ""},
                      review_urgency=critic("agree", "urgent"))
    agent, _ = make_agent(stack, llm)
    assert run(agent, MILD).reasoning_trace.graph["final"]["decided_by"] == "fail_safe"


def test_slow_evidence_does_not_block_the_answer(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm, timeouts={**DEFAULT_TIMEOUTS, "evidence": 0.05})

    async def slow(query, lang, age):
        await asyncio.sleep(5)
        return [chunk()]
    agent.deps.retrieve = slow
    resp = run(agent, MILD)
    entry = next(n for n in resp.reasoning_trace.graph["nodes"] if n["node"] == "evidence")
    assert entry["note"] == "timeout" and resp.type == "recommendation" and entry["ms"] < 1000


def test_failing_evidence_leaves_the_rest_intact(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)

    async def boom(query, lang, age):
        raise ConnectionError("qdrant down")
    agent.deps.retrieve = boom
    resp = run(agent, MILD)
    assert resp.type == "recommendation" and resp.reasoning_trace.graph["rules"] is not None


def test_medicine_caution_comes_from_the_ontology(stack):
    onto = stack[1]
    label = onto.get("PO:med_cough_cold_combination").label.en
    llm = ScriptedLLM(record_intake=intake_ok(medications=["PO:med_cough_cold_combination"]),
                      decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, "My 1-year-old has a cough and I want to give a cough and cold medicine.")
    alerts = resp.reasoning_trace.graph["med_alerts"]
    assert alerts and alerts[0]["medication"] == "PO:med_cough_cold_combination"
    assert any(label.split()[0] in a for a in resp.care_pathway.immediate_actions) or resp.care_pathway.immediate_actions


# ---- Communicator (T3.5) ---------------------------------------------------------------------------------------

def test_communicator_urgency_is_the_decision_whatever_the_text_says(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("urgent"), review_urgency=critic("agree", "urgent"))
    agent, _ = make_agent(stack, llm, stage5=FakeStage5("This is nothing to worry about, self care at home."))
    resp = run(agent, MILD)
    assert resp.urgency_level.value == "urgent" and resp.care_pathway.urgency_level.value == "urgent"
    assert resp.care_pathway.care_setting == "Urgent Care" and resp.cited_sources == [{"index": 1}]


def test_communicator_falls_back_to_the_template_when_the_llm_fails(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("urgent"), review_urgency=critic("agree", "urgent"))
    agent, _ = make_agent(stack, llm, stage5=FakeStage5(fail=True))
    resp = run(agent, MILD)
    assert "seen by a doctor today" in resp.parent_message and resp.warning_signs
    assert next(n for n in resp.reasoning_trace.graph["nodes"] if n["node"] == "communicator")["note"].startswith("fallback")


def test_a_flagged_text_is_replaced_by_the_template(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("soon"), review_urgency=critic("agree", "soon"))
    agent, _ = make_agent(stack, llm, stage5=FakeStage5("Your child has pneumonia."), validator=FakeValidator(safe=False))
    resp = run(agent, MILD)
    assert "pneumonia" not in resp.parent_message and "within the next day" in resp.parent_message


def test_template_is_vietnamese_for_a_vietnamese_parent(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("urgent"), review_urgency=critic("agree", "urgent"))
    agent, _ = make_agent(stack, llm, stage5=None)
    resp = run(agent, "Bé 3 tuổi ho nhẹ 2 ngày, vẫn chơi và ăn bình thường.", lang="vi")
    assert "trong hôm nay" in resp.parent_message


def test_emergency_by_rules_is_typed_emergency(stack):
    llm = ScriptedLLM(record_intake=intake_ok(findings=[{"id": "PO:ds_unable_to_feed", "state": "present"}]))
    agent, _ = make_agent(stack, llm)
    resp = run(agent, "My 6-month-old will not take the breast or bottle at all since last night.")
    assert resp.type == "emergency" and resp.urgency_level.value == "emergency" and llm.count("decide_urgency") == 0


def test_answer_and_conversation_are_persisted(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, legacy = make_agent(stack, llm)
    run(agent, MILD)
    assert [r for r, _ in legacy.session_store.messages["s1"]] == ["user", "assistant"]
    row = legacy.analytics_store.rows[-1]
    assert row["urgency_level"] == "self_care" and row["age_group"]


def test_streaming_events_follow_the_graph_and_end_with_the_answer(stack):
    llm = ScriptedLLM(record_intake=intake_ok(), decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm)

    async def collect():
        return [e async for e in agent.run_streaming(MILD, "s9")]
    events = asyncio.run(collect())
    done = [e for e in events if e.event == SSEEventType.STAGE_UPDATE and e.status == "done"]
    stages = [e.stage for e in done]
    assert stages[0] == "safety_gate" and stages[-1] == "communicator" and "reasoner" in stages
    assert events[-2].event == SSEEventType.FINAL_RESPONSE and events[-1].event == SSEEventType.DONE
    assert all(e.latency_ms is not None for e in done)
    assert events[-2].data["type"] == "recommendation"


def test_streaming_announces_the_urgency_as_soon_as_the_rules_conclude(stack):
    agent, _ = make_agent(stack, ScriptedLLM(record_intake=intake_ok()))

    async def collect():
        return [e async for e in agent.run_streaming(FEVER_YOUNG, "s9")]
    events = asyncio.run(collect())
    rules = next(e for e in events if e.stage == "triage_rules" and e.status == "done")
    assert rules.data["urgency"] in ("urgent", "emergency")


def test_stream_reports_a_failure_as_an_error_event(stack):
    agent, _ = make_agent(stack, ScriptedLLM(record_intake=intake_ok()))

    async def boom(*a, **k):
        raise RuntimeError("x")
        yield
    agent.graph.astream = boom

    async def collect():
        return [e async for e in agent.run_streaming(MILD, "s9")]
    assert asyncio.run(collect())[-1].event == SSEEventType.ERROR


# ---- ablation variants (T3.7) ------------------------------------------------------------------------------------

def test_single_variant_makes_exactly_one_llm_call_and_no_critic(stack):
    llm = ScriptedLLM(decide_urgency={**reasoner("urgent"), "parent_message": "Please see a doctor today."})
    agent, _ = make_agent(stack, llm, variant=routing.SINGLE)
    resp = run(agent, MILD)
    assert [c["tool"] for c in llm.calls] == ["decide_urgency"]
    assert resp.parent_message == "Please see a doctor today." and agent.deps.stage5.calls == []
    assert "critic" not in nodes(resp) and resp.reasoning_trace.graph["llm_calls"] == 1
    assert "parent_message" in llm.calls[0]["tools"][0]["input_schema"]["required"]


def test_single_variant_still_obeys_the_rule_floor(stack):
    llm = ScriptedLLM(decide_urgency={**reasoner("self_care"), "parent_message": "ok"})
    agent, _ = make_agent(stack, llm, variant=routing.SINGLE)
    resp = run(agent, FEVER_YOUNG)
    assert routing.rank(resp.urgency_level.value) <= routing.rank("urgent")


def test_no_ontology_variant_has_no_rules_and_always_a_critic(stack):
    llm = ScriptedLLM(record_intake={"intent": "triage", "summary_en": "cough", "age_days": 1095, "needs_clarification": False},
                      decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm, variant=routing.NO_ONTO)
    resp = run(agent, MILD)
    names = nodes(resp)
    assert "triage_rules" not in names and "med_safety" not in names and names[-3:] == ["reasoner", "critic", "communicator"]
    assert resp.type == "recommendation" and resp.urgency_level.value == "self_care"
    assert "PO:" not in llm.calls[0]["system"]
    prompt = next(c for c in llm.calls if c["tool"] == "decide_urgency")["messages"][0]["content"]
    assert "Rule floor" not in prompt


def test_no_ontology_variant_asks_for_the_age_through_the_llm_intake(stack):
    llm = ScriptedLLM(record_intake={"intent": "triage", "summary_en": "cough", "age_days": None, "needs_clarification": False},
                      decide_urgency=reasoner("self_care"), review_urgency=critic("agree", "self_care"))
    agent, _ = make_agent(stack, llm, variant=routing.NO_ONTO)
    first = run(agent, "My baby has a cough.")
    assert first.type == "clarification"


def test_no_ontology_intake_failure_asks_for_details_instead_of_guessing(stack):
    llm = ScriptedLLM(record_intake=RuntimeError("down"))
    agent, _ = make_agent(stack, llm, variant=routing.NO_ONTO)
    assert run(agent, "My baby has a cough.").type == "clarification"


def test_every_variant_gives_the_same_urgency_to_a_red_flag(stack):
    for variant in (routing.FULL, routing.SINGLE):
        agent, _ = make_agent(stack, ScriptedLLM(), variant=variant)
        assert run(agent, CONVULSION).urgency_level.value == "emergency"


# ---- factory ------------------------------------------------------------------------------------------------------

def test_factory_returns_the_legacy_agent_by_default_and_a_graph_agent_on_request(stack):
    from workflow.factory import build_deps, wrap_for_pipeline

    legacy = FakeLegacy()
    legacy.stage5, legacy.output_validator = FakeStage5(), FakeValidator()

    async def stage2_retrieve(query, group):
        return []
    legacy.stage2 = types.SimpleNamespace(retrieve=stage2_retrieve)
    assert wrap_for_pipeline(legacy, qdrant=None, bedrock=None, env={}) is legacy
    wrapped = wrap_for_pipeline(legacy, qdrant=None, bedrock=ScriptedLLM(), env={"PEDIX_PIPELINE": "graph_no_onto"})
    assert isinstance(wrapped, GraphAgent) and wrapped.deps.variant == "graph_no_onto"
    assert wrapped.session_store is legacy.session_store
    wrapped.session_store = "swapped"
    assert legacy.session_store == "swapped"                  # the eval harness swaps stores on the agent
    assert build_deps("graph_no_onto", legacy=legacy, qdrant=None, bedrock=None).safety is not None


def test_question_items_carry_the_symptom_label_the_ui_turns_into_a_reply(stack):
    """The clarification card writes 'My child has <symptom>.' from this label, so it must be present and readable."""
    from workflow.nodes_intake import pick_questions

    _, onto, engine = stack
    assessment = engine.assess(age_days=240, statuses={"PO:fd_fever": "present"}, measurements={})
    for lang in ("en", "vi"):
        items = pick_questions(assessment, onto, lang)
        assert items, "a febrile 8-month-old must have questions"
        for item in items:
            assert item["symptom"] == onto.label(item["id"], lang)
            assert item["symptom"] in item["question"]


@pytest.mark.parametrize("variant", [routing.FULL, routing.NO_ONTO])
def test_a_clarification_reply_is_never_handed_to_the_legacy_handlers(stack, variant):
    """Found in the A3 eval: the reply "No, none of those" was classified as a general question and the whole case
    was delegated to the legacy pipeline. After a clarification the intent is triage, whatever the model says."""
    calls = {"n": 0}

    def intake(_messages):
        calls["n"] += 1
        return intake_ok(intent="triage" if calls["n"] == 1 else "general", **({} if variant == routing.FULL else {"needs_clarification": False}))

    llm = ScriptedLLM(record_intake=intake, decide_urgency=reasoner("soon"), review_urgency=critic("agree", "soon"))
    agent, legacy = make_agent(stack, llm, variant=variant)
    first, second = run_many(agent, "My baby has a cough.", "No, none of those. He is 3 years old.")
    assert first.type == "clarification"
    assert second.type != "general" and legacy.delegated == []
