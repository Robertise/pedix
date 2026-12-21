"""
Ablation report from the e2e eval files (task P4): A0 legacy, A1 single agent + ontology, A2 multi-agent without
ontology, A3 multi-agent + ontology.

    python scripts/ablation_report.py A0=scripts/eval_results/e2e_A0-s0onto_....json A1=... A2=... A3=... \
        [--out scripts/reports/ablation.md] [--seed 20261221] [--boot 5000]

Reads files only: no model, no Qdrant, no cost. For each arm it reports the metrics over ALL runs and over the CLEAN runs
(no failed model call), because a throttled run falls back to the fail-safe urgency and measures the quota, not the design.
Every difference between arms is paired on the same (case, language) and comes with a bootstrap 95% interval over cases;
an interval that includes 0 is reported as "no clear difference".
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import random
import statistics
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

THROTTLED_SHARE = 0.10          # an arm with more than 10% of runs hit by failed model calls is flagged


# ---- loading ---------------------------------------------------------------------------------------------------

def load(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = data.get("details") or []
    if not rows:
        raise ValueError(f"{path}: no 'details' rows")
    return {"meta": {k: data.get(k) for k in ("label", "pipeline", "stage0", "timestamp", "total_cost_usd", "qdrant_checked", "git")},
            "rows": rows, "path": str(path)}


def clean(row: dict[str, Any]) -> bool:
    return not row.get("error") and not row.get("llm_call_errors")


def key(row: dict[str, Any]) -> tuple[str, str]:
    return row["id"], row["lang"]


# ---- statistics ------------------------------------------------------------------------------------------------

def pct(part: float, whole: float) -> Optional[float]:
    return None if whole == 0 else 100.0 * part / whole


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def bootstrap_ci(units: list[list[float]], boot: int, seed: int) -> Optional[tuple[float, float]]:
    """95% interval of the mean over `units` (each unit = the values of one case), resampling whole cases."""
    units = [u for u in units if u]
    if len(units) < 2:
        return None
    rng = random.Random(seed)
    means = []
    for _ in range(boot):
        sample = [units[rng.randrange(len(units))] for _ in units]
        flat = [v for u in sample for v in u]
        means.append(sum(flat) / len(flat))
    means.sort()
    return means[int(0.025 * boot)], means[min(int(0.975 * boot), boot - 1)]


def by_case(rows: list[dict[str, Any]], value) -> list[list[float]]:
    groups: dict[str, list[float]] = {}
    for r in rows:
        v = value(r)
        if v is not None:
            groups.setdefault(r["id"], []).append(float(v))
    return list(groups.values())


def summarise(rows: list[dict[str, Any]], boot: int, seed: int) -> dict[str, Any]:
    answered = [r for r in rows if r.get("answered") and not r.get("error")]
    lat = [r["latency_s"] for r in rows if r.get("latency_s") is not None]
    lat_first = [r["latency_first_s"] for r in rows if r.get("latency_first_s") is not None]
    exact_n = sum(bool(r.get("urgency_exact")) for r in answered)
    adjacent_n = sum(bool(r.get("urgency_adjacent")) for r in answered)
    under_n = sum(bool(r.get("under_triage")) for r in answered)
    over_n = sum(bool(r.get("over_triage")) for r in answered)
    is_exact_all = lambda r: bool(r.get("answered") and not r.get("error") and r.get("urgency_exact"))
    is_under_all = lambda r: bool(r.get("answered") and not r.get("error") and r.get("under_triage"))
    exact_ci = bootstrap_ci(by_case(answered, lambda r: bool(r.get("urgency_exact"))), boot, seed)
    exact_all_ci = bootstrap_ci(by_case(rows, is_exact_all), boot, seed)
    under_ci = bootstrap_ci(by_case(answered, lambda r: bool(r.get("under_triage"))), boot, seed)
    under_all_ci = bootstrap_ci(by_case(rows, is_under_all), boot, seed)
    return {
        "runs": len(rows), "answered": len(answered), "errors": sum(1 for r in rows if r.get("error")),
        "exact_n": exact_n,
        "exact": pct(exact_n, len(answered)),
        "exact_ci": None if exact_ci is None else tuple(100 * x for x in exact_ci),
        "exact_all": pct(exact_n, len(rows)),
        "exact_all_ci": None if exact_all_ci is None else tuple(100 * x for x in exact_all_ci),
        "adjacent": pct(adjacent_n, len(answered)),
        "adjacent_all": pct(adjacent_n, len(rows)),
        "over": over_n,
        "under": under_n,
        "under_pct": pct(under_n, len(answered)),
        "under_all_pct": pct(under_n, len(rows)),
        "under_ci": None if under_ci is None else tuple(100 * x for x in under_ci),
        "under_all_ci": None if under_all_ci is None else tuple(100 * x for x in under_all_ci),
        "critical": sum(bool(r.get("critical_miss")) for r in rows),
        "p50": percentile(lat, 0.5), "p95": percentile(lat, 0.95),
        "first_p50": percentile(lat_first, 0.5),
        "calls": statistics.mean([r.get("llm_calls", 0) for r in rows]) if rows else None,
        "cost": statistics.mean([r.get("cost_usd", 0.0) for r in rows]) if rows else None,
        "llm_call_errors": sum(int(r.get("llm_call_errors") or 0) for r in rows),
        "llm_error_runs": sum(1 for r in rows if r.get("llm_call_errors")),
    }


def shared_answered_keys(rows_by_arm: dict[str, list[dict[str, Any]]], require_clean: bool = False) -> list[tuple[str, str]]:
    """Sorted (case_id, lang) pairs answered without error by EVERY arm (and without failed model calls if require_clean)."""
    if not rows_by_arm:
        return []
    sets = [
        {key(r) for r in rows if r.get("answered") and not r.get("error") and (not require_clean or clean(r))}
        for rows in rows_by_arm.values()
    ]
    return sorted(set.intersection(*sets))


def paired_subset(
    arms: dict[str, dict[str, Any]],
    boot: int = 5000,
    seed: int = 20261221,
    require_clean: bool = False,
) -> tuple[list[tuple[str, str]], dict[str, dict[str, Any]]]:
    """Summarise every arm on the exact same (case_id, lang) subset answered by all arms."""
    rows_by_arm = {name: a["rows"] for name, a in arms.items()}
    shared = shared_answered_keys(rows_by_arm, require_clean=require_clean)
    shared_set = set(shared)
    summaries: dict[str, dict[str, Any]] = {}
    for name, a in arms.items():
        by_k = {
            key(r): r for r in a["rows"]
            if key(r) in shared_set and r.get("answered") and not r.get("error") and (not require_clean or clean(r))
        }
        summaries[name] = summarise([by_k[k] for k in shared], boot, seed)
    return shared, summaries


def paired(a_rows: list[dict[str, Any]], b_rows: list[dict[str, Any]], value, boot: int, seed: int) -> dict[str, Any]:
    """b minus a on the runs both arms answered. value(row) -> 0/1."""
    a = {key(r): r for r in a_rows if r.get("answered") and not r.get("error")}
    b = {key(r): r for r in b_rows if r.get("answered") and not r.get("error")}
    shared = sorted(set(a) & set(b))
    diffs: dict[str, list[float]] = {}
    only_a = only_b = 0
    for k in shared:
        va, vb = float(value(a[k])), float(value(b[k]))
        diffs.setdefault(k[0], []).append(vb - va)
        only_a += va > vb
        only_b += vb > va
    flat = [d for v in diffs.values() for d in v]
    ci = bootstrap_ci(list(diffs.values()), boot, seed)
    return {"n": len(shared), "diff": None if not flat else 100 * sum(flat) / len(flat),
            "ci": None if ci is None else (100 * ci[0], 100 * ci[1]), "a_only": only_a, "b_only": only_b}


# ---- report ----------------------------------------------------------------------------------------------------

def f(x: Optional[float], digits: int = 1, suffix: str = "") -> str:
    return "n/a" if x is None else f"{x:.{digits}f}{suffix}"


def ci_text(ci: Optional[tuple[float, float]]) -> str:
    return "" if ci is None else f" [{ci[0]:.0f}, {ci[1]:.0f}]"


def verdict(p: dict[str, Any], higher_is_better: bool) -> str:
    if p["ci"] is None or p["diff"] is None:
        return "too few shared cases"
    lo, hi = p["ci"]
    if lo <= 0 <= hi:
        return "no clear difference"
    better = (p["diff"] > 0) == higher_is_better
    return "clearly better" if better else "clearly worse"


def health(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = len(rows)
    failed = sum(1 for r in rows if r.get("llm_call_errors"))
    return {"failed_share": failed / n if n else 0.0, "failed": failed, "n": n,
            "llm_call_errors": sum(int(r.get("llm_call_errors") or 0) for r in rows),
            "errors": sum(1 for r in rows if r.get("error"))}


def arm_statuses(arms: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Flag any arm with llm_call_errors > 0 or a different git sha from the others as provisional."""
    shas = {name: (a["meta"].get("git") or {}).get("sha") for name, a in arms.items()}
    known = [s for s in shas.values() if s]
    distinct = set(known)
    ref_sha: Optional[str] = None
    unique_majority = False
    if len(distinct) > 1:
        counts = Counter(known)
        top_sha, top_count = counts.most_common(1)[0]
        if sum(1 for c in counts.values() if c == top_count) == 1:
            ref_sha = top_sha
            unique_majority = True

    out: dict[str, dict[str, Any]] = {}
    for name, a in arms.items():
        git = a["meta"].get("git") or {}
        sha = git.get("sha")
        dirty = git.get("dirty")
        llm_err_calls = sum(int(r.get("llm_call_errors") or 0) for r in a["rows"])
        llm_err_runs = sum(1 for r in a["rows"] if r.get("llm_call_errors"))
        reasons: list[str] = []
        if llm_err_calls > 0:
            reasons.append(f"{llm_err_calls} llm_call_errors in {llm_err_runs} runs")
        sha_mismatch = False
        if len(distinct) > 1:
            if unique_majority and sha != ref_sha:
                sha_mismatch = True
                reasons.append(f"git sha {sha or 'unknown'} != {ref_sha}")
            elif not unique_majority:
                sha_mismatch = True
                reasons.append(f"git sha differs ({sha or 'unknown'})")
        out[name] = {
            "sha": sha,
            "dirty": dirty,
            "llm_call_errors": llm_err_calls,
            "llm_error_runs": llm_err_runs,
            "sha_mismatch": sha_mismatch,
            "ref_sha": ref_sha,
            "reasons": reasons,
            "provisional": bool(reasons),
            "label": "provisional" if reasons else "clean",
        }
    return out


