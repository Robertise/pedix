"""Unit tests for the pure helpers and fakes in scripts/eval_e2e.py (no AWS, no Qdrant)."""

import asyncio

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
