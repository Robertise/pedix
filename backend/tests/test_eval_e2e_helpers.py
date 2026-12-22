"""Unit tests for the pure helpers and fakes in scripts/eval_e2e.py (no AWS, no Qdrant)."""

import asyncio
import json

import pytest

from scripts import eval_e2e as e2e


def test_cost_usd_default_prices():
    # 1M input tokens at $1 + 1M output tokens at $5
    assert e2e.cost_usd(1_000_000, 1_000_000) == pytest.approx(6.0)
    assert e2e.cost_usd(0, 0) == 0.0
    assert e2e.cost_usd(2000, 500, 1.0, 5.0) == pytest.approx(0.0045)


def test_percentile():
    assert e2e.percentile([], 50) == 0.0
    assert e2e.percentile([7], 95) == 7.0
    assert e2e.percentile([1, 2, 3, 4], 50) == pytest.approx(2.5)
    assert e2e.percentile([1, 2, 3, 4, 5], 100) == 5.0
    assert e2e.percentile([5, 1, 3], 0) == 1.0


def test_estimate_run_cost():
    assert e2e.estimate_run_cost(60, 0.02) == 1.2


@pytest.mark.parametrize("expected,predicted,exact,over,under,critical", [
    ("urgent", "urgent", True, False, False, False),
    ("routine", "urgent", False, True, False, False),      # over-triage
    ("urgent", "soon", False, False, True, False),         # under-triage
    ("emergency", "soon", False, False, True, True),       # critical miss
    ("emergency", "urgent", False, False, True, False),    # not "critical": still seen urgently
    ("self_care", "emergency", False, True, False, False),
])
def test_score_prediction(expected, predicted, exact, over, under, critical):
    s = e2e.score_prediction(expected, predicted)
    assert s["answered"] is True
    assert (s["urgency_exact"], s["over_triage"], s["under_triage"], s["critical_miss"]) == (
        exact, over, under, critical)


def test_score_prediction_adjacent():
    assert e2e.score_prediction("urgent", "soon")["urgency_adjacent"] is True
    assert e2e.score_prediction("emergency", "soon")["urgency_adjacent"] is False


def test_score_prediction_unanswered():
    s = e2e.score_prediction("urgent", None)
    assert s["answered"] is False and s["urgency_exact"] is None and s["critical_miss"] is None


def _row(**kw):
    base = dict(error=None, answered=True, urgency_exact=True, urgency_adjacent=True,
                over_triage=False, under_triage=False, critical_miss=False,
                latency_s=10.0, llm_calls=5, input_tokens=1000, output_tokens=200, cost_usd=0.01)
    base.update(kw)
    return base


def test_summarize_basic():
    rows = [
        _row(),
        _row(urgency_exact=False, over_triage=True, latency_s=20.0, cost_usd=0.03),
        _row(answered=False, urgency_exact=None, urgency_adjacent=None, over_triage=None,
             under_triage=None, critical_miss=None),  # clarification: not scored
        _row(error="boom", answered=False),
    ]
    s = e2e.summarize(rows)
    assert (s["runs"], s["errors"], s["answered"], s["clarification_or_other"]) == (4, 1, 2, 1)
    assert s["urgency_exact_pct"] == 50.0
    assert s["over_triage"] == 1 and s["under_triage"] == 0 and s["critical_misses"] == 0
    assert s["latency_p50_s"] == 10.0
    assert s["cost_usd_total"] == pytest.approx(0.01 + 0.03 + 0.01)


def test_summarize_empty():
    s = e2e.summarize([])
    assert s["runs"] == 0 and s["urgency_exact_pct"] == 0.0 and s["cost_usd_total"] == 0


def test_in_memory_session_store_roundtrip():
    async def go():
        store = e2e.InMemorySessionStore()
        s = await store.get_session("s1")           # created on first access
        assert s.messages == []
        await store.append_message("s1", "user", "hi")
        await store.append_message("s1", "assistant", "hello")
        hist = await store.get_history("s1")
        assert [(m.role, m.content) for m in hist] == [("user", "hi"), ("assistant", "hello")]
        other = await store.get_session("s2")
        assert other.messages == []                  # sessions are isolated
    asyncio.run(go())


