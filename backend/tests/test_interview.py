"""The question loop: which questions are asked, in which order, and when the interview stops.

Two levels: `Interviewer.plan` on its own (pure functions), and whole conversations through the graph with a scripted
LLM. Matcher, ontology and rule engine are the real ones; nothing touches the network.
"""

import asyncio

import pytest
from agent.models import CardAnswer, card_reply
from localization import get_locale
from ontology.interview import load_interview
from workflow import interview as iv
from workflow import routing
from workflow.interview import LIMITS, Interviewer, age_from_answer, update_findings

from common.age_utils import extract_age_days_from_text

from .test_graph_agent import (  # noqa: F401
    FakeStage5,
    ScriptedLLM,
    critic,
    intake_ok,
    make_agent,
    nodes,
    reasoner,
    run,
    stack,
)
from .test_graph_safety import DeadLLM, eval_runs

YEAR = 365


@pytest.fixture(scope="module")
def interviewer(stack):  # noqa: F811
    _, onto, engine = stack
    return Interviewer(onto, engine, load_interview(onto))


def plan(interviewer, age, present=(), absent=(), lang="en", **kw):
    findings = {**dict.fromkeys(present, "present"), **dict.fromkeys(absent, "absent")}
    return interviewer.plan(age_days=age, findings=findings, measurements=kw.pop("measurements", {}),
                            locale=get_locale(lang), **kw)


def ids(items):
    return [i["id"] for i in items]


def none_of(items):
    """A parent who says no to everything on the card, and that everything began yesterday."""
    value = {"multi": [], "yes_no": "no", "choice": 0, "age": {"n": 3, "unit": "year"}}
    return [{"item_id": i["id"], "value": value[i["kind"]]} for i in items]


def reply(agent, items, answers, text="(card)", note=None, sid="s1", lang=None):
    return asyncio.run(agent.run(text, sid, lang=lang, answers=answers, note=note))


def llm_for(urgency="soon", **intake):
    return ScriptedLLM(record_intake=intake_ok(**intake), decide_urgency=reasoner(urgency),
                       review_urgency=critic("agree", urgency))


# ---- the words -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lang,yes,no", [("en", "My child has {}.", "My child does not have {}."),
                                         ("vi", "Bé có {}.", "Bé không có {}.")])
def test_every_option_can_be_read_back_from_the_text_of_the_reply(stack, interviewer, lang, yes, no):  # noqa: F811
    """The card also writes the answer as a sentence. After a restart only that text is left, so the Matcher must
    find the same finding in it."""
    matcher = stack[0]
    for group in interviewer.spec.groups:
        for o in group.options:
            assert matcher.match(yes.format(o.get(lang))).statuses().get(o.id) == "present", (o.id, lang)
            assert matcher.match(no.format(o.get(lang))).statuses().get(o.id) == "absent", (o.id, lang)


@pytest.mark.parametrize("lang", ["en", "vi"])
def test_single_questions_carry_the_label_the_card_turns_into_a_reply(stack, interviewer, lang):  # noqa: F811
    onto = stack[1]
    p = plan(interviewer, YEAR, ["PO:fd_pallor"], asked={"danger", "other_symptoms"}, lang=lang)
    single = [i for i in p.items if i["kind"] == "yes_no"]
    for item in single:
        assert item["symptom"] == onto.label(item["id"], lang) and item["question"].endswith("?")
        assert len(item["options"]) == 3


# ---- what is asked first ---------------------------------------------------------------------------------------

def test_the_first_round_asks_age_then_danger_signs_then_other_symptoms(interviewer):
    p = plan(interviewer, None, ["PO:fd_cough"])
    assert ids(p.items) == ["age", "danger", "other_symptoms"] and p.stop is None
    assert p.items[0]["kind"] == "age" and p.items[1]["kind"] == "multi"
    assert "PO:fd_cough" not in ids(p.items[2]["options"])                 # already told


def test_follow_ups_depend_on_the_complaint(interviewer):
    done = {"danger", "other_symptoms"}
    cough = ids(plan(interviewer, 2 * YEAR, ["PO:fd_cough"], asked=done).items)
    diarrhoea = ids(plan(interviewer, 2 * YEAR, ["PO:fd_diarrhoea"], asked=done).items)
    assert "breathing" in cough and "breathing" not in diarrhoea
    assert "dehydration" in diarrhoea and "dehydration" not in cough


