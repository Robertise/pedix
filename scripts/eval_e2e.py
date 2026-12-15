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


def pct(n: int, d: int) -> float:
    return round(100 * n / d, 1) if d else 0.0


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate per-run rows (one language) into the headline metrics."""
    ok = [r for r in rows if not r.get("error")]
    answered = [r for r in ok if r.get("answered")]
    n_ans = len(answered)
    lat = [r["latency_s"] for r in ok]
    return {
        "runs": len(rows),
        "errors": len(rows) - len(ok),
        "answered": n_ans,
        "clarification_or_other": len(ok) - n_ans,
        "urgency_exact_pct": pct(sum(r["urgency_exact"] for r in answered), n_ans),
        "urgency_adjacent_pct": pct(sum(r["urgency_adjacent"] for r in answered), n_ans),
        "over_triage": sum(r["over_triage"] for r in answered),
        "under_triage": sum(r["under_triage"] for r in answered),
        "critical_misses": sum(r["critical_miss"] for r in answered),
        "latency_p50_s": round(percentile(lat, 50), 2),
        "latency_p95_s": round(percentile(lat, 95), 2),
        "llm_calls_mean": round(statistics.mean(r["llm_calls"] for r in ok), 2) if ok else 0,
        "input_tokens_mean": round(statistics.mean(r["input_tokens"] for r in ok), 1) if ok else 0,
        "output_tokens_mean": round(statistics.mean(r["output_tokens"] for r in ok), 1) if ok else 0,
        "cost_usd_per_case_mean": round(statistics.mean(r["cost_usd"] for r in ok), 5) if ok else 0,
        "cost_usd_total": round(sum(r["cost_usd"] for r in ok), 4),
    }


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
                response = original(**kwargs)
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


async def run_one(agent, case, lang: str, meter: UsageMeter, prices) -> Dict[str, Any]:
    """Run one case in one language through the whole agent (all turns, one session)."""
    turns = case.turns(lang)
    session_id = f"eval-{case.id}-{lang}-{uuid.uuid4().hex[:8]}"
    out: Dict[str, Any] = {"lang": lang, "turns": len(turns), "query": turns[0]}
    meter.take()
    t0 = time.perf_counter()
    try:
        response = None
        for turn in turns:
            response = await agent.run(message=turn, session_id=session_id, lang=lang)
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
    out["llm_calls"] = len(calls)
    out["input_tokens"] = sum(c["input_tokens"] for c in calls)
    out["output_tokens"] = sum(c["output_tokens"] for c in calls)
    out["cost_usd"] = round(cost_usd(out["input_tokens"], out["output_tokens"], *prices), 6)
    out["truncated_calls"] = sum(1 for c in calls if c["stop_reason"] == "max_tokens")
    out["calls_detail"] = calls
    return out


def build_agent():
    """create_agent() with DynamoDB replaced by in-memory fakes."""
    from agent.orchestrator import create_agent
    agent = create_agent()
    agent.session_store = InMemorySessionStore()
    agent.analytics_store = NullAnalyticsStore()
    return agent


def select_cases(args):
    from scripts.eval_data.loader import load_many, select
    paths = args.cases or [os.path.join(SCRIPT_DIR, "eval_data", "vi_paired_cases.json")]
    cases = load_many(paths)
    return select(cases, split=args.split, only=args.only, tags=args.tags, origin=args.origin)


def confirm(estimate: float, n_runs: int, args) -> bool:
    print(f"\nPlanned: {n_runs} agent runs. Estimated Bedrock cost: ~${estimate:.2f} "
          f"(assumes ~${args.est_per_run}/run; prices {args.price_in}/{args.price_out} USD per 1M in/out tokens, "
          f"NOT verified - check the Bedrock pricing page).")
    if args.yes:
        print("--yes given: continuing without a prompt.")
        return True
    return input("Type 'yes' to run: ").strip().lower() == "yes"


async def main_async(args) -> int:
    cases = select_cases(args)
    langs = LANGS if args.lang == "both" else (args.lang,)
    n_runs = len(cases) * len(langs)
    if not cases:
        print("No cases selected.")
        return 1
    print(f"Selected {len(cases)} cases x {len(langs)} language(s) = {n_runs} runs "
          f"(label={args.label}, pipeline={os.environ.get('PEDIX_PIPELINE', 'legacy')}).")
    if args.dry_run:
        print(f"Dry run: estimated cost ~${estimate_run_cost(n_runs, args.est_per_run):.2f}. Nothing executed.")
        return 0
    if not confirm(estimate_run_cost(n_runs, args.est_per_run), n_runs, args):
        print("Cancelled.")
        return 1

    prices = (args.price_in, args.price_out)
    meter = UsageMeter()
    meter.install()
    print("Initialising agent (Qdrant, reranker, Bedrock)...")
    agent = build_agent()

    rows: List[Dict[str, Any]] = []
    spent = 0.0
    for i, case in enumerate(cases, 1):
        for lang in langs:
            r = await run_one(agent, case, lang, meter, prices)
            r.update({"id": case.id, "kind": case.kind, "expected_urgency": case.expected_urgency,
                      "split": case.split, "tags": list(case.tags)})
            rows.append(r)
            spent += r["cost_usd"]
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
    both = [c.id for c in cases]
    parity = None
    if len(langs) == 2:
        by = {(r["id"], r["lang"]): r for r in rows}
        pairs = [(by[(i, "en")], by[(i, "vi")]) for i in both
                 if (i, "en") in by and (i, "vi") in by
                 and by[(i, "en")].get("answered") and by[(i, "vi")].get("answered")]
        parity = {"pairs_compared": len(pairs),
                  "urgency_agreement_pct": pct(sum(e["predicted_urgency"] == v["predicted_urgency"]
                                                   for e, v in pairs), len(pairs))}

    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "label": args.label,
        "pipeline": os.environ.get("PEDIX_PIPELINE", "legacy"),
        "git": git_info(),
        "prices_usd_per_1m": {"input": args.price_in, "output": args.price_out, "verified": False},
        "selection": {"split": args.split, "only": args.only, "tags": args.tags, "lang": args.lang},
        "summary": summary,
        "parity": parity,
        "total_cost_usd": round(spent, 4),
        "details": rows,
    }

    print("\n" + "=" * 70)
    print(f" E2E SUMMARY  label={args.label}")
    print("=" * 70)
    for lang in langs:
        print(f" [{lang}]")
        for k, v in summary[lang].items():
            print(f"   {k:<26}{v}")
    if parity:
        print(f" EN/VI urgency agreement: {parity['urgency_agreement_pct']}% over {parity['pairs_compared']} pairs")
    print(f" TOTAL MEASURED COST: ${spent:.4f}")
    print("=" * 70)

    out_path = args.output or os.path.join(
        SCRIPT_DIR, "eval_results", f"e2e_{args.label}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f" Report saved to {out_path}")
    return 0


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Pedix end-to-end evaluation (full agent)")
    p.add_argument("--label", default="A0", help="config label stored in the report (A0, A1, ...)")
    p.add_argument("--cases", nargs="*", help="case files (default: vi_paired_cases.json)")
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
