#!/usr/bin/env python3
"""
Retrieval evaluation for the graph retriever (task T2.5b).

Question: does reading the parent's message with the ontology find better guideline chunks than
plain vector search, especially for Vietnamese? Four variants (R0 to R3, see backend/rag/graph_retriever.py)
run on the 30 EN/VI pairs of scripts/eval_data/vi_paired_cases.json: 4 variants x 60 queries = 240 searches.

Relevance labels come from pooling (the standard TREC method): the top 5 of every variant, in both
languages, are merged per case, shuffled and judged blind (nobody knows which variant found a chunk).

    python scripts/eval_retrieval.py --pool                      # needs Qdrant and the two models; 0 USD
        -> scripts/out/retrieval/{runs.json, pool_items.jsonl, pool_key.json, spot_check.jsonl}
    (judge pool_items.jsonl: write grades.json  {"grades": {item_id: {"g": 0|1|2, "why": "..."}}})
    python scripts/eval_retrieval.py --build-qrels scripts/out/retrieval/grades.json
        -> scripts/eval_data/rag_qrels_v1.json (ids, grades and reasons; no chunk text)
    python scripts/eval_retrieval.py --score [--spot-answers scripts/out/retrieval/spot_check_answers.jsonl]
        -> scripts/reports/retrieval_eval.md (aggregate numbers only)

Grades: 2 answers the case's main question for this age; 1 same topic but does not answer it
(wrong age, hospital dose tables only); 0 unrelated. Chunk text stays under scripts/out/ (gitignored).
Only `--pool` imports the models; scoring and the metrics are plain Python and are unit-tested.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import statistics
import sys
from collections import Counter
from typing import Any, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
BACKEND_DIR = os.path.join(CODE_DIR, "backend")
for _d in (CODE_DIR, BACKEND_DIR):
    if _d not in sys.path:
        sys.path.insert(0, _d)

VARIANTS = ("R0", "R1", "R2", "R3")
LANGS = ("en", "vi")
CASES_PATH = os.path.join(SCRIPT_DIR, "eval_data", "vi_paired_cases.json")
OUT_DIR = os.path.join(SCRIPT_DIR, "out", "retrieval")
QRELS_PATH = os.path.join(SCRIPT_DIR, "eval_data", "rag_qrels_v1.json")
REPORT_PATH = os.path.join(SCRIPT_DIR, "reports", "retrieval_eval.md")

POOL_DEPTH = 5          # top of every variant that gets judged
METRIC_DEPTH = 3        # what the LLM receives
SEED = 20261217
BOOTSTRAP_ROUNDS = 10_000
# middle of each age group, used when a message does not say the age (as in tc_001: "10-day-old" it does)
GROUP_MID_DAYS = {"newborn": 14, "young_infant": 60, "infant": 240, "toddler": 730, "preschool": 1460}
# neighbouring variants: the difference between them is the value of the part that was added
COMPARISONS = (("R1", "R0", "concept query (B)"), ("R2", "R1", "chunks tagged with the concepts (C)"),
               ("R3", "R2", "graph expansion"), ("R3", "R0", "everything"))


# ---------------------------------------------------------------------------------------------------
# metrics (pure functions)
# ---------------------------------------------------------------------------------------------------

def dcg(grades: list[int]) -> float:
    return sum(g / math.log2(rank + 1) for rank, g in enumerate(grades, start=1))


def ndcg_at(returned: list[int], judged: list[int], k: int = METRIC_DEPTH) -> Optional[float]:
    """nDCG@k with the grades as gains. `returned` = grades of the chunks in the order returned,
    `judged` = grades of every chunk judged for the case (the ideal ranking). None when nothing
    relevant exists for the case."""
    ideal = dcg(sorted(judged, reverse=True)[:k])
    if ideal == 0:
        return None
    return dcg((returned + [0] * k)[:k]) / ideal


def jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa | sb else 1.0


def percentile(values: list[float], pct: float) -> float:
    """Linear interpolation, like numpy.percentile."""
    if not values:
        return 0.0
    xs = sorted(values)
    pos = (len(xs) - 1) * pct / 100
    lo = math.floor(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else float("nan")


def bootstrap_ci(diffs: list[float], rounds: int = BOOTSTRAP_ROUNDS, seed: int = SEED) -> tuple[float, float, float]:
    """Mean of per-case differences with a 95% bootstrap interval (cases resampled with replacement)."""
    if not diffs:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(rounds))
    return mean(diffs), means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]


def verdict(lo: float, hi: float) -> str:
    if math.isnan(lo):
        return "no data"
    if lo > 0:
        return "better"
    if hi < 0:
        return "worse"
    return "inconclusive"


def gap_closed(r0_en: list[float], r0_vi: list[float], rx_vi: list[float], rounds: int = BOOTSTRAP_ROUNDS,
               seed: int = SEED) -> tuple[Optional[float], float, float]:
    """Share of the gap between Vietnamese and English plain search that a variant closes on Vietnamese:
    (RX_vi - R0_vi) / (R0_en - R0_vi), per-case lists aligned. Interval by bootstrap over cases.
    The point value is None when the gap itself is below 0.02 (the ratio would mean nothing)."""
    n = len(r0_en)
    if n == 0:
        return None, float("nan"), float("nan")

    def ratio(idx: list[int]) -> Optional[float]:
        gap = mean([r0_en[i] - r0_vi[i] for i in idx])
        if abs(gap) < 0.02:
            return None
        return mean([rx_vi[i] - r0_vi[i] for i in idx]) / gap

    point = ratio(list(range(n)))
    rng = random.Random(seed)
    samples = sorted(v for v in (ratio(rng.choices(range(n), k=n)) for _ in range(rounds)) if v is not None)
    if len(samples) < rounds // 2:
        return point, float("nan"), float("nan")
    return point, samples[int(0.025 * len(samples))], samples[int(0.975 * len(samples)) - 1]


def cohens_kappa(a: list[int], b: list[int]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[g] * cb[g] for g in set(a) | set(b)) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


# ---------------------------------------------------------------------------------------------------
# pooling and labels (pure functions)
# ---------------------------------------------------------------------------------------------------

def item_id(case_id: str, chunk_id: str, seed: int = SEED) -> str:
    return hashlib.sha256(f"{seed}:{case_id}:{chunk_id}".encode()).hexdigest()[:10]


def build_pool(runs: list[dict], cases: dict[str, dict], chunk_texts: dict[str, dict], seed: int = SEED,
               depth: int = POOL_DEPTH) -> tuple[list[dict], dict[str, list[str]]]:
    """Merge the top `depth` chunks of every run per case. Returns the blind items and the key.

    An item has the case's English query, the age group and the chunk text, never the variant, the
    language of the query that found it, a score, or a concept tag. Order is shuffled with `seed`.
    """
    pooled: dict[str, set[str]] = {}
    for run in runs:
        pooled.setdefault(run["case_id"], set()).update(run["top"][:depth])
    items, key = [], {}
    for case_id in sorted(pooled):
        for chunk_id in sorted(pooled[case_id]):
            iid = item_id(case_id, chunk_id, seed)
            key[iid] = [case_id, chunk_id]
            chunk = chunk_texts[chunk_id]
            items.append({"item_id": iid, "case_id": case_id, "case_query": cases[case_id]["en_query"],
                          "age_group": cases[case_id]["age_group"], "source": chunk.get("source_authority", ""),
                          "text": chunk["text"]})
    random.Random(seed).shuffle(items)
    return items, key


def sample_spot_check(items: list[dict], n: int, seed: int = SEED) -> list[dict]:
    chosen = random.Random(seed + 1).sample(items, min(n, len(items)))
    return [{**it, "user_grade": None} for it in chosen]


def collection_fingerprint(chunk_ids: list[str]) -> dict:
    ids = sorted(chunk_ids)
    return {"points": len(ids), "ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest()[:16]}


def build_qrels(grades: dict[str, dict], key: dict[str, list[str]], fingerprint: dict) -> dict:
    missing = sorted(set(key) - set(grades))
    if missing:
        raise ValueError(f"{len(missing)} pool items have no grade, for example {missing[:3]}")
    extra = sorted(set(grades) - set(key))
    if extra:
        raise ValueError(f"grades for items that are not in the pool: {extra[:3]}")
    judged: dict[str, dict[str, dict]] = {}
    for iid, (case_id, chunk_id) in sorted(key.items()):
        g = grades[iid]
        if g["g"] not in (0, 1, 2):
            raise ValueError(f"grade of {iid} must be 0, 1 or 2, not {g['g']!r}")
        judged.setdefault(case_id, {})[chunk_id] = {"g": g["g"], "why": g.get("why", "")}
    return {"version": 1, "scale": {"2": "answers the case's main question for this age",
                                    "1": "same topic, does not answer it", "0": "unrelated"},
            "collection": fingerprint, "judged": judged}


# ---------------------------------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------------------------------

def score(runs_doc: dict, qrels: dict, spot: Optional[list[tuple[int, int]]] = None) -> dict:
    """Every number of the report. `spot` = (user grade, qrels grade) pairs from the spot check."""
    if runs_doc["meta"]["collection"] != qrels["collection"]:
        raise ValueError("the labels were made for another version of the knowledge base: "
                         f"runs {runs_doc['meta']['collection']} vs labels {qrels['collection']}. Re-run --pool.")
    judged = qrels["judged"]
    by_key = {(r["case_id"], r["lang"], r["variant"]): r for r in runs_doc["runs"]}
    cases = sorted({r["case_id"] for r in runs_doc["runs"]})
    out: dict[str, Any] = {"cases": len(cases), "judged_pairs": sum(len(v) for v in judged.values()),
                           "unjudged_returned": 0, "cells": {}, "per_case": {}, "jaccard": {}, "diffs": {}}

    def grades_of(case: str, ids: list[str]) -> list[int]:
        got = []
        for cid in ids:
            entry = judged.get(case, {}).get(cid)
            if entry is None:
                out["unjudged_returned"] += 1
            got.append(entry["g"] if entry else 0)
        return got

    ndcg: dict[tuple[str, str], dict[str, float]] = {}
    for variant in VARIANTS:
        for lang in LANGS:
            per_case, hits, kw, lat, steps = {}, {}, [], [], {}
            for case in cases:
                run = by_key[(case, lang, variant)]
                top = run["top"][:METRIC_DEPTH]
                all_grades = [e["g"] for e in judged.get(case, {}).values()]
                got = grades_of(case, top)
                value = ndcg_at(got, all_grades)
                if value is not None:
                    per_case[case] = value
                if 2 in all_grades:
                    hits[case] = float(2 in got)
                kw.append(float(run.get("keyword_hit3", False)))
                lat.append(run["timings_ms"]["total"])
                for step, ms in run["timings_ms"].items():
                    steps.setdefault(step, []).append(ms)
            ndcg[(variant, lang)] = per_case
            out["per_case"][f"{variant}/{lang}"] = per_case
            out["cells"][f"{variant}/{lang}"] = {
                "ndcg3": mean(list(per_case.values())), "ndcg_cases": len(per_case),
                "hit3": mean(list(hits.values())), "hit_cases": len(hits),
                "keyword_hit3": mean(kw),
                "lat_p50": percentile(lat, 50), "lat_p95": percentile(lat, 95),
                "steps_p50": {s: percentile(v, 50) for s, v in steps.items()},
                "fell_back": sum(by_key[(c, lang, variant)].get("fell_back", False) for c in cases)}
    for variant in VARIANTS:
        out["jaccard"][variant] = mean([jaccard(by_key[(c, "en", variant)]["top"][:METRIC_DEPTH],
                                                by_key[(c, "vi", variant)]["top"][:METRIC_DEPTH]) for c in cases])
    for lang in LANGS:
        for new, old, label in COMPARISONS:
            shared = sorted(set(ndcg[(new, lang)]) & set(ndcg[(old, lang)]))
            m, lo, hi = bootstrap_ci([ndcg[(new, lang)][c] - ndcg[(old, lang)][c] for c in shared])
            out["diffs"][f"{new}-{old}/{lang}"] = {"label": label, "mean": m, "lo": lo, "hi": hi,
                                                   "verdict": verdict(lo, hi), "cases": len(shared)}
    shared = sorted(set(ndcg[("R0", "en")]) & set(ndcg[("R0", "vi")]) & set(ndcg[("R3", "vi")]))
    out["gap"] = {"cases": len(shared), "r0_en": mean([ndcg[("R0", "en")][c] for c in shared]),
                  "r0_vi": mean([ndcg[("R0", "vi")][c] for c in shared])}
    for variant in ("R1", "R2", "R3"):
        out["gap"][variant] = gap_closed([ndcg[("R0", "en")][c] for c in shared], [ndcg[("R0", "vi")][c] for c in shared],
                                         [ndcg[(variant, "vi")][c] for c in shared])
    if spot:
        users, mine = [u for u, _ in spot], [m for _, m in spot]
        out["spot"] = {"n": len(spot), "exact": mean([float(u == m) for u, m in spot]),
                       "within1": mean([float(abs(u - m) <= 1) for u, m in spot]),
                       "kappa": cohens_kappa(users, mine)}
    return out


def f(x: Optional[float], digits: int = 3) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{digits}f}"


def render_report(res: dict, runs_meta: dict) -> str:
    """Aggregate numbers only: no query, no chunk text. Same input, same report (latency aside)."""
    cells = res["cells"]
    L = ["# Retrieval evaluation (T2.5)", "",
         "Generated by `python scripts/eval_retrieval.py --score`. Aggregate numbers only; chunk text stays in `scripts/out/`.", "",
         "## Setup", "",
         f"- Cases: {res['cases']} EN/VI pairs, so 60 queries and 240 searches (4 variants).",
         f"- Knowledge base: {runs_meta['collection']['points']} chunks (ids hash `{runs_meta['collection']['ids_sha256']}`); "
         f"ontology {runs_meta.get('ontology', '?')} (`{runs_meta.get('ontology_fingerprint', '?')}`).",
         f"- Labels: {res['judged_pairs']} judged (case, chunk) pairs, pooled from the top {POOL_DEPTH} of every variant and language, "
         "judged blind. Grades 2 / 1 / 0 = answers the question for this age / same topic / unrelated.",
         f"- Returned chunks with no label (counted as 0): {res['unjudged_returned']}.",
         "- R0 is what Stage 2 does today on the message itself. For Vietnamese it is *not* the production path "
         "(production first translates with an LLM); R0 on the English message is the stand-in for a perfect translation.", ""]
    if "spot" in res:
        s = res["spot"]
        L += [f"- Spot check by the project owner: {s['n']} pairs, exact agreement {f(s['exact'], 2)}, "
              f"within one grade {f(s['within1'], 2)}, Cohen's kappa {f(s['kappa'], 2)}.", ""]
    L += ["## Quality and speed", "",
          "| Variant | Lang | nDCG@3 | Hit@3 (grade 2) | Keyword Hit@3 (old metric) | p50 ms | p95 ms | no concept read |",
          "|---|---|---|---|---|---|---|---|"]
    for variant in VARIANTS:
        for lang in LANGS:
            c = cells[f"{variant}/{lang}"]
            L.append(f"| {variant} | {lang} | {f(c['ndcg3'])} | {f(c['hit3'])} | {f(c['keyword_hit3'])} | "
                     f"{c['lat_p50']:.0f} | {c['lat_p95']:.0f} | {c['fell_back'] if variant != 'R0' else '-'} |")
    L += ["", f"nDCG@3 is averaged over the {cells['R0/en']['ndcg_cases']} cases that have a relevant chunk; "
          f"Hit@3 over the {cells['R0/en']['hit_cases']} cases that have a grade-2 chunk.", "",
          "## English and Vietnamese find the same chunks?", "",
          "Jaccard overlap of the top 3, EN query against VI query of the same case (1.0 = identical):", "",
          "| Variant | Jaccard |", "|---|---|"]
    L += [f"| {v} | {f(res['jaccard'][v], 2)} |" for v in VARIANTS]
    L += ["", "## What each part adds (change in nDCG@3, 95% bootstrap interval over cases)", "",
          "| Step | Lang | Added part | Change | Interval | Verdict |", "|---|---|---|---|---|---|"]
    for lang in LANGS:
        for new, old, _label in COMPARISONS:
            d = res["diffs"][f"{new}-{old}/{lang}"]
            L.append(f"| {new} - {old} | {lang} | {d['label']} | {f(d['mean'])} | [{f(d['lo'])}, {f(d['hi'])}] | {d['verdict']} |")
    g = res["gap"]
    L += ["", "An interval that includes 0 is reported as *inconclusive*, never as an improvement.", "",
          "## Vietnamese gap closed without an LLM", "",
          f"nDCG@3 of plain search: English {f(g['r0_en'])}, Vietnamese {f(g['r0_vi'])} (over {g['cases']} cases). "
          "Share of that gap each variant closes on Vietnamese messages:", "",
          "| Variant | Gap closed | 95% interval |", "|---|---|---|"]
    for v in ("R1", "R2", "R3"):
        point, lo, hi = g[v]
        L.append(f"| {v} | {f(point, 2)} | [{f(lo, 2)}, {f(hi, 2)}] |")
    L += ["", "## Where the time goes (median ms, R3)", "", "| Step | p50 ms |", "|---|---|"]
    for step, ms in sorted(cells["R3/en"]["steps_p50"].items(), key=lambda kv: -kv[1]):
        L.append(f"| {step} | {ms:.1f} |")
    L += ["", "## Per case (nDCG@3)", "", "| Case | R0 en | R0 vi | R3 en | R3 vi |", "|---|---|---|---|---|"]
    pc = res["per_case"]
    for case in sorted({c for v in pc.values() for c in v}):
        L.append("| " + case + " | " + " | ".join(f(pc[k].get(case)) for k in ("R0/en", "R0/vi", "R3/en", "R3/vi")) + " |")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------------------------------
# running the retrievers (needs Qdrant and the models)
# ---------------------------------------------------------------------------------------------------

def keyword_hit(chunks: list[dict], keywords: list[str]) -> bool:
    """The old metric of scripts/eval_rag.py: any expected keyword in any of the top 3."""
    text = " ".join(c["text"].lower() for c in chunks[:METRIC_DEPTH])
    return any(k.lower() in text for k in keywords)


def run_pool(out_dir: str, spot_n: int) -> None:
    from rag.graph_retriever import GraphRetriever
    from rag.qdrant_client import get_qdrant_manager
    from rag.reranker import get_reranker, rerank

    from common.age_utils import AgeGroup, extract_age_days_from_text
    from common.embedder import embed

    cases_list = json.load(open(CASES_PATH, encoding="utf-8"))
    cases = {c["id"]: c for c in cases_list}
    qdrant = get_qdrant_manager()
    ids, offset = [], None
    while True:
        points, offset = qdrant.client.scroll(qdrant.collection_name, limit=512, offset=offset,
                                              with_payload=False, with_vectors=False)
        ids += [str(p.id) for p in points]
        if offset is None:
            break
    fingerprint = collection_fingerprint(ids)
    print(f"Knowledge base: {fingerprint['points']} chunks")
    get_reranker()                       # load once, outside the timings
    embed("warm up")

    retrievers = {v: GraphRetriever(qdrant, embed=embed, rerank=rerank, variant=v, top_k=POOL_DEPTH) for v in VARIANTS}
    onto = retrievers["R3"].onto
    for r in retrievers.values():        # first call of each path loads caches
        r.search("fever", AgeGroup.INFANT)
    runs, texts = [], {}
    for n, case in enumerate(cases_list, start=1):
        group = AgeGroup(case["age_group"])
        for lang in LANGS:
            text = case[f"{lang}_query"]
            age = extract_age_days_from_text(text) or GROUP_MID_DAYS[case["age_group"]]
            for variant in VARIANTS:
                result = retrievers[variant].search(text, group, age_days=age, lang=lang)
                for c in result.chunks:
                    texts.setdefault(c["chunk_id"], {"text": c["text"], "source_authority": c.get("source_authority", "")})
                runs.append({"case_id": case["id"], "lang": lang, "variant": variant,
                             "top": [c["chunk_id"] for c in result.chunks], "concepts": result.concepts,
                             "concept_query": result.concept_query, "fell_back": result.fell_back,
                             "sources": result.sources, "timings_ms": result.timings_ms,
                             "keyword_hit3": keyword_hit(result.chunks, case.get("expected_keywords", []))})
        print(f"  {n}/{len(cases_list)} {case['id']}")
    items, key = build_pool(runs, cases, texts)
    os.makedirs(out_dir, exist_ok=True)
    meta = {"collection": fingerprint, "ontology": onto.version, "ontology_fingerprint": onto.fingerprint(),
            "pool_depth": POOL_DEPTH, "seed": SEED}
    _dump(os.path.join(out_dir, "runs.json"), {"meta": meta, "runs": runs})
    _dump(os.path.join(out_dir, "pool_key.json"), key)
    with open(os.path.join(out_dir, "pool_items.jsonl"), "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(it, ensure_ascii=False) + "\n" for it in items)
    with open(os.path.join(out_dir, "spot_check.jsonl"), "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(it, ensure_ascii=False) + "\n" for it in sample_spot_check(items, spot_n))
    print(f"{len(runs)} searches, {len(items)} (case, chunk) pairs to judge -> {out_dir}")


def _dump(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")


def _load(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def spot_pairs(answers_path: str, qrels: dict, key: dict[str, list[str]]) -> list[tuple[int, int]]:
    pairs = []
    with open(answers_path, encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line) if line.strip() else None
            if not row or row.get("user_grade") is None:
                continue
            case_id, chunk_id = key[row["item_id"]]
            pairs.append((int(row["user_grade"]), qrels["judged"][case_id][chunk_id]["g"]))
    return pairs


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pool", action="store_true", help="run the 4 variants and write the blind judging files")
    mode.add_argument("--build-qrels", metavar="GRADES_JSON", help="turn the judge's grades into the label file")
    mode.add_argument("--score", action="store_true", help="compute the metrics and write the report")
    p.add_argument("--out-dir", default=OUT_DIR)
    p.add_argument("--qrels", default=QRELS_PATH)
    p.add_argument("--report", default=REPORT_PATH)
    p.add_argument("--spot-n", type=int, default=20)
    p.add_argument("--spot-answers", help="spot_check.jsonl with user_grade filled in")
    args = p.parse_args(argv)

    if args.pool:
        run_pool(args.out_dir, args.spot_n)
    elif args.build_qrels:
        meta = _load(os.path.join(args.out_dir, "runs.json"))["meta"]
        qrels = build_qrels(_load(args.build_qrels)["grades"], _load(os.path.join(args.out_dir, "pool_key.json")),
                            meta["collection"])
        _dump(args.qrels, qrels)
        print(f"{sum(len(v) for v in qrels['judged'].values())} labels -> {args.qrels}")
    else:
        runs_doc, qrels = _load(os.path.join(args.out_dir, "runs.json")), _load(args.qrels)
        spot = spot_pairs(args.spot_answers, qrels, _load(os.path.join(args.out_dir, "pool_key.json"))) \
            if args.spot_answers else None
        result = score(runs_doc, qrels, spot)
        os.makedirs(os.path.dirname(args.report), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(render_report(result, runs_doc["meta"]))
        print(f"report -> {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
