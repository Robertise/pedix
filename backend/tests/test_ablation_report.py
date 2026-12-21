"""scripts/ablation_report.py: the arithmetic and the warnings that keep a throttled run from being quoted (no AWS, no files from disk)."""

import json
import random

import pytest

from scripts import ablation_report as ab


def row(case, lang="en", exact=True, under=False, over=False, errors=0, answered=True, lat=5.0):
    return {"id": case, "lang": lang, "answered": answered, "error": None, "urgency_exact": exact, "urgency_adjacent": True,
            "under_triage": under, "over_triage": over, "critical_miss": False, "latency_s": lat, "llm_calls": 1,
            "llm_call_errors": errors, "cost_usd": 0.002}


def arm(rows, name="X", pipeline="graph"):
    return {"meta": {"label": name, "pipeline": pipeline, "stage0": "OntologyScreen", "total_cost_usd": 1.0}, "rows": rows, "path": f"{name}.json"}


def cases(n, **kw):
    return [row(f"c{i}", lang=lang, **kw) for i in range(n) for lang in ("en", "vi")]


def test_summary_counts_and_percentiles():
    rows = [row("a", exact=True, lat=1), row("b", exact=False, under=True, lat=3), row("c", exact=False, over=True, lat=5)]
    s = ab.summarise(rows, boot=200, seed=1)
    assert s["runs"] == 3 and s["answered"] == 3
    assert s["exact"] == pytest.approx(100 / 3) and s["under"] == 1 and s["over"] == 1
    assert s["p50"] == 3 and ab.percentile([1, 3, 5], 0.95) == pytest.approx(4.8)


def test_unanswered_runs_are_not_counted_as_right_or_wrong():
    rows = [row("a"), row("b", answered=False, exact=False)]
    s = ab.summarise(rows, boot=100, seed=1)
    assert s["answered"] == 1 and s["exact"] == 100.0


def test_bootstrap_interval_is_deterministic_and_contains_the_mean():
    units = [[1.0], [0.0], [1.0], [1.0], [0.0], [1.0]]
    a = ab.bootstrap_ci(units, 1000, 7)
    assert a == ab.bootstrap_ci(units, 1000, 7)
    assert a[0] <= 4 / 6 <= a[1]
    assert ab.bootstrap_ci([[1.0]], 100, 1) is None


def test_paired_difference_uses_only_shared_answered_runs_and_resamples_cases():
    first = [row(f"c{i}", exact=(i < 5)) for i in range(10)]
    second = [row(f"c{i}", exact=(i < 9)) for i in range(10)] + [row("extra", exact=True)]
    p = ab.paired(first, second, lambda r: bool(r["urgency_exact"]), 500, 3)
    assert p["n"] == 10 and p["diff"] == pytest.approx(40.0) and p["a_only"] == 0 and p["b_only"] == 4


def test_verdict_needs_an_interval_that_excludes_zero():
    assert ab.verdict({"ci": (-5, 20), "diff": 8}, True) == "no clear difference"
    assert ab.verdict({"ci": (3, 20), "diff": 8}, True) == "clearly better"
    assert ab.verdict({"ci": (3, 20), "diff": 8}, False) == "clearly worse"      # more under-triage is worse
    assert ab.verdict({"ci": None, "diff": None}, True) == "too few shared cases"


def test_a_throttled_arm_is_flagged_and_its_numbers_are_not_endorsed():
    good = arm(cases(20), "A1", "single_onto")
    bad = arm(cases(20, errors=2), "A3")
    text = ab.build_report({"A1": good, "A3": bad}, boot=200)
    assert "NOT clean" in text and "Do not quote the all-runs numbers of A3" in text
    assert "Do not quote the all-runs numbers of A1" not in text


def test_the_throttle_flag_has_a_threshold():
    def share(n_failed):
        rows = [row(f"c{i}", errors=1 if i < n_failed else 0) for i in range(20)]
        return "NOT clean" in ab.build_report({"A": arm(rows, "A"), "B": arm(cases(10), "B")}, boot=50)
    assert share(1) is False         # 5% of runs: fine
    assert share(4) is True          # 20% of runs: flagged


def test_the_clean_pairing_drops_runs_that_failed_in_either_arm():
    a = arm([row("c1"), row("c2", errors=1), row("c3")], "A1")
    b = arm([row("c1"), row("c2"), row("c3", errors=1)], "A3")
    text = ab.build_report({"A1": a, "A3": b}, boot=100)
    section = text.split("clean in BOTH arms")[1]
    line = [ln for ln in section.splitlines() if ln.startswith("| A1 to A3 | exact")][0]
    assert "| 1 |" in line               # only c1 is clean in both


def test_a_better_arm_is_reported_as_clearly_better():
    rng = random.Random(1)
    first = [row(f"c{i}", exact=rng.random() < 0.4) for i in range(60)]
    second = [row(f"c{i}", exact=True) for i in range(60)]
    text = ab.build_report({"A": arm(first, "A"), "B": arm(second, "B")}, boot=500)
    assert "| A to B | exact |" in text and "clearly better" in text.split("all runs")[1]


def test_load_rejects_a_file_without_rows(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"label": "A1", "details": []}), encoding="utf-8")
    with pytest.raises(ValueError):
        ab.load(p)
    p.write_text(json.dumps({"label": "A1", "pipeline": "x", "details": [row("a")]}), encoding="utf-8")
    assert ab.load(p)["rows"][0]["id"] == "a"


def test_main_writes_the_report(tmp_path):
    for name in ("a", "b"):
        (tmp_path / f"{name}.json").write_text(json.dumps({"label": name, "pipeline": "graph", "details": cases(5)}), encoding="utf-8")
    out = tmp_path / "out" / "ablation.md"
    assert ab.main([f"A={tmp_path / 'a.json'}", f"B={tmp_path / 'b.json'}", "--out", str(out), "--boot", "100"]) == 0
    assert out.read_text(encoding="utf-8").startswith("# Ablation")
    assert ab.main(["nolabel"]) == 2