def test_a_finding_the_parent_denied_is_not_offered_again(interviewer):
    p = plan(interviewer, 2 * YEAR, ["PO:fd_cough"], ["PO:ds_convulsions"])
    danger = next(i for i in p.items if i["id"] == "danger")
    assert "PO:ds_convulsions" not in ids(danger["options"])


def test_the_model_can_point_at_a_question_but_not_invent_one(interviewer):
    done, rash = {"danger", "other_symptoms"}, ["PO:fd_generalized_rash"]
    usual = plan(interviewer, 3 * YEAR, rash, asked=done)
    open_now = {q.finding for q in interviewer.engine.assess(3 * YEAR, dict.fromkeys(rash, "present"), {}).questions}
    extra = "PO:fd_swelling_behind_ear"
    assert extra in open_now and extra not in ids(usual.items)
    hinted = plan(interviewer, 3 * YEAR, rash, asked=done, suggested=[extra, "PO:nonsense"])
    assert extra in ids(hinted.items) and "PO:nonsense" not in ids(hinted.items)


def test_soft_spot_questions_are_only_for_babies(interviewer):
    for suggested in iv.FONTANELLE_SIGNS:
        p = plan(interviewer, 3 * YEAR, ["PO:fd_fever"], asked={"danger", "other_symptoms"}, suggested=[suggested])
        assert suggested not in ids(p.items)


# ---- when it stops ---------------------------------------------------------------------------------------------

def test_an_emergency_is_never_delayed_by_a_question(interviewer):
    assert plan(interviewer, 2 * YEAR, ["PO:ds_convulsions"]).stop == iv.STOP_EMERGENCY
    p = plan(interviewer, None, ["PO:ds_convulsions"])
    assert p.stop == iv.STOP_EMERGENCY and p.items == []


def test_an_urgent_rule_still_asks_for_danger_signs_once(interviewer):
    first = plan(interviewer, 2 * YEAR, ["PO:fd_blood_in_stool", "PO:fd_diarrhoea"])
    urgent = interviewer.engine.assess(2 * YEAR, dict.fromkeys(["PO:fd_blood_in_stool", "PO:fd_diarrhoea"], "present"), {})
    if urgent.urgency == "urgent":
        assert ids(first.items) == ["danger"]
        again = plan(interviewer, 2 * YEAR, ["PO:fd_blood_in_stool", "PO:fd_diarrhoea"], asked={"danger"}, rounds=1, total=1)
        assert again.stop == iv.STOP_URGENT


def test_skip_ends_the_interview_and_says_what_is_unknown(interviewer):
    p = plan(interviewer, 2 * YEAR, ["PO:fd_cough"], asked={"danger"}, rounds=1, total=2, skipped=True)
    assert p.stop == iv.STOP_SKIPPED and p.items == [] and p.unknown and p.danger_unknown


def test_an_age_the_parent_does_not_give_is_asked_once(interviewer):
    assert plan(interviewer, None, ["PO:fd_cough"], asked={"age", "danger"}, rounds=1, total=2).stop == iv.STOP_NO_AGE


def test_the_usual_limit_is_passed_only_for_a_finding_that_could_make_it_urgent(interviewer):
    done = {"danger", "other_symptoms"}
    strong = plan(interviewer, 2 * YEAR, ["PO:fd_cough"], asked=done, rounds=LIMITS.usual_rounds, total=LIMITS.usual_total)
    assert strong.extended and 1 <= len(strong.items) <= LIMITS.extra_per_round
    for item in strong.items:
        if item["kind"] == "yes_no":
            assert routing.rank(item["raises_to"]) <= routing.rank("urgent")
    last = plan(interviewer, 2 * YEAR, ["PO:fd_cough"], asked=done, rounds=LIMITS.max_rounds, total=9)
    assert last.items == [] and last.stop == iv.STOP_LIMIT
    full = plan(interviewer, 2 * YEAR, ["PO:fd_cough"], asked=done, rounds=4, total=LIMITS.max_total)
    assert full.items == [] and full.stop == iv.STOP_LIMIT


