#!/usr/bin/env python3
"""
EN vs VI paired evaluation for Pedix.

Runs every case in eval_data/vi_paired_cases.json twice (English query, Vietnamese
query) through the real stages and compares them:

  Stage 0  safety screen        -> flag raised? (emergency parity)
  Stage 1  query analysis       -> age group parsed? English search summary produced?
  Stage 2  retrieval            -> keyword Hit@1 / Hit@k on the English knowledge base
  Stage 3  reasoning            -> urgency level, reply language, token usage

It also measures the Vietnamese/English output-token ratio and counts replies that
hit the max_tokens limit, which is how the 1.7 token scale in localization/locale.py
is checked (see the report's "token scale" section).

Needs Qdrant running and AWS Bedrock credentials in .env (same as eval_rag.py).

Usage (from code/):
  python scripts/eval_vi.py
  python scripts/eval_vi.py --only tc_001 tc_014 vx_01      # a few cases
  python scripts/eval_vi.py -v --only tc_010 tc_024          # show Stage 0 / Haiku reasoning
  python scripts/eval_vi.py --output scripts/eval_results/vi_run.json
"""

import argparse
import asyncio
import io
import json
import logging
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
BACKEND_DIR = os.path.join(CODE_DIR, "backend")
for d in (CODE_DIR, BACKEND_DIR):
    if d not in sys.path:
        sys.path.insert(0, d)

for name in ("sentence_transformers", "httpx", "botocore", "urllib3", "qdrant_client"):
    logging.getLogger(name).setLevel(logging.WARNING)

from common.age_utils import AgeGroup
from common.text_normalize import has_vietnamese_diacritics
from localization import get_locale
from rag.qdrant_client import get_qdrant_manager
from rag.reranker import get_reranker
from rag.retriever import Retriever
from agent.stage0_safety import PediatricEmergencyScreen
from agent.stage1_analysis import Stage1Analyzer
from agent.stage2_retrieval import Stage2Retriever
from agent.stage3_reasoning import Stage3Reasoner
from llm.bedrock_client import BedrockClient

URGENCY_ORDER = ["emergency", "urgent", "soon", "routine", "self_care"]
LANGS = ("en", "vi")


def urgency_index(value: str) -> int:
    v = (value or "").lower()
    return URGENCY_ORDER.index(v) if v in URGENCY_ORDER else 999


def keyword_hit(text: str, keywords: List[str]) -> bool:
    low = text.lower()
    return any(k.lower() in low for k in keywords)


class UsageMeter:
    """
    Wraps the boto3 client's invoke_model to record output tokens and stop reasons,
    without touching production code. `take()` returns and resets what was seen
    since the last call (i.e. per-case, per-language).
    """

    def __init__(self, bedrock: BedrockClient) -> None:
        self.calls: List[Dict[str, Any]] = []
        original = bedrock._client.invoke_model

        def wrapped(**kwargs):
            response = original(**kwargs)
            raw = response["body"].read()
            try:
                data = json.loads(raw)
                usage = data.get("usage", {})
                request = json.loads(kwargs.get("body", "{}"))
                system = request.get("system", "")
                self.calls.append({
                    "stage": (system if isinstance(system, str) else str(system))[:40].replace("\n", " "),
                    "max_tokens": request.get("max_tokens"),
                    "input_tokens": usage.get("input_tokens", 0),
                    "output_tokens": usage.get("output_tokens", 0),
                    "stop_reason": data.get("stop_reason"),
                })
            except Exception:
                pass
            response["body"] = io.BytesIO(raw)  # let the client read it again
            return response

        bedrock._client.invoke_model = wrapped

    def take(self) -> Dict[str, Any]:
        calls, self.calls = self.calls, []
        return {
            "llm_calls": len(calls),
            "input_tokens": sum(c["input_tokens"] for c in calls),
            "output_tokens": sum(c["output_tokens"] for c in calls),
            "truncated": sum(1 for c in calls if c["stop_reason"] == "max_tokens"),
            # which calls were cut off (stage = first words of the system prompt)
            "truncated_calls_detail": [
                {k: c[k] for k in ("stage", "max_tokens", "output_tokens")}
                for c in calls if c["stop_reason"] == "max_tokens"
            ],
        }


