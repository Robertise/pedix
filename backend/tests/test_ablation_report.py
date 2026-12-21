"""scripts/ablation_report.py: the arithmetic and the warnings that keep a throttled run from being quoted (no AWS, no files from disk)."""

import json
import random

import pytest

from scripts import ablation_report as ab


def row(case, lang="en", exact=True, under=False, over=False, errors=0, answered=True, lat=5.0, first_lat=2.0, critical=False, cost=0.002):
    return {"id": case, "lang": lang, "answered": answered, "error": None, "urgency_exact": exact, "urgency_adjacent": True,
            "under_triage": under, "over_triage": over, "critical_miss": critical, "latency_s": lat, "latency_first_s": first_lat,
            "llm_calls": 1, "llm_call_errors": errors, "cost_usd": cost}


def arm(rows, name="X", pipeline="graph", git=None):
    meta = {"label": name, "pipeline": pipeline, "stage0": "OntologyScreen", "total_cost_usd": 1.0}
    if git is not None:
        meta["git"] = git
    return {"meta": meta, "rows": rows, "path": f"{name}.json"}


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


def test_summarise_reports_answered_vs_all_and_all_row_latencies():
    rows = [
        row("c1", exact=True, answered=True, lat=1.0, first_lat=0.5, cost=0.01),
        row("c2", exact=False, under=True, answered=True, lat=3.0, first_lat=1.5, cost=0.02),
        row("c3", exact=False, answered=False, lat=9.0, first_lat=4.5, cost=0.03),
        row("c4", exact=False, answered=False, lat=11.0, first_lat=5.5, cost=0.04),
    ]
    s = ab.summarise(rows, boot=200, seed=1)
    assert s["runs"] == 4 and s["answered"] == 2
    assert s["exact"] == pytest.approx(50.0)          # 1 / 2 answered
    assert s["exact_all"] == pytest.approx(25.0)      # 1 / 4 all cases
    assert s["under_pct"] == pytest.approx(50.0)      # 1 / 2 answered
    assert s["under_all_pct"] == pytest.approx(25.0)  # 1 / 4 all cases
    assert s["over"] == 0 and s["under"] == 1 and s["critical"] == 0
    # Latencies and cost are computed across ALL rows (1, 3, 9, 11), not just answered (1, 3)
    assert s["p50"] == pytest.approx(6.0)
    assert s["p95"] == pytest.approx(ab.percentile([1.0, 3.0, 9.0, 11.0], 0.95))
    assert s["first_p50"] == pytest.approx(3.0)
    assert s["cost"] == pytest.approx(0.025)


def test_summarise_handles_zero_answered_runs():
    rows = [row("c1", answered=False, exact=False, lat=8.0, first_lat=4.0)]
    s = ab.summarise(rows, boot=100, seed=1)
    assert s["runs"] == 1 and s["answered"] == 0
    assert s["exact"] is None and s["exact_all"] == pytest.approx(0.0)
    assert s["p50"] == pytest.approx(8.0) and s["first_p50"] == pytest.approx(4.0)


def test_shared_answered_keys_and_paired_subset_use_identical_cases():
    a0 = arm([row("c1", "en", exact=True), row("c1", "vi", exact=False), row("c2", "en", answered=False), row("c3", "en", exact=True)], "A0")
    a2 = arm([row("c1", "en", exact=False, over=True), row("c1", "vi", exact=True), row("c2", "en", exact=True), row("c3", "en", exact=True)], "A2")
    a3 = arm([row("c1", "en", exact=True), row("c1", "vi", exact=True, errors=1), row("c2", "en", exact=True), row("c3", "en", answered=False)], "A3")

    keys = ab.shared_answered_keys({"A0": a0["rows"], "A2": a2["rows"], "A3": a3["rows"]}, require_clean=False)
    assert keys == [("c1", "en"), ("c1", "vi")]

    clean_keys = ab.shared_answered_keys({"A0": a0["rows"], "A2": a2["rows"], "A3": a3["rows"]}, require_clean=True)
    assert clean_keys == [("c1", "en")]

    shared, summaries = ab.paired_subset({"A0": a0, "A2": a2, "A3": a3}, boot=100, seed=1, require_clean=False)
    assert shared == [("c1", "en"), ("c1", "vi")]
    assert summaries["A0"]["runs"] == 2 and summaries["A0"]["exact"] == pytest.approx(50.0)
    assert summaries["A2"]["runs"] == 2 and summaries["A2"]["exact"] == pytest.approx(50.0) and summaries["A2"]["over"] == 1
    assert summaries["A3"]["runs"] == 2 and summaries["A3"]["exact"] == pytest.approx(100.0)


def test_arm_statuses_marks_provisional_for_errors_and_git_sha_mismatch():
    # Minority sha + llm_call_errors > 0 (even below THROTTLED_SHARE=10%)
    a0 = arm(cases(10), "A0", git={"sha": "aaa1111", "dirty": False})
    a2 = arm(cases(10), "A2", git={"sha": "aaa1111", "dirty": False})
    a3_rows = cases(10)
    a3_rows[0]["llm_call_errors"] = 2  # 1/20 = 5% (< 10% THROTTLED_SHARE)
    a3 = arm(a3_rows, "A3", git={"sha": "bbb2222", "dirty": True})

    st = ab.arm_statuses({"A0": a0, "A2": a2, "A3": a3})
    assert st["A0"]["provisional"] is False and st["A0"]["label"] == "clean"
    assert st["A2"]["provisional"] is False and st["A2"]["label"] == "clean"
    assert st["A3"]["provisional"] is True and st["A3"]["label"] == "provisional"
    assert st["A3"]["llm_call_errors"] == 2 and st["A3"]["sha_mismatch"] is True

    # Two-arm SHA tie marks both provisional
    tied = ab.arm_statuses({"A": arm(cases(2), "A", git={"sha": "111"}), "B": arm(cases(2), "B", git={"sha": "222"})})
    assert tied["A"]["provisional"] is True and tied["B"]["provisional"] is True


def test_build_report_includes_per_language_paired_view_and_provisional_marker():
    a0 = arm([row("c1", "en", exact=True), row("c1", "vi", answered=False, exact=False)], "A0", git={"sha": "aaa"})
    a2 = arm([row("c1", "en", exact=False, over=True), row("c1", "vi", exact=True)], "A2", git={"sha": "aaa"})
    a3 = arm([row("c1", "en", exact=True), row("c1", "vi", exact=True, errors=1)], "A3", git={"sha": "bbb"})

    text = ab.build_report({"A0": a0, "A2": a2, "A3": a3}, boot=100, seed=1)
    assert "## Per language (all cases per language)" in text
    assert "Exact (all) %" in text and "Exact (ans) %" in text and "First-reply p50 s" in text
    assert "## Paired view: cases answered by all arms (1 shared runs (1 EN, 0 VI))" in text
    assert "| A3 | provisional |" in text
    assert "| A0 | clean |" in text


def test_load_preserves_git_metadata(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"label": "A0", "pipeline": "legacy", "git": {"sha": "d8fa9eb", "dirty": True}, "details": [row("a")]}), encoding="utf-8")
    assert ab.load(p)["meta"]["git"] == {"sha": "d8fa9eb", "dirty": True}