# ---- reading the card --------------------------------------------------------------------------------------------

def test_an_unticked_option_stays_unknown_and_only_none_of_these_says_no(interviewer):
    items = plan(interviewer, 2 * YEAR, ["PO:fd_cough"]).items
    ticked, _, _ = interviewer.read_answers(items, [{"item_id": "danger", "value": ["PO:ds_lethargic"]}])
    assert ticked == {"PO:ds_lethargic": "present"}
    none, _, _ = interviewer.read_answers(items, [{"item_id": "danger", "value": []}])
    assert set(none.values()) == {"absent"} and none["PO:ds_convulsions"] == none["PO:ds_unconscious"] == "absent"


def test_malformed_or_unasked_answers_are_ignored(interviewer):
    items = plan(interviewer, None, ["PO:fd_cough"]).items
    bad = [{"item_id": "danger", "value": "PO:ds_lethargic"}, {"item_id": "danger", "value": ["PO:fd_cough", 3]},
           {"item_id": "PO:ds_stridor", "value": "yes"}, {"item_id": "age", "value": {"n": "x", "unit": "year"}}, {}]
    assert interviewer.read_answers(items, bad) == ({}, {}, None)


def test_how_long_is_sent_to_the_rules_as_a_number(interviewer):
    item = {"id": "fever_duration", "kind": "choice", "options": ["a", "b"]}
    days = interviewer._duration["fever_duration"].options
    _, measured, _ = interviewer.read_answers([item], [{"item_id": "fever_duration", "value": 1}])
    assert measured == {"fever_duration": days[1].days}
    assert interviewer.read_answers([item], [{"item_id": "fever_duration", "value": 99}])[1] == {}


@pytest.mark.parametrize("text", ["No, none of those.", "none of these", "Không có dấu hiệu nào", "không"])
def test_a_typed_plain_no_answers_the_whole_card(interviewer, text):
    items = [i for i in plan(interviewer, 2 * YEAR, ["PO:fd_cough"]).items]
    assert all(a["value"] in ([], "no") for a in interviewer.answers_from_text(items, text))
    assert len(interviewer.answers_from_text(items, text)) == len([i for i in items if i["kind"] != "age"])


@pytest.mark.parametrize("text", ["No, but he has a rash", "không, bé bị co giật", "I do not know"])
def test_a_no_with_more_words_is_left_to_the_matcher_and_the_model(interviewer, text):
    assert interviewer.answers_from_text(plan(interviewer, 2 * YEAR, ["PO:fd_cough"]).items, text) == []


@pytest.mark.parametrize("value,days", [({"n": 4, "unit": "year"}, 1460), ({"n": 2.5, "unit": "years"}, 912),
                                        ({"n": 10, "unit": "day"}, 10), ({"n": 0, "unit": "day"}, 0),
                                        ({"n": 40, "unit": "year"}, None), ({"n": True, "unit": "day"}, None), ("4", None)])
def test_age_answers(value, days):
    assert age_from_answer(value) == days


def test_a_stated_sign_is_never_taken_back():
    assert update_findings({"a": "present"}, {"a": "absent"}) == {"a": "present"}
    assert update_findings({"a": "absent"}, {"a": "unknown"}) == {"a": "absent"}
    assert update_findings({"a": "absent"}, {"a": "present"}) == {"a": "present"}


# ---- whole conversations -------------------------------------------------------------------------------------------

def test_the_users_own_example_keeps_asking_after_the_age(stack):  # noqa: F811
    """"con tôi đang bị sot 38 do" then "4 tuổi": the old version concluded self_care right after the age."""
    agent, _ = make_agent(stack, llm_for(), questions=True)
    first = run(agent, "con tôi đang bị sot 38 do", lang="vi")
    assert first.type == "clarification" and first.clarification_items[0]["id"] == "age"
    second = run(agent, "4 tuổi", lang="vi")
    asked_before = set(ids(first.clarification_items))
    assert second.type == "clarification" and not asked_before & set(ids(second.clarification_items))
    assert second.reasoning_trace.stage1["age_days"] == 4 * YEAR