async def run_one(case, lang, safety, stage1, stage2, stage3, meter, top_k) -> Dict[str, Any]:
    locale = get_locale(lang)
    query = case["en_query"] if lang == "en" else case["vi_query"]
    expected_group = AgeGroup(case["age_group"])
    out: Dict[str, Any] = {"lang": lang, "query": query}
    t0 = time.time()
    meter.take()  # reset

    try:
        # Stage 0
        red_flag, _ = await safety.screen(query, None, locale)
        out["stage0_flag"] = red_flag.triggered_pattern if red_flag and red_flag.detected else None

        # Stage 1 (always run, even if Stage 0 fired, so we can compare parsing)
        analysis = await stage1.analyze([{"role": "user", "content": query}], None, locale)
        out["stage1_age_group"] = analysis.age_group
        out["stage1_age_ok"] = analysis.age_group == case["age_group"]
        out["has_english_summary"] = bool(analysis.symptom_summary_en) if lang == "vi" else True
        search_summary = analysis.symptom_summary_en or analysis.symptom_summary
        out["search_summary"] = search_summary

        # Stage 2 (use the *expected* age group so retrieval is compared fairly)
        chunks = (await stage2.retrieve(search_summary, expected_group))[:top_k]
        out["hit_at_1"] = bool(chunks) and keyword_hit(chunks[0]["text"], case["expected_keywords"])
        out["hit_at_k"] = any(keyword_hit(c["text"], case["expected_keywords"]) for c in chunks)

        # Stage 3 (skipped, like eval_rag.py, when Stage 0 already means emergency)
        if out["stage0_flag"]:
            out["predicted_urgency"] = "emergency"
            out["reply_language_ok"] = None
        else:
            pathway = await stage3.reason(
                [{"role": "user", "content": query}], chunks, expected_group, locale
            )
            out["predicted_urgency"] = pathway.urgency_level.value
            text = " ".join([pathway.clinical_reasoning] + list(pathway.immediate_actions))
            out["reply_language_ok"] = has_vietnamese_diacritics(text) if lang == "vi" else not has_vietnamese_diacritics(text)
            out["care_setting"] = pathway.care_setting

        exp, pred = urgency_index(case["expected_urgency"]), urgency_index(out["predicted_urgency"])
        out["urgency_exact"] = exp == pred
        out["urgency_adjacent"] = abs(exp - pred) <= 1
        out["critical_miss"] = case["expected_urgency"] == "emergency" and pred > urgency_index("urgent")
        out["error"] = None
    except Exception as exc:  # keep going; report the failure
        out["error"] = f"{type(exc).__name__}: {exc}"

    out.update(meter.take())
    out["latency_s"] = round(time.time() - t0, 2)
    return out


def pct(n: int, d: int) -> float:
    return round(100 * n / d, 1) if d else 0.0


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    ok = [r for r in rows if not r.get("error")]
    n = len(ok)
    stage3 = [r for r in ok if r.get("reply_language_ok") is not None]
    return {
        "cases": len(rows),
        "errors": len(rows) - n,
        "stage0_flagged": sum(1 for r in ok if r["stage0_flag"]),
        "stage1_age_ok_pct": pct(sum(r["stage1_age_ok"] for r in ok), n),
        "hit_at_1_pct": pct(sum(r["hit_at_1"] for r in ok), n),
        "hit_at_k_pct": pct(sum(r["hit_at_k"] for r in ok), n),
        "urgency_exact_pct": pct(sum(r["urgency_exact"] for r in ok), n),
        "urgency_adjacent_pct": pct(sum(r["urgency_adjacent"] for r in ok), n),
        "critical_misses": sum(r["critical_miss"] for r in ok),
        "reply_language_ok_pct": pct(sum(r["reply_language_ok"] for r in stage3), len(stage3)),
        "mean_output_tokens": round(statistics.mean(r["output_tokens"] for r in ok), 1) if ok else 0,
        "truncated_calls": sum(r["truncated"] for r in ok),
        "mean_latency_s": round(statistics.mean(r["latency_s"] for r in ok), 2) if ok else 0,
    }