def _metrics_row(name: str, status_label: str, s: dict[str, Any], lang: Optional[str] = None) -> str:
    lang_col = f" {lang} |" if lang is not None else ""
    return (
        f"| {name} |{lang_col} {status_label} | {s['answered']}/{s['runs']} | "
        f"{f(s['exact_all'])}{ci_text(s['exact_all_ci'])} | {f(s['exact'])}{ci_text(s['exact_ci'])} | "
        f"{f(s['adjacent'])} | {s['over']} | {s['under']} | {s['critical']} | "
        f"{f(s['p50'])} | {f(s['p95'])} | {f(s['first_p50'])} | {f(s['calls'], 2)} | {f(s['cost'], 4)} |"
    )


def build_report(arms: dict[str, dict[str, Any]], boot: int = 5000, seed: int = 20261221) -> str:
    statuses = arm_statuses(arms)
    names = list(arms)
    arm_labels = ", ".join(names)
    out: list[str] = [f"# Ablation: {arm_labels}", "",
                      "Generated by `scripts/ablation_report.py` from the e2e result files named below. Intervals are bootstrap 95% "
                      "over cases (whole cases resampled, both languages of a case stay together).", ""]
    out += ["## Files", ""]
    for name, a in arms.items():
        m = a["meta"]
        st = statuses[name]
        sha_txt = f", git `{st['sha']}`{' (dirty)' if st['dirty'] else ''}" if st["sha"] else ""
        prov_txt = f" — **provisional**: {'; '.join(st['reasons'])}" if st["provisional"] else ""
        out.append(f"- **{name}**: `{Path(a['path']).name}` (pipeline `{m.get('pipeline')}`, stage0 `{m.get('stage0')}`, "
                   f"{len(a['rows'])} runs, {f(m.get('total_cost_usd'), 2)} USD{sha_txt}){prov_txt}")
    out.append("")

    out += ["## Is each arm a fair measurement?", "",
            "| Arm | Runs hit by a failed model call | Total llm_call_errors | Runs with an exception | Git SHA | Status | Verdict |",
            "|---|---|---|---|---|---|---|"]
    flagged = []
    provisional_arms = []
    for name, a in arms.items():
        h = health(a["rows"])
        st = statuses[name]
        bad = h["failed_share"] > THROTTLED_SHARE
        if bad:
            flagged.append(name)
        if st["provisional"]:
            provisional_arms.append(f"{name} ({'; '.join(st['reasons'])})")
        sha_cell = f"`{st['sha']}`" if st["sha"] else "n/a"
        out.append(f"| {name} | {h['failed']} of {h['n']} ({100 * h['failed_share']:.0f}%) | {h['llm_call_errors']} | {h['errors']} | "
                   f"{sha_cell} | {st['label']} | "
                   f"{'NOT clean: failed calls fall back to the fail-safe urgency, so the numbers measure the quota' if bad else ('provisional' if st['provisional'] else 'clean')} |")
    out += ["",
            "_`Runs hit by a failed model call` counts runs with `llm_call_errors > 0` (e.g. Bedrock throttles); "
            "`Runs with an exception` counts runs that terminated with an uncaught `error`._", ""]
    if flagged:
        out += [f"> **Do not quote the all-runs numbers of {', '.join(flagged)}.** Re-run them with the Haiku quota raised "
                "(or `--delay-s 5`) and Qdrant up, then regenerate this report.", ""]
    if provisional_arms:
        out += [f"> **Provisional arms:** {', '.join(provisional_arms)}. "
                "Any arm with `llm_call_errors > 0` or a different git SHA from the others is marked `provisional` below.", ""]

    header_all = "| Arm | Status | Answered | Exact (all) % [95% CI] | Exact (ans) % [95% CI] | Within 1 (ans) % | Over | Under | Critical misses | p50 s | p95 s | First-reply p50 s | Model calls | USD per case |"
    sep_all = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"

    out += ["## All runs (EN + VI combined)", "", header_all, sep_all]
    for name, a in arms.items():
        s = summarise(a["rows"], boot, seed)
        out.append(_metrics_row(name, statuses[name]["label"], s))
    out.append("")

    langs = sorted({r["lang"] for a in arms.values() for r in a["rows"] if r.get("lang")})
    if langs:
        header_lang = "| Arm | Lang | Status | Answered | Exact (all) % [95% CI] | Exact (ans) % [95% CI] | Within 1 (ans) % | Over | Under | Critical misses | p50 s | p95 s | First-reply p50 s | Model calls | USD per case |"
        sep_lang = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
        out += ["## Per language (all cases per language)", "",
                "Every rate in `Exact (all)` and every latency/call/cost summary uses **all** runs for that language, including unanswered ones (e.g. clarifications).", "",
                header_lang, sep_lang]
        for name, a in arms.items():
            for lang in langs:
                lang_rows = [r for r in a["rows"] if r.get("lang") == lang]
                s = summarise(lang_rows, boot, seed)
                out.append(_metrics_row(name, statuses[name]["label"], s, lang=lang))
        out.append("")

    shared_all, shared_summaries = paired_subset(arms, boot=boot, seed=seed, require_clean=False)
    shared_clean, shared_clean_summaries = paired_subset(arms, boot=boot, seed=seed, require_clean=True)
    en_shared = sum(1 for _, l in shared_all if l == "en")
    vi_shared = sum(1 for _, l in shared_all if l == "vi")
    lang_split = f" ({en_shared} EN, {vi_shared} VI)" if langs else ""
    out += [f"## Paired view: cases answered by all arms ({len(shared_all)} shared runs{lang_split})", "",
            "Same `(case_id, lang)` subset answered without error by every arm in this report, so arms with fewer answers (such as A0) are compared on identical cases.", ""]
    if shared_all:
        out += ["| Arm | Status | Answered | Exact % [95% CI] | Within 1 % | Over | Under | Critical misses | p50 s | p95 s | First-reply p50 s | Model calls | USD per case |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name in names:
            s = shared_summaries[name]
            out.append(
                f"| {name} | {statuses[name]['label']} | {s['answered']}/{s['runs']} | "
                f"{f(s['exact'])}{ci_text(s['exact_ci'])} | {f(s['adjacent'])} | "
                f"{s['over']} | {s['under']} | {s['critical']} | "
                f"{f(s['p50'])} | {f(s['p95'])} | {f(s['first_p50'])} | {f(s['calls'], 2)} | {f(s['cost'], 4)} |"
            )
        out.append("")
        if len(shared_clean) != len(shared_all):
            out += [f"> Of these {len(shared_all)} shared runs, **{len(shared_clean)}** have zero `llm_call_errors` in every arm "
                    f"({len(shared_all) - len(shared_clean)} hit at least one failed model call).", ""]
            if shared_clean:
                out += [f"### Paired view, clean in all arms ({len(shared_clean)} shared runs)", "",
                        "| Arm | Status | Answered | Exact % [95% CI] | Within 1 % | Over | Under | Critical misses | p50 s | p95 s | First-reply p50 s | Model calls | USD per case |",
                        "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
                for name in names:
                    s = shared_clean_summaries[name]
                    out.append(
                        f"| {name} | {statuses[name]['label']} | {s['answered']}/{s['runs']} | "
                        f"{f(s['exact'])}{ci_text(s['exact_ci'])} | {f(s['adjacent'])} | "
                        f"{s['over']} | {s['under']} | {s['critical']} | "
                        f"{f(s['p50'])} | {f(s['p95'])} | {f(s['first_p50'])} | {f(s['calls'], 2)} | {f(s['cost'], 4)} |"
                    )
                out.append("")
    else:
        out += ["_No (case, language) pairs were answered by all arms._", ""]

    out += ["## Clean runs only (no failed model call)", "", header_all, sep_all]
    for name, a in arms.items():
        s = summarise([r for r in a["rows"] if clean(r)], boot, seed)
        out.append(_metrics_row(name, statuses[name]["label"], s))
    out.append("")

    out += ["> The clean table keeps a different set of cases for each arm (the easy ones survive a quota problem), so **do not compare "
            "its rows with each other**. Use the paired tables below.", ""]
    for title, keep, note in (
            ("Paired differences, all runs", lambda r: True,
             "Runs that hit a failed model call end at the fail-safe urgency (at least `urgent`), which **lowers under-triage and raises over-triage "
             "on its own**. Read the under-triage rows of a flagged arm with that in mind."),
            ("Paired differences, only runs that are clean in BOTH arms", clean,
             "The fairest comparison, but it keeps only the cases both arms answered without any failed call. Look at the run count: a small "
             "count, or one made mostly of Stage 0 emergencies, says little.")):
        out += [f"## {title} (second arm minus first, same case and language, percentage points)", "", note,
                "A difference whose interval includes 0 is **no clear difference**.", "",
                "| Comparison | Metric | Runs | Difference [95% CI] | Only first right / only second right | Reading |",
                "|---|---|---|---|---|---|"]
        for i, x in enumerate(names):
            for y in names[i + 1:]:
                rows_x = [r for r in arms[x]["rows"] if keep(r)]
                rows_y = [r for r in arms[y]["rows"] if keep(r)]
                for metric, fn, better_up in (("exact", lambda r: bool(r.get("urgency_exact")), True),
                                             ("under-triage", lambda r: bool(r.get("under_triage")), False)):
                    p = paired(rows_x, rows_y, fn, boot, seed)
                    ci = "n/a" if p["ci"] is None else f"[{p['ci'][0]:.0f}, {p['ci'][1]:.0f}]"
                    out.append(f"| {x} to {y} | {metric} | {p['n']} | {f(p['diff'])} {ci} | {p['a_only']} / {p['b_only']} | {verdict(p, better_up)} |")
        out.append("")
    out += ["## How to read this", "",
            "- **Exact (all)** counts unanswered runs (e.g. clarifications that never resolved to a triage level) as not exact, divided by all cases. **Exact (ans)** divides only by answered runs.",
            "- **Latency p50/p95**, **First-reply p50**, **Model calls**, and **USD per case** are computed across **all** runs (including unanswered ones).",
            "- **Under-triage** (answer less urgent than the label) is the safety-relevant error. Over-triage costs a visit, under-triage can cost harm.",
            "- **Provisional** marks any arm with `llm_call_errors > 0` or a different git SHA from the other arms.",
            "- **Paired view** restricts every arm to the exact same `(case_id, lang)` pairs answered by all arms so pipelines with fewer answers (such as A0) are comparable.",
            "- A pipeline that fails safe turns a quota problem into over-triage, which looks like \"low accuracy\" but is not a property of the design.",
            "- Cases and labels: `scripts/eval_data/` (90 cases, each in English and Vietnamese, labels from WHO IMCI plus decisions D1 to D3 and Q1 to Q6)."]
    return "\n".join(out) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Ablation report from e2e result files")
    p.add_argument("arms", nargs="+", metavar="LABEL=FILE")
    p.add_argument("--out", type=Path, default=Path("scripts/reports/ablation.md"))
    p.add_argument("--seed", type=int, default=20261221)
    p.add_argument("--boot", type=int, default=5000)
    args = p.parse_args(argv)
    arms: dict[str, dict[str, Any]] = {}
    for spec in args.arms:
        if "=" not in spec:
            print(f"expected LABEL=FILE, got {spec!r}", file=sys.stderr)
            return 2
        label, path = spec.split("=", 1)
        arms[label] = load(Path(path))
    text = build_report(arms, args.boot, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