def test_ticked_answers_are_read_without_a_model_call(stack):  # noqa: F811
    llm = llm_for()
    agent, _ = make_agent(stack, llm, questions=True)
    first = run(agent, "My 3-year-old has had a cough since this morning.")
    assert llm.count("record_intake") == 1
    resp = reply(agent, first.clarification_items, none_of(first.clarification_items))
    assert llm.count("record_intake") == 1
    assert resp.reasoning_trace.graph["findings"]["PO:ds_convulsions"] == "absent"
    if resp.type == "clarification":
        reply(agent, resp.clarification_items, [], note="He also has a rash.")
        assert llm.count("record_intake") == 2                         # typed text is read by the model


def test_ticking_a_danger_sign_ends_the_questions_with_an_emergency(stack):  # noqa: F811
    llm = llm_for("self_care")
    agent, _ = make_agent(stack, llm, questions=True)
    run(agent, "My 3-year-old has had a cough since this morning.")
    resp = reply(agent, None, [{"item_id": "danger", "value": ["PO:ds_unable_to_feed"]}])
    assert resp.type == "emergency" and resp.urgency_level.value == "emergency"
    assert resp.reasoning_trace.graph["interview"]["stop"] == iv.STOP_EMERGENCY


def test_an_emergency_sign_is_an_emergency_even_without_an_age(stack):  # noqa: F811
    agent, _ = make_agent(stack, llm_for("self_care"), questions=True)
    first = run(agent, "My child has a cough.")
    assert first.clarification_items[0]["id"] == "age"
    resp = reply(agent, None, [{"item_id": "danger", "value": ["PO:ds_convulsions"]}])
    assert resp.type == "emergency"


@pytest.mark.parametrize("how", ["answers", "text"])
def test_skip_gives_an_answer_that_names_what_is_unknown(stack, how):  # noqa: F811
    agent, _ = make_agent(stack, llm_for(), questions=True)
    run(agent, "My 3-year-old has had a cough since this morning.")
    text = get_locale("en").tl("clarify_skip_replies")[0]
    resp = reply(agent, None, [] if how == "answers" else None, text=text)
    assert resp.type == "recommendation"
    assert "I still don't know about" in resp.parent_message and "emergency care right away" in resp.parent_message


def test_a_later_message_does_not_repeat_old_questions(stack):  # noqa: F811
    agent, _ = make_agent(stack, llm_for(), questions=True)
    seen, resp = [], run(agent, "My 3-year-old has had a cough since this morning.")
    while resp.type == "clarification":
        seen += ids(resp.clarification_items)
        resp = reply(agent, None, none_of(resp.clarification_items))
    assert seen and len(seen) == len(set(seen))
    later = run(agent, "Now there is some blood in the stool as well.")
    if later.type == "clarification":
        assert not set(seen) & set(ids(later.clarification_items))


def test_the_options_are_kept_in_the_stored_question(stack):  # noqa: F811
    agent, legacy = make_agent(stack, llm_for(), questions=True)
    run(agent, "My 3-year-old has had a cough since this morning.")
    assert "convulsions" in legacy.session_store.messages["s1"][-1][1]


def test_a_parent_who_always_says_no_gets_few_questions_and_always_an_answer(stack):  # noqa: F811
    """All eval messages, worst case for length: every answer is no and the model is down."""
    agent, _ = make_agent(stack, DeadLLM(), stage5=FakeStage5(fail=True), questions=True)
    per_run = []
    for case, lang, message in eval_runs():
        sid, seen, rounds = f"{case.id}-{lang}", [], 0
        resp = run(agent, message, sid=sid, lang=lang)
        while resp.type == "clarification":
            rounds += 1
            items = resp.clarification_items
            assert 1 <= len(items) <= LIMITS.per_round and rounds <= LIMITS.max_rounds
            seen += ids(items)
            resp = reply(agent, None, none_of(items), sid=sid, lang=lang)
        assert len(seen) == len(set(seen)) <= LIMITS.max_total, (case.id, lang)
        assert resp.type in ("emergency", "recommendation", "greeting"), (case.id, lang)
        per_run.append(len(seen))
    asked = [n for n in per_run if n]
    assert sum(asked) / len(asked) <= 5


