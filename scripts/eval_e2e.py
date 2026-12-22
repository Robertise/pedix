#!/usr/bin/env python3
"""
End-to-end evaluation of the FULL Pedix agent (every stage, every LLM call).

Unlike scripts/eval_vi.py (which only runs Stage 0-3), this runs
`PedixAgent.run()` exactly like the API does, and measures what the Pedix 2.0
project is judged on:

  * urgency accuracy (exact / adjacent / over- / under-triage / critical miss)
  * latency per case (p50 / p95)
  * LLM calls, input/output tokens and USD cost per case

It is the single runner used for all ablation configs (A0 legacy, A1, A2, A3):
the config is selected by the PEDIX_PIPELINE env var once the LangGraph
pipeline exists (task T3.1); today only the legacy pipeline exists.

Clarification questions: a real parent would answer them, so the eval does too, and scores
the final answer. The report shows how often the first reply was a question, and how many
questions and rounds a parent had to go through.
  * A pipeline with the question card (A1, A3) gets card answers from a simulated parent:
    the true age of the case, and "none of these" / "no" for everything else, because a case
    text already holds every symptom its label is based on. This is the strict direction: a
    "no" can only make the answer LESS urgent. "How long" questions are left unanswered.
  * The others (A0, A2) get ONE fixed text (FOLLOWUP below) saying there is nothing to add.
Disable both with --no-followup.

Labels: legacy cases are scored with the reviewed IMCI relabel (T0.3) by default;
--legacy-labels scores with the original ESI labels. --rescore FILE recomputes all
scores of an earlier report with the current labels, without any Bedrock call.

Safety / cost guards:
  * Sessions and analytics are kept in memory: nothing is written to DynamoDB.
  * Before any Bedrock call it prints an ESTIMATED total cost and asks for
    confirmation (skip with --yes). --dry-run prints the plan and exits.
  * Needs Qdrant running and AWS Bedrock credentials in .env (like eval_vi.py).

Usage (from code/):
  python scripts/eval_e2e.py --dry-run
  python scripts/eval_e2e.py --label A0 --split dev
  python scripts/eval_e2e.py --label A0 --cases scripts/eval_data/vi_paired_cases.json \
        --lang both --only tc_001 tc_014 --yes
  python scripts/eval_e2e.py --rescore scripts/eval_results/e2e_A0_<time>.json
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import math
import os
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
BACKEND_DIR = os.path.join(CODE_DIR, "backend")
for _d in (CODE_DIR, BACKEND_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

URGENCY_ORDER = ["emergency", "urgent", "soon", "routine", "self_care"]
LANGS = ("en", "vi")

# --- Pricing -----------------------------------------------------------------
# USD per 1M tokens. DEFAULTS ARE AN ASSUMPTION for Claude Haiku 4.5 on Bedrock
# (about $1 in / $5 out). VERIFY on the AWS Bedrock pricing page before quoting
# any cost number; override with --price-in / --price-out.
DEFAULT_PRICE_IN_PER_M = 1.0
DEFAULT_PRICE_OUT_PER_M = 5.0
# Rough cost of one legacy full-pipeline case (5 LLM calls), used ONLY for the
# pre-run estimate. The real cost is measured and reported after the run.
DEFAULT_EST_COST_PER_RUN = 0.02


# The single follow-up turn sent when the agent answers with a clarification question.
FOLLOWUP = {
    "en": "I don't have any more details. Based on what I told you, how urgent is this and what should I do?",
    "vi": "Mình không có thêm thông tin nào nữa. Dựa trên những gì mình đã kể, tình trạng này khẩn cấp đến mức nào và mình nên làm gì?",
}

# More rounds than any pipeline may ask (workflow/interview.py allows 5): a bug must not loop forever.
MAX_ANSWERED_ROUNDS = 8


# =============================================================================
# Pure helpers (unit-tested in backend/tests/test_eval_e2e_helpers.py)
# =============================================================================

def urgency_index(value: Optional[str]) -> int:
    v = (value or "").lower()
    return URGENCY_ORDER.index(v) if v in URGENCY_ORDER else 999


def cost_usd(input_tokens: int, output_tokens: int,
             price_in_per_m: float = DEFAULT_PRICE_IN_PER_M,
             price_out_per_m: float = DEFAULT_PRICE_OUT_PER_M) -> float:
    """USD cost of a number of tokens at per-million-token prices."""
    return (input_tokens * price_in_per_m + output_tokens * price_out_per_m) / 1_000_000


def percentile(values: Sequence[float], q: float) -> float:
    """q in [0, 100]; linear interpolation (same as numpy's default)."""
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = (len(s) - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def estimate_run_cost(n_runs: int, est_per_run: float = DEFAULT_EST_COST_PER_RUN) -> float:
    return round(n_runs * est_per_run, 2)


def score_prediction(expected: str, predicted: Optional[str]) -> Dict[str, Any]:
    """Compare a predicted urgency with the expected one.

    `predicted` is None when the agent did not give a triage answer (e.g. it
    asked a clarification question): then nothing is scored as right or wrong.
    Urgency order: emergency(0) is the most urgent, self_care(4) the least.
    """
    if predicted is None:
        return {"answered": False, "urgency_exact": None, "urgency_adjacent": None,
                "over_triage": None, "under_triage": None, "critical_miss": None}
    exp, pred = urgency_index(expected), urgency_index(predicted)
    return {
        "answered": True,
        "urgency_exact": exp == pred,
        "urgency_adjacent": abs(exp - pred) <= 1,
        "over_triage": pred < exp,    # more urgent than needed (safe but costly)
        "under_triage": pred > exp,   # less urgent than needed (dangerous)
        # an expected emergency answered with less than 'urgent'
        "critical_miss": expected == "emergency" and pred > urgency_index("urgent"),
    }


def simulated_answers(items: Sequence[Dict[str, Any]], age_days: Optional[int]) -> List[Dict[str, Any]]:
    """Card answers of the simulated parent (see the module text). A missing item means "unknown"."""
    out: List[Dict[str, Any]] = []
    for item in items:
        kind = item.get("kind", "yes_no")
        if kind == "age" and age_days is not None:
            out.append({"item_id": item["id"], "value": {"n": age_days, "unit": "day"}})
        elif kind in ("yes_no", "multi"):
            out.append({"item_id": item["id"], "value": "no" if kind == "yes_no" else []})
    return out


def pct(n: int, d: int) -> float:
    return round(100 * n / d, 1) if d else 0.0


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-run rows (one language) into the headline metrics."""
    ok = [r for r in rows if not r.get("error")]
    answered = [r for r in ok if r.get("answered")]
    n_ans = len(answered)
    lat = [r["latency_s"] for r in ok]
    lat_first = [r["latency_first_s"] for r in ok if r.get("latency_first_s") is not None]
    asked = [r for r in ok if r.get("first_response_type") == "clarification"]
    # Reports made before the follow-up change have no first-turn fields: show None, not 0.
    has_first = any("first_response_type" in r for r in ok)

    def mean_of(key: str) -> Optional[float]:           # None for reports made before this field existed
        values = [r[key] for r in ok if key in r]
        return round(statistics.mean(values), 2) if values else None

    return {
        "runs": len(rows),
        "errors": len(rows) - len(ok),
        "answered": n_ans,
        "clarification_or_other": len(ok) - n_ans,
        "asked_first_pct": pct(len(asked), len(ok)) if has_first else None,
        "answered_after_followup": sum(1 for r in answered if r.get("followed_up")) if has_first else None,
        "questions_mean": mean_of("questions_asked"),
        "questions_max": max((r["questions_asked"] for r in ok if "questions_asked" in r), default=None),
        "question_rounds_mean": mean_of("question_rounds"),
        "urgency_exact_pct": pct(sum(r["urgency_exact"] for r in answered), n_ans),
        "urgency_adjacent_pct": pct(sum(r["urgency_adjacent"] for r in answered), n_ans),
        "over_triage": sum(r["over_triage"] for r in answered),
        "under_triage": sum(r["under_triage"] for r in answered),
        "critical_misses": sum(r["critical_miss"] for r in answered),
        "latency_p50_s": round(percentile(lat, 50), 2),
        "latency_p95_s": round(percentile(lat, 95), 2),
        "latency_first_reply_p50_s": round(percentile(lat_first, 50), 2) if lat_first else None,
        "llm_calls_mean": round(statistics.mean(r["llm_calls"] for r in ok), 2) if ok else 0,
        "llm_call_errors": sum(r.get("llm_call_errors", 0) for r in rows),
        "input_tokens_mean": round(statistics.mean(r["input_tokens"] for r in ok), 1) if ok else 0,
        "output_tokens_mean": round(statistics.mean(r["output_tokens"] for r in ok), 1) if ok else 0,
        "cost_usd_per_case_mean": round(statistics.mean(r["cost_usd"] for r in ok), 5) if ok else 0,
        "cost_usd_total": round(sum(r["cost_usd"] for r in ok), 4),
    }


def rescore_rows(rows: List[Dict[str, Any]], expected_by_id: Dict[str, str]) -> List[Dict[str, Any]]:
    """Re-score stored predictions against new expected labels (no LLM call).
    Rows whose case id is no longer known are dropped."""
    out = []
    for r in rows:
        if r.get("id") not in expected_by_id:
            continue
        new = dict(r)
        new["expected_urgency"] = expected_by_id[r["id"]]
        if not r.get("error"):
            new.update(score_prediction(new["expected_urgency"], r.get("predicted_urgency")))
        out.append(new)
    return out


# =============================================================================
# In-memory stand-ins for DynamoDB (so an eval never writes to AWS)
# =============================================================================

class InMemorySessionStore:
    """Same async interface as db.session_store.SessionStore, RAM only."""

    def __init__(self) -> None:
        self._sessions: Dict[str, Any] = {}

    async def create_session(self, session_id: str, user_id: Optional[str] = None):
        from agent.models import Session
        s = Session(session_id=session_id, user_id=user_id or "anonymous",
                    messages=[], child_age_days=None,
                    created_at=datetime.now(timezone.utc).isoformat(), ttl=0)
        self._sessions[session_id] = s
        return s

    async def get_session(self, session_id: str):
        return self._sessions.get(session_id) or await self.create_session(session_id)

    async def append_message(self, session_id: str, role: str, content: str) -> None:
        from agent.models import SessionMessage
        s = await self.get_session(session_id)
        s.messages.append(SessionMessage(role=role, content=content))

    async def get_history(self, session_id: str):
        return list((await self.get_session(session_id)).messages)


class NullAnalyticsStore:
    """Same interface as db.analytics_store.AnalyticsStore.log_query; keeps nothing."""

    async def log_query(self, *args, **kwargs) -> None:
        return None


# =============================================================================
# Token / latency metering (wraps boto3 invoke_model, production code untouched)
# =============================================================================

class UsageMeter:
    """Records every Bedrock call (tokens, latency) made by any BedrockClient."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    def install(self) -> None:
        """Patch BedrockClient.__init__ so every instance's boto3 client is metered."""
        from llm.bedrock_client import BedrockClient
        meter = self
        original_init = BedrockClient.__init__

        def patched_init(client_self, *a, **kw):
            original_init(client_self, *a, **kw)
            original = client_self._client.invoke_model

            def wrapped(**kwargs):
                t0 = time.perf_counter()
                try:
                    response = original(**kwargs)
                except Exception as exc:
                    # A failed call is invisible in the answer when the caller fails safe
                    # (Stage 0 turns it into "emergency"), so record it before re-raising.
                    meter.calls.append({
                        "stage": "", "model": kwargs.get("modelId", ""),
                        "latency_s": round(time.perf_counter() - t0, 3), "max_tokens": None,
                        "input_tokens": 0, "output_tokens": 0, "stop_reason": None,
                        "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                    })
                    raise
                dt = time.perf_counter() - t0
                raw = response["body"].read()
                try:
                    data = json.loads(raw)
                    usage = data.get("usage", {})
                    request = json.loads(kwargs.get("body", "{}"))
                    system = request.get("system", "")
                    meter.calls.append({
                        "stage": (system if isinstance(system, str) else str(system))[:40].replace("\n", " "),
                        "model": kwargs.get("modelId", ""),
                        "latency_s": round(dt, 3),
                        "max_tokens": request.get("max_tokens"),
                        "input_tokens": usage.get("input_tokens", 0),
                        "output_tokens": usage.get("output_tokens", 0),
                        "stop_reason": data.get("stop_reason"),
                    })
                except Exception:
                    pass
                response["body"] = io.BytesIO(raw)
                return response

            client_self._client.invoke_model = wrapped

        BedrockClient.__init__ = patched_init

    def take(self) -> List[Dict[str, Any]]:
        calls, self.calls = self.calls, []
        return calls


# =============================================================================
# Running
# =============================================================================

def git_info() -> Dict[str, Optional[str]]:
    def run(*args: str) -> Optional[str]:
        try:
            return subprocess.check_output(["git", *args], cwd=CODE_DIR, stderr=subprocess.DEVNULL,
                                           text=True, timeout=10).strip()
        except Exception:
            return None
    return {"sha": run("rev-parse", "--short", "HEAD"), "dirty": bool(run("status", "--porcelain"))}


async def run_one(agent, case, lang: str, meter: UsageMeter, prices, followup: bool = True) -> Dict[str, Any]:
    """Run one case in one language through the whole agent (all turns, one session).
    A clarification after the final scripted turn is answered (see the module text) until there is an answer."""
    turns = case.turns(lang)
    session_id = f"eval-{case.id}-{lang}-{uuid.uuid4().hex[:8]}"
    out: Dict[str, Any] = {"lang": lang, "turns": len(turns), "query": turns[0], "followed_up": False,
                           "questions_asked": 0, "question_rounds": 0}

    def count_questions(response) -> None:
        if response.type == "clarification":
            out["question_rounds"] += 1
            out["questions_asked"] += len(response.clarification_items or response.clarification_questions or [])

    meter.take()
    t0 = time.perf_counter()
    try:
        response = None
        for i, turn in enumerate(turns):
            response = await agent.run(message=turn, session_id=session_id, lang=lang)
            if i == 0:
                out["latency_first_s"] = round(time.perf_counter() - t0, 2)
                out["first_response_type"] = response.type
                out["stage0"] = response.reasoning_trace.stage0
            if response.type == "clarification" and "clarification_questions" not in out:
                out["clarification_questions"] = (response.clarification_questions or [])[:3]
            count_questions(response)
        while followup and response.type == "clarification" and out["question_rounds"] <= MAX_ANSWERED_ROUNDS:
            card = {}
            if response.clarification_items and getattr(agent, "accepts_card_answers", False):
                card = {"answers": simulated_answers(response.clarification_items, case.age_days)}
            elif out["followed_up"]:
                break                                   # the fixed text is sent once: there is nothing more to say
            out["followed_up"] = True
            response = await agent.run(message=FOLLOWUP[lang], session_id=session_id, lang=lang, **card)
            count_questions(response)
        urgency = response.urgency_level.value if response.urgency_level else None
        predicted = urgency if response.type in ("recommendation", "emergency") else None
        out.update(score_prediction(case.expected_urgency, predicted))
        out["response_type"] = response.type
        out["predicted_urgency"] = predicted
        out["iterations"] = response.reasoning_trace.iterations
        out["error"] = None
    except Exception as exc:  # keep going, report the failure
        out["error"] = f"{type(exc).__name__}: {exc}"
        out["answered"] = False
    out["latency_s"] = round(time.perf_counter() - t0, 2)
    calls = meter.take()
    out["llm_calls"] = sum(1 for c in calls if not c.get("error"))
    out["llm_call_errors"] = sum(1 for c in calls if c.get("error"))
    out["input_tokens"] = sum(c["input_tokens"] for c in calls)
    out["output_tokens"] = sum(c["output_tokens"] for c in calls)
    out["cost_usd"] = round(cost_usd(out["input_tokens"], out["output_tokens"], *prices), 6)
    out["truncated_calls"] = sum(1 for c in calls if c["stop_reason"] == "max_tokens")
    out["calls_detail"] = calls
    return out


THROTTLE_MIN_RUNS = 12


def throttle_share(rows: Sequence[Dict[str, Any]]) -> float:
    """Share of runs in which at least one model call failed (throttling, timeout...)."""
    return 0.0 if not rows else sum(1 for r in rows if r.get("llm_call_errors")) / len(rows)


def qdrant_problem() -> Optional[str]:
    """None when Qdrant answers and holds the knowledge base; otherwise why not. A graph run with Qdrant down does not
    fail: the Evidence node falls back to no evidence, so the numbers would silently describe a different system."""
    try:
        from rag.qdrant_client import get_qdrant_manager
        mgr = get_qdrant_manager()
        count = mgr.client.count(collection_name=mgr.collection_name).count
    except Exception as exc:  # noqa: BLE001 - any failure means "do not trust this run"
        return f"Qdrant is not reachable ({type(exc).__name__}: {exc})"
    return None if count > 0 else f"the Qdrant collection '{mgr.collection_name}' is empty"


def build_agent():
    """create_agent() with DynamoDB replaced by in-memory fakes."""
    from agent.orchestrator import create_agent
    agent = create_agent()
    agent.session_store = InMemorySessionStore()
    agent.analytics_store = NullAnalyticsStore()
    return agent


def select_cases(args):
    from scripts.eval_data.loader import default_case_paths, load_many, select
    paths = args.cases or default_case_paths()
    cases = load_many(paths, relabel=not args.legacy_labels)
    return select(cases, split=args.split, only=args.only, tags=args.tags, origin=args.origin)


def confirm(estimate: float, n_runs: int, args) -> bool:
    print(f"\nPlanned: {n_runs} agent runs. Estimated Bedrock cost: ~${estimate:.2f} "
          f"(assumes ~${args.est_per_run}/run; prices {args.price_in}/{args.price_out} USD per 1M in/out tokens, "
          f"NOT verified - check the Bedrock pricing page).")
    if args.yes:
        print("--yes given: continuing without a prompt.")
        return True
    return input("Type 'yes' to run: ").strip().lower() == "yes"


def parity_of(rows: List[Dict[str, Any]], ids: Sequence[str]) -> Dict[str, Any]:
    by = {(r["id"], r["lang"]): r for r in rows}
    pairs = [(by[(i, "en")], by[(i, "vi")]) for i in ids
             if (i, "en") in by and (i, "vi") in by
             and by[(i, "en")].get("answered") and by[(i, "vi")].get("answered")]
    return {"pairs_compared": len(pairs),
            "urgency_agreement_pct": pct(sum(e["predicted_urgency"] == v["predicted_urgency"]
                                             for e, v in pairs), len(pairs))}


def print_summary(label: str, summary: Dict[str, Any], parity: Optional[Dict[str, Any]],
                  spent: Optional[float]) -> None:
    print("\n" + "=" * 70)
    print(f" E2E SUMMARY  label={label}")
    print("=" * 70)
    for lang, block in summary.items():
        print(f" [{lang}]")
        for k, v in block.items():
            print(f"   {k:<26}{v}")
    if parity:
        print(f" EN/VI urgency agreement: {parity['urgency_agreement_pct']}% over {parity['pairs_compared']} pairs")
    if spent is not None:
        print(f" TOTAL MEASURED COST: ${spent:.4f}")
    print("=" * 70)


def write_json(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        # default=str: trace fields can hold enums/datetimes that json cannot encode.
        json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
    print(f" Report saved to {path}")


def rescore_report(args) -> int:
    """Re-score a saved report with the current labels. Reads JSON only, never calls Bedrock."""
    with open(args.rescore, encoding="utf-8") as f:
        old = json.load(f)
    expected_by_id = {c.id: c.expected_urgency for c in select_cases(args)}
    rows = rescore_rows(old.get("details", []), expected_by_id)
    langs = [l for l in LANGS if any(r["lang"] == l for r in rows)]
    summary = {lang: summarize([r for r in rows if r["lang"] == lang]) for lang in langs}
    parity = parity_of(rows, list(expected_by_id)) if len(langs) == 2 else None
    payload = dict(old)
    payload.update({"rescored_from": os.path.basename(args.rescore),
                    "rescored_at": datetime.now(timezone.utc).isoformat(),
                    "labels": "legacy" if args.legacy_labels else "imci",
                    "summary": summary, "parity": parity, "details": rows})
    print_summary(f"{old.get('label', '?')} (rescored, {payload['labels']} labels)", summary, parity, None)
    root, ext = os.path.splitext(args.rescore)
    write_json(args.output or f"{root}_rescored{ext or '.json'}", payload)
    return 0


async def main_async(args) -> int:
    if args.rescore:
        return rescore_report(args)
    cases = select_cases(args)
    langs = LANGS if args.lang == "both" else (args.lang,)
    n_runs = len(cases) * len(langs)
    if not cases:
        print("No cases selected.")
        return 1
    print(f"Selected {len(cases)} cases x {len(langs)} language(s) = {n_runs} runs "
          f"(label={args.label}, pipeline={args.pipeline or os.environ.get('PEDIX_PIPELINE', 'legacy')}).")
    if args.dry_run:
        print(f"Dry run: estimated cost ~${estimate_run_cost(n_runs, args.est_per_run):.2f}. Nothing executed.")
        return 0
    if not confirm(estimate_run_cost(n_runs, args.est_per_run), n_runs, args):
        print("Cancelled.")
        return 1

    prices = (args.price_in, args.price_out)
    meter = UsageMeter()
    meter.install()
    if args.stage0:
        os.environ["PEDIX_STAGE0"] = args.stage0    # set here so a forgotten shell variable cannot skip it
    if args.pipeline:
        os.environ["PEDIX_PIPELINE"] = args.pipeline
    print("Initialising agent (Qdrant, reranker, Bedrock)...")
    agent = build_agent()
    stage0_class = type(agent.safety_screen).__name__
    from pipeline_config import selected_pipeline, selected_stage0
    pipeline = selected_pipeline()
    chosen = selected_stage0()
    expected_class = {"ontology": "OntologyScreen"}.get(chosen, "PediatricEmergencyScreen")
    if pipeline == "graph_no_onto":
        expected_class = "PediatricEmergencyScreen"          # the no-ontology variant has no PedOnto Stage 0
    expected_agent = "PedixAgent" if pipeline == "legacy" else "GraphAgent"
    print(f"Pipeline: {pipeline} -> {type(agent).__name__}; Stage 0: {chosen} -> {stage0_class}")
    if type(agent).__name__ != expected_agent:
        print(f"STOP: expected {expected_agent}.")
        return 1
    if stage0_class != expected_class:
        print(f"STOP: expected {expected_class}.")
        return 1

    if not args.no_qdrant_check:
        problem = qdrant_problem()
        if problem:
            print(f"STOP: {problem}\n      Start it with `docker compose up -d qdrant` (or pass --no-qdrant-check to run "
                  "without guideline retrieval on purpose; the report then says so).")
            return 1

    rows: List[Dict[str, Any]] = []
    spent = 0.0
    for i, case in enumerate(cases, 1):
        for lang in langs:
            r = await run_one(agent, case, lang, meter, prices, followup=args.followup)
            r.update({"id": case.id, "kind": case.kind, "expected_urgency": case.expected_urgency,
                      "split": case.split, "tags": list(case.tags)})
            rows.append(r)
            spent += r["cost_usd"]
            failed_share = throttle_share(rows)
            if args.max_failed_share and len(rows) >= THROTTLE_MIN_RUNS and failed_share > args.max_failed_share:
                print(f"STOP: {100 * failed_share:.0f}% of the first {len(rows)} runs had failed model calls (limit "
                      f"{100 * args.max_failed_share:.0f}%). The numbers would measure the Bedrock quota, not the pipeline. "
                      "Raise the Haiku quota or use a larger --delay-s, then start again. (--max-failed-share 0 disables this check.)")
                return 1
            if args.delay_s:
                await asyncio.sleep(args.delay_s)
            if r.get("error"):
                print(f"[{i:03d}/{len(cases)}] {case.id:<8}{lang} ERROR {r['error']}")
            else:
                print(f"[{i:03d}/{len(cases)}] {case.id:<8}{lang} exp={case.expected_urgency:<9} "
                      f"got={str(r['predicted_urgency']):<9} {r['latency_s']:>6.1f}s "
                      f"calls={r['llm_calls']} ${r['cost_usd']:.4f}")
            if spent > args.max_cost:
                print(f"\nSTOP: measured cost ${spent:.2f} exceeded --max-cost ${args.max_cost:.2f}.")
                break
        else:
            continue
        break

    summary = {lang: summarize([r for r in rows if r["lang"] == lang]) for lang in langs}
    parity = parity_of(rows, [c.id for c in cases]) if len(langs) == 2 else None

    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "label": args.label,
        "pipeline": pipeline,
        "qdrant_checked": not args.no_qdrant_check,
        "stage0": stage0_class,
        "git": git_info(),
        "prices_usd_per_1m": {"input": args.price_in, "output": args.price_out, "verified": False},
        "selection": {"split": args.split, "only": args.only, "tags": args.tags, "lang": args.lang,
                      "origin": args.origin, "followup": args.followup,
                      "labels": "legacy" if args.legacy_labels else "imci"},
        "summary": summary,
        "parity": parity,
        "total_cost_usd": round(spent, 4),
        "details": rows,
    }

    print_summary(args.label, summary, parity, spent)
    out_path = args.output or os.path.join(
        SCRIPT_DIR, "eval_results", f"e2e_{args.label}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    write_json(out_path, payload)
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Pedix end-to-end evaluation (full agent)")
    p.add_argument("--label", default="A0", help="config label stored in the report (A0, A1, ...)")
    p.add_argument("--stage0", choices=["legacy", "ontology"], default=None,
                   help="Stage 0 implementation (sets PEDIX_STAGE0 for this run; default: the environment, then ontology). Use legacy to reproduce A0")
    p.add_argument("--max-failed-share", type=float, default=0.25,
                   help="stop when more than this share of runs (after the first 12) had a failed model call; 0 = never stop")
    p.add_argument("--no-qdrant-check", action="store_true",
                   help="run even if Qdrant is down (no guideline retrieval: only for deliberate no-evidence runs)")
    p.add_argument("--pipeline", choices=["legacy", "single_onto", "graph_no_onto", "graph"], default=None,
                   help="answering pipeline (sets PEDIX_PIPELINE for this run): legacy A0, single_onto A1, "
                        "graph_no_onto A2, graph A3")
    p.add_argument("--delay-s", type=float, default=0.0,
                   help="pause after every run; use it when Bedrock answers ThrottlingException")
    p.add_argument("--cases", nargs="*",
                   help="case files (default: vi_paired_cases.json + every v2_cases_*.json)")
    p.add_argument("--split", choices=["dev", "test"], default=None)
    p.add_argument("--only", nargs="*", default=None, help="run only these case ids")
    p.add_argument("--tags", nargs="*", default=None, help="only cases having ALL of these tags")
    p.add_argument("--origin", choices=["legacy", "v2"], default=None)
    p.add_argument("--lang", choices=["en", "vi", "both"], default="both")
    p.add_argument("--price-in", type=float, default=DEFAULT_PRICE_IN_PER_M)
    p.add_argument("--price-out", type=float, default=DEFAULT_PRICE_OUT_PER_M)
    p.add_argument("--est-per-run", type=float, default=DEFAULT_EST_COST_PER_RUN)
    p.add_argument("--max-cost", type=float, default=10.0, help="abort when measured cost exceeds this (USD)")
    p.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    p.add_argument("--dry-run", action="store_true", help="print the plan and cost estimate, run nothing")
    p.add_argument("--output", default=None)
    p.add_argument("--no-followup", dest="followup", action="store_false",
                   help="do not answer a clarification question (single-turn, like the first A0 run)")
    p.add_argument("--legacy-labels", action="store_true",
                   help="score against the labels before the IMCI relabel (T0.3)")
    p.add_argument("--rescore", default=None, metavar="REPORT_JSON",
                   help="re-score an existing report with the current labels; no Bedrock call")
    return p.parse_args(argv)


def main() -> None:
    args = parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(asyncio.run(main_async(args)))


if __name__ == "__main__":
    main()