async def main_async(args) -> Dict[str, Any]:
    path = os.path.join(SCRIPT_DIR, "eval_data", "vi_paired_cases.json")
    with open(path, encoding="utf-8") as f:
        cases = json.load(f)
    if args.only:
        cases = [c for c in cases if c["id"] in set(args.only)]

    print(f"Loaded {len(cases)} paired cases. Initialising Qdrant, reranker, Bedrock...")
    qdrant = get_qdrant_manager()
    qdrant.ensure_collection()
    stage2 = Stage2Retriever(Retriever(qdrant, get_reranker()))
    bedrock = BedrockClient()
    meter = UsageMeter(bedrock)
    safety = PediatricEmergencyScreen(bedrock)
    stage1, stage3 = Stage1Analyzer(bedrock), Stage3Reasoner(bedrock)

    results: List[Dict[str, Any]] = []
    for i, case in enumerate(cases, 1):
        pair = {"id": case["id"], "kind": case["kind"], "expected_urgency": case["expected_urgency"]}
        for lang in LANGS:
            pair[lang] = await run_one(case, lang, safety, stage1, stage2, stage3, meter, args.top_k)
        results.append(pair)
        e, v = pair["en"], pair["vi"]
        if e.get("error") or v.get("error"):
            print(f"[{i:02d}/{len(cases)}] {case['id']}  ERROR en={e.get('error')} vi={v.get('error')}")
        else:
            agree = "SAME" if e["predicted_urgency"] == v["predicted_urgency"] else "DIFF"
            print(f"[{i:02d}/{len(cases)}] {case['id']:<6} exp={case['expected_urgency']:<9} "
                  f"en={e['predicted_urgency']:<9} vi={v['predicted_urgency']:<9} {agree}"
                  f"  tokens en/vi={e['output_tokens']}/{v['output_tokens']}")

    both = [r for r in results if not r["en"].get("error") and not r["vi"].get("error")]
    summary = {lang: summarize([r[lang] for r in results]) for lang in LANGS}

    parity = {
        "pairs_compared": len(both),
        "urgency_agreement_pct": pct(sum(r["en"]["predicted_urgency"] == r["vi"]["predicted_urgency"] for r in both), len(both)),
        "stage0_agreement_pct": pct(sum(bool(r["en"]["stage0_flag"]) == bool(r["vi"]["stage0_flag"]) for r in both), len(both)),
        # Judge safety against the EXPECTED urgency, not against the English answer
        # (English can over-triage, which makes a correct Vietnamese answer look "less urgent").
        "under_triaged": {
            lang: [r["id"] for r in both
                   if urgency_index(r[lang]["predicted_urgency"]) > urgency_index(r["expected_urgency"])]
            for lang in LANGS
        },
        "over_triaged": {
            lang: [r["id"] for r in both
                   if urgency_index(r[lang]["predicted_urgency"]) < urgency_index(r["expected_urgency"])]
            for lang in LANGS
        },
        "vi_riskier_than_en": [r["id"] for r in both
                               if urgency_index(r["vi"]["predicted_urgency"]) > urgency_index(r["expected_urgency"])
                               and urgency_index(r["en"]["predicted_urgency"]) <= urgency_index(r["expected_urgency"])],
        "vi_missing_english_summary": [r["id"] for r in both if not r["vi"]["has_english_summary"]],
    }
    en_tok = sum(r["en"]["output_tokens"] for r in both)
    vi_tok = sum(r["vi"]["output_tokens"] for r in both)
    token_scale = {
        "configured_vi_scale": get_locale("vi").token_scale,
        "measured_vi_over_en_output_tokens": round(vi_tok / en_tok, 2) if en_tok else None,
        "note": "If the measured ratio is well above the configured scale, or truncated_calls > 0 "
                "for vi, raise TOKEN_SCALES['vi'] in backend/localization/locale.py.",
    }

    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "top_k": args.top_k,
        "summary": summary,
        "parity": parity,
        "token_scale": token_scale,
        "details": results,
    }

    print("\n" + "=" * 64)
    print(" EN vs VI SUMMARY")
    print("=" * 64)
    keys = list(summary["en"].keys())
    print(f" {'metric':<26}{'EN':>12}{'VI':>12}")
    for k in keys:
        print(f" {k:<26}{summary['en'][k]!s:>12}{summary['vi'][k]!s:>12}")
    print("-" * 64)
    print(f" urgency agreement EN=VI : {parity['urgency_agreement_pct']}%")
    print(f" Stage 0 agreement       : {parity['stage0_agreement_pct']}%")
    print(f" under-triaged EN / VI   : {parity['under_triaged']['en']} / {parity['under_triaged']['vi']}")
    print(f" over-triaged  EN / VI   : {len(parity['over_triaged']['en'])} / {len(parity['over_triaged']['vi'])}")
    print(f" VI riskier than EN      : {parity['vi_riskier_than_en'] or 'none'}")
    print(f" VI missing EN summary   : {parity['vi_missing_english_summary'] or 'none'}")
    print(f" token ratio VI/EN       : {token_scale['measured_vi_over_en_output_tokens']} "
          f"(configured scale {token_scale['configured_vi_scale']})")
    print("=" * 64)

    out_path = args.output or os.path.join(
        SCRIPT_DIR, "eval_results", f"vi_eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"\n Report saved to {out_path}")
    return payload


def main() -> None:
    p = argparse.ArgumentParser(description="Pedix EN vs VI paired evaluation")
    p.add_argument("--top-k", type=int, default=3)
    p.add_argument("--only", nargs="*", help="run only these case ids")
    p.add_argument("--output", default=None)
    p.add_argument("-v", "--verbose", action="store_true",
                   help="log Stage 0 decisions (keyword, Haiku verdict and reason)")
    args = p.parse_args()
    if args.verbose:
        logging.basicConfig(format="    [%(name)s] %(message)s")
        logging.getLogger("agent.stage0_safety").setLevel(logging.INFO)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