# ---- a message about a sick child always stays in triage ------------------------------------------------------------

DOSE = "My 2.5-year-old has a high fever. How much ibuprofen can I give?"


@pytest.mark.parametrize("intake", [{"intent": "general", "about_this_child": True},
                                    {"intent": "high_stakes_general", "about_this_child": False},
                                    {"intent": "general"}])
def test_a_question_about_a_sick_child_is_triaged(stack, intake):  # noqa: F811
    agent, legacy = make_agent(stack, llm_for(**intake))
    assert run(agent, DOSE).type != "general" and legacy.delegated == []


def test_a_question_about_children_in_general_is_not(stack):  # noqa: F811
    agent, legacy = make_agent(stack, llm_for(intent="general", about_this_child=False))
    assert run(agent, "What is a normal temperature for a 3-year-old?").type == "general" and legacy.delegated


# ---- smaller fixes that came with the interview ------------------------------------------------------------------------

@pytest.mark.parametrize("text,days", [
    ("My 2.5-year-old has a fever", 912), ("she is 1.5 years old", 547), ("2 and a half years old", 912),
    ("bé 2,5 tuổi bị sốt", 912), ("Bé 1.5 tuổi", 547), ("2.5-3 years old", 1003), ("My 5-year-old", 1825),
    ("bé 3 tháng tuổi sốt 38,5 độ", 90), ("sốt 38.5 độ", None)])
def test_ages_with_a_decimal(text, days):
    assert extract_age_days_from_text(text) == days


@pytest.mark.parametrize("message,lang,words", [("Bé 2 tháng tuổi sốt 38,5 độ, bú kém", "vi", ["sốt", "bú kém"]),
                                                ("My 2-month-old has a fever of 38.5 and is feeding poorly", "en", ["fever", "feeding"])])
def test_the_emergency_reason_names_every_sign(stack, message, lang, words):  # noqa: F811
    resp = run(make_agent(stack, ScriptedLLM())[0], message, lang=lang)
    assert resp.type == "emergency" and nodes(resp)[-1] == "communicator"
    title = resp.parent_message.split("\n")[0].lower()
    assert all(w in title for w in words), title


def test_only_the_graph_agent_gets_the_card_answers(stack):  # noqa: F811
    answers = [CardAnswer(item_id="age", value={"n": 4, "unit": "year"})]
    agent, legacy = make_agent(stack, ScriptedLLM())
    assert card_reply(legacy, answers, "x") == {} and card_reply(agent, None, None) == {}
    assert card_reply(agent, answers, None) == {"answers": [{"item_id": "age", "value": {"n": 4, "unit": "year"}}], "note": None}


def test_the_routes_carry_the_card_answers_to_the_agent(monkeypatch):
    """POST /register keeps answers and note until the stream opens, then hands them to the agent as plain data."""
    from types import SimpleNamespace

    from agent.models import SSEEventType, SSEStageEvent
    from agent.pending_requests import PendingRequestStore
    from api.routes import chat_stream
    from api.routes.chat import MessageRequest

    body = {"session_id": "s", "message": "Bé không có co giật.", "answers": [{"item_id": "danger", "value": []}], "note": "x"}
    req = chat_stream.RegisterRequest(**body)
    assert MessageRequest(**body).answers == req.answers
    seen = {}

    class Agent:
        accepts_card_answers = True

        async def run_streaming(self, **kw):
            seen.update(kw)
            yield SSEStageEvent(event=SSEEventType.DONE)

    async def go():
        store = PendingRequestStore()
        rid = await store.register(req.session_id, req.message, None, None, answers=req.answers, note=req.note)
        pending = await store.consume(rid)
        return [e async for e in chat_stream._sse_generator(Agent(), pending, None)]

    guard = SimpleNamespace(extend=lambda *a: None, release=lambda *a: None)
    monkeypatch.setattr(chat_stream, "get_usage_guard", lambda agent: guard)
    assert len(asyncio.run(go())) == 1
    assert seen["answers"] == [{"item_id": "danger", "value": []}] and seen["note"] == "x"
