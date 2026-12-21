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
    return {"meta": {k: data.get(k) for k in ("label", "pipeline", "stage0", "timestamp", "total_cost_usd", "qdrant_checked")},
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
    lat = [r["latency_s"] for r in answered if r.get("latency_s") is not None]
    exact_ci = bootstrap_ci(by_case(answered, lambda r: bool(r.get("urgency_exact"))), boot, seed)
    under_ci = bootstrap_ci(by_case(answered, lambda r: bool(r.get("under_triage"))), boot, seed)
    return {
        "runs": len(rows), "answered": len(answered), "errors": sum(1 for r in rows if r.get("error")),
        "exact": pct(sum(bool(r.get("urgency_exact")) for r in answered), len(answered)),
        "exact_ci": None if exact_ci is None else tuple(100 * x for x in exact_ci),
        "adjacent": pct(sum(bool(r.get("urgency_adjacent")) for r in answered), len(answered)),
        "over": sum(bool(r.get("over_triage")) for r in answered),
        "under": sum(bool(r.get("under_triage")) for r in answered),
        "under_pct": pct(sum(bool(r.get("under_triage")) for r in answered), len(answered)),
        "under_ci": None if under_ci is None else tuple(100 * x for x in under_ci),
        "critical": sum(bool(r.get("critical_miss")) for r in rows),
        "p50": percentile(lat, 0.5), "p95": percentile(lat, 0.95),
        "calls": statistics.mean([r.get("llm_calls", 0) for r in rows]) if rows else None,
        "cost": statistics.mean([r.get("cost_usd", 0.0) for r in rows]) if rows else None,
    }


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
            "errors": sum(1 for r in rows if r.get("error"))}


def build_report(arms: dict[str, dict[str, Any]], boot: int = 5000, seed: int = 20261221) -> str:
    out: list[str] = ["# Ablation: A0 / A1 / A2 / A3", "",
                      "Generated by `scripts/ablation_report.py` from the e2e result files named below. Intervals are bootstrap 95% "
                      "over cases (whole cases resampled, both languages of a case stay together).", ""]
    out += ["## Files", ""]
    for name, a in arms.items():
        m = a["meta"]
        out.append(f"- **{name}**: `{Path(a['path']).name}` (pipeline `{m.get('pipeline')}`, stage0 `{m.get('stage0')}`, "
                   f"{len(a['rows'])} runs, {f(m.get('total_cost_usd'), 2)} USD)")
    out.append("")

    out += ["## Is each arm a fair measurement?", "",
            "| Arm | Runs hit by a failed model call | Runs with an error | Verdict |", "|---|---|---|---|"]
    flagged = []
    for name, a in arms.items():
        h = health(a["rows"])
        bad = h["failed_share"] > THROTTLED_SHARE
        if bad:
            flagged.append(name)
        out.append(f"| {name} | {h['failed']} of {h['n']} ({100 * h['failed_share']:.0f}%) | {h['errors']} | "
                    f"{'NOT clean: failed calls fall back to the fail-safe urgency, so the numbers measure the quota' if bad else 'clean'} |")
    out.append("")
    if flagged:
        out += [f"> **Do not quote the all-runs numbers of {', '.join(flagged)}.** Re-run them with the Haiku quota raised "
                "(or `--delay-s 5`) and Qdrant up, then regenerate this report.", ""]

    for title, pick in (("All runs", lambda r: True), ("Clean runs only (no failed model call)", clean)):
        out += [f"## {title}", "",
                "| Arm | Runs | Exact % [95% CI] | Within 1 level % | Over | Under | Under % [CI] | Missed emergencies | p50 s | p95 s | Model calls | USD per case |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for name, a in arms.items():
            s = summarise([r for r in a["rows"] if pick(r)], boot, seed)
            out.append(f"| {name} | {s['answered']}/{s['runs']} | {f(s['exact'])}{ci_text(s['exact_ci'])} | {f(s['adjacent'])} | "
                       f"{s['over']} | {s['under']} | {f(s['under_pct'])}{ci_text(s['under_ci'])} | {s['critical']} | {f(s['p50'])} | "
                       f"{f(s['p95'])} | {f(s['calls'], 2)} | {f(s['cost'], 4)} |")
        out.append("")

    names = list(arms)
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
            "- **Under-triage** (answer less urgent than the label) is the safety-relevant error. Over-triage costs a visit, under-triage can cost harm.",
            "- **Clean runs** exclude every run in which a model call failed. Compare arms on that table when an arm is flagged above.",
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