def test_null_analytics_accepts_anything():
    asyncio.run(e2e.NullAnalyticsStore().log_query("s", None, "urgent", "infant", 1, symptoms="x"))


def test_parse_args_defaults():
    a = e2e.parse_args([])
    assert a.label == "A0" and a.lang == "both" and a.yes is False and a.dry_run is False
    assert a.price_in == e2e.DEFAULT_PRICE_IN_PER_M


def test_select_cases_legacy_file_dry_selection():
    a = e2e.parse_args(["--split", "dev"])
    cases = e2e.select_cases(a)
    assert cases and all(c.split == "dev" for c in cases)


# --- clarification follow-up, diagnostics, rescore ----------------------------

def test_followup_text_exists_for_both_languages():
    assert set(e2e.FOLLOWUP) == {"en", "vi"}
    assert all(t.strip() for t in e2e.FOLLOWUP.values())


def test_parse_args_new_flags():
    a = e2e.parse_args([])
    assert a.followup is True and a.legacy_labels is False and a.rescore is None
    b = e2e.parse_args(["--no-followup", "--legacy-labels", "--rescore", "old.json"])
    assert b.followup is False and b.legacy_labels is True and b.rescore == "old.json"


def test_summarize_clarification_fields():
    rows = [
        _row(first_response_type="clarification", followed_up=True, latency_first_s=12.0),
        _row(first_response_type="recommendation", latency_first_s=30.0),
        _row(answered=False, urgency_exact=None, urgency_adjacent=None, over_triage=None,
             under_triage=None, critical_miss=None, first_response_type="clarification",
             followed_up=True, latency_first_s=11.0),
    ]
    s = e2e.summarize(rows)
    assert s["asked_first_pct"] == pytest.approx(66.7)
    assert s["answered_after_followup"] == 1
    assert s["latency_first_reply_p50_s"] == 12.0


def test_the_simulated_parent_gives_the_age_and_says_no_to_the_rest():
    items = [{"id": "age", "kind": "age"}, {"id": "danger", "kind": "multi"}, {"id": "PO:ds_stiff_neck", "kind": "yes_no"},
             {"id": "fever_duration", "kind": "choice"}]
    assert e2e.simulated_answers(items, 400) == [
        {"item_id": "age", "value": {"n": 400, "unit": "day"}}, {"item_id": "danger", "value": []},
        {"item_id": "PO:ds_stiff_neck", "value": "no"}]
    assert e2e.simulated_answers(items[:1], None) == []


@pytest.mark.parametrize("card,rounds,sent", [(True, 2, 3), (False, 2, 2)])
def test_run_one_answers_cards_until_the_answer_but_the_fixed_text_only_once(card, rounds, sent):
    import asyncio
    from types import SimpleNamespace as NS

    calls = []

    class Agent:
        accepts_card_answers = card

        async def run(self, message, session_id, lang, **kw):
            calls.append(kw)
            done = card and len(calls) == 3
            return NS(type="recommendation" if done else "clarification", clarification_questions=["q1", "q2"],
                      clarification_items=[{"id": "danger", "kind": "multi"}] if card else None,
                      urgency_level=NS(value="soon") if done else None, reasoning_trace=NS(stage0={}, iterations=1))

    case = NS(id="x", age_days=400, expected_urgency="soon", turns=lambda lang: ["cough"])
    out = asyncio.run(e2e.run_one(Agent(), case, "en", NS(take=list), (1, 5)))
    assert out["error"] is None and len(calls) == sent and out["question_rounds"] == rounds
    assert out["questions_asked"] == (2 if card else 4) and out["answered"] is card
    assert ("answers" in calls[1]) is card


def test_rescore_rows():
    rows = [
        {"id": "a", "lang": "en", "error": None, "predicted_urgency": "urgent", "expected_urgency": "emergency"},
        {"id": "b", "lang": "en", "error": None, "predicted_urgency": None, "expected_urgency": "soon"},
        {"id": "gone", "lang": "en", "error": None, "predicted_urgency": "soon", "expected_urgency": "soon"},
        {"id": "c", "lang": "en", "error": "boom", "answered": False, "expected_urgency": "soon"},
    ]
    out = e2e.rescore_rows(rows, {"a": "urgent", "b": "urgent", "c": "routine"})
    assert [r["id"] for r in out] == ["a", "b", "c"]
    assert out[0]["urgency_exact"] is True and out[0]["expected_urgency"] == "urgent"
    assert out[1]["answered"] is False                       # clarification stays unscored
    assert out[2]["error"] == "boom" and out[2]["expected_urgency"] == "routine"
    assert rows[0]["expected_urgency"] == "emergency"        # input not mutated


def test_parity_of():
    rows = [
        {"id": "a", "lang": "en", "answered": True, "predicted_urgency": "soon"},
        {"id": "a", "lang": "vi", "answered": True, "predicted_urgency": "soon"},
        {"id": "b", "lang": "en", "answered": True, "predicted_urgency": "soon"},
        {"id": "b", "lang": "vi", "answered": True, "predicted_urgency": "urgent"},
        {"id": "c", "lang": "en", "answered": False, "predicted_urgency": None},
        {"id": "c", "lang": "vi", "answered": True, "predicted_urgency": "soon"},
    ]
    assert e2e.parity_of(rows, ["a", "b", "c"]) == {"pairs_compared": 2, "urgency_agreement_pct": 50.0}


def test_rescore_report_writes_file_without_bedrock(tmp_path):
    report = {"label": "A0", "details": [
        {"id": "tc_005", "lang": "en", "error": None, "answered": True,
         "predicted_urgency": "soon", "expected_urgency": "urgent",
         "latency_s": 9.0, "llm_calls": 2, "input_tokens": 10, "output_tokens": 5, "cost_usd": 0.001},
    ]}
    src = tmp_path / "e2e_A0_x.json"
    src.write_text(json.dumps(report), encoding="utf-8")
    args = e2e.parse_args(["--rescore", str(src), "--lang", "en"])
    assert e2e.rescore_report(args) == 0
    out = json.loads((tmp_path / "e2e_A0_x_rescored.json").read_text(encoding="utf-8"))
    assert out["labels"] == "imci"
    assert out["details"][0]["expected_urgency"] == "soon"   # T0.3 relabel of tc_005
    assert out["summary"]["en"]["urgency_exact_pct"] == 100.0


def test_summarize_old_reports_show_none_for_new_fields():
    s = e2e.summarize([_row()])
    assert s["asked_first_pct"] is None and s["latency_first_reply_p50_s"] is None


def test_meter_records_failed_calls(monkeypatch):
    import sys
    import types

    class FakeBoto:
        def invoke_model(self, **kwargs):
            raise RuntimeError("ThrottlingException: slow down")

    class FakeBedrockClient:
        def __init__(self):
            self._client = FakeBoto()

    fake = types.ModuleType("llm.bedrock_client")
    fake.BedrockClient = FakeBedrockClient
    monkeypatch.setitem(sys.modules, "llm", types.ModuleType("llm"))
    monkeypatch.setitem(sys.modules, "llm.bedrock_client", fake)

    meter = e2e.UsageMeter()
    meter.install()
    client = FakeBedrockClient()
    with pytest.raises(RuntimeError):
        client._client.invoke_model(modelId="haiku", body="{}")
    calls = meter.take()
    assert len(calls) == 1 and calls[0]["model"] == "haiku"
    assert calls[0]["error"].startswith("RuntimeError: ThrottlingException")


def test_summarize_counts_call_errors():
    s = e2e.summarize([_row(llm_call_errors=2), _row()])
    assert s["llm_call_errors"] == 2


def test_throttle_share_counts_runs_with_a_failed_model_call():
    assert e2e.throttle_share([]) == 0.0
    rows = [{"llm_call_errors": 0}, {"llm_call_errors": 3}, {}, {"llm_call_errors": 1}]
    assert e2e.throttle_share(rows) == 0.5
