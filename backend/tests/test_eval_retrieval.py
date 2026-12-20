"""Unit tests for the metrics, pooling and report of scripts/eval_retrieval.py (no Qdrant, no models)."""

import json
import math

import pytest

from scripts import eval_retrieval as ev

# -- metrics --------------------------------------------------------------------------------------

def test_dcg_and_ndcg_by_hand():
    assert ev.dcg([2, 1, 0]) == pytest.approx(2 + 1 / math.log2(3))
    # ideal order is [2, 1, 0]; returning [1, 2, 0] loses a little
    assert ev.ndcg_at([2, 1, 0], [2, 1, 0, 0]) == pytest.approx(1.0)
    assert ev.ndcg_at([1, 2, 0], [2, 1, 0, 0]) == pytest.approx((1 + 2 / math.log2(3)) / (2 + 1 / math.log2(3)))


def test_ndcg_ideal_uses_every_judged_chunk_not_only_the_returned_ones():
    assert ev.ndcg_at([0, 0, 0], [2, 2, 1]) == 0.0
    assert ev.ndcg_at([2], [2, 2, 1]) == pytest.approx(2 / (2 + 2 / math.log2(3) + 1 / math.log2(4)))


def test_ndcg_is_undefined_when_nothing_relevant_was_judged():
    assert ev.ndcg_at([0, 0, 0], [0, 0, 0]) is None


def test_jaccard():
    assert ev.jaccard(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert ev.jaccard(["a", "b", "c"], ["c", "d", "e"]) == pytest.approx(1 / 5)
    assert ev.jaccard([], []) == 1.0


def test_percentile_matches_linear_interpolation():
    assert ev.percentile([], 50) == 0.0
    assert ev.percentile([1, 2, 3, 4], 50) == pytest.approx(2.5)
    assert ev.percentile([1, 2, 3, 4, 5], 95) == pytest.approx(4.8)


def test_bootstrap_interval_is_repeatable_and_separates_a_real_effect():
    diffs = [0.2, 0.1, 0.3, 0.15, 0.25, 0.2, 0.1, 0.3]
    assert ev.bootstrap_ci(diffs) == ev.bootstrap_ci(diffs)
    m, lo, hi = ev.bootstrap_ci(diffs)
    assert lo > 0 and lo < m < hi and ev.verdict(lo, hi) == "better"


def test_bootstrap_interval_that_crosses_zero_is_inconclusive():
    m, lo, hi = ev.bootstrap_ci([0.3, -0.3, 0.2, -0.2, 0.1, -0.1])
    assert lo < 0 < hi and ev.verdict(lo, hi) == "inconclusive"
    assert ev.verdict(-0.5, -0.1) == "worse"
    assert ev.verdict(float("nan"), float("nan")) == "no data"


def test_gap_closed():
    en, vi, r3 = [0.8, 0.6, 0.7, 0.9], [0.2, 0.2, 0.3, 0.5], [0.5, 0.4, 0.5, 0.7]
    point, lo, hi = ev.gap_closed(en, vi, r3)
    # mean gap 0.45, mean gain 0.225
    assert point == pytest.approx(0.225 / 0.45)
    assert lo <= point <= hi
    assert ev.gap_closed([0.5, 0.5], [0.5, 0.49], [0.9, 0.9])[0] is None      # no gap, no ratio


def test_cohens_kappa():
    assert ev.cohens_kappa([2, 1, 0, 2], [2, 1, 0, 2]) == pytest.approx(1.0)
    assert ev.cohens_kappa([2, 2, 0, 0], [2, 0, 0, 2]) == pytest.approx(0.0)
    assert math.isnan(ev.cohens_kappa([], []))


# -- pooling --------------------------------------------------------------------------------------

CASES = {"c1": {"id": "c1", "en_query": "My baby has a fever", "vi_query": "Bé sốt", "age_group": "infant"},
         "c2": {"id": "c2", "en_query": "My baby coughs", "vi_query": "Bé ho", "age_group": "toddler"}}
TEXTS = {cid: {"text": f"text of {cid}", "source_authority": "WHO"} for cid in "abcdefg"}


def run(case, lang, variant, top, **kw):
    return {"case_id": case, "lang": lang, "variant": variant, "top": top, "keyword_hit3": kw.get("kw", False),
            "fell_back": False, "timings_ms": {"total": kw.get("ms", 10.0), "rerank": 5.0}}


def all_runs(tops):
    """tops: {(case, lang, variant): [ids]}; every cell must be given."""
    return [run(c, lang, v, tops[(c, lang, v)]) for c in CASES for lang in ev.LANGS for v in ev.VARIANTS]


def test_pool_is_the_union_of_the_top_five_of_every_run_per_case():
    runs = [run("c1", "en", "R0", ["a", "b", "c", "d", "e", "f"]), run("c1", "vi", "R3", ["g", "a"]),
            run("c2", "en", "R1", ["b"])]
    items, key = ev.build_pool(runs, CASES, TEXTS)
    assert sorted(key.values()) == [["c1", "a"], ["c1", "b"], ["c1", "c"], ["c1", "d"], ["c1", "e"], ["c1", "g"], ["c2", "b"]]
    assert len(items) == len(key) == 7                  # "f" was the sixth of its run: not pooled


def test_pool_items_do_not_reveal_variant_language_rank_or_tags():
    runs = [run("c1", "vi", "R3", ["a", "b"]), run("c1", "en", "R0", ["b", "c"])]
    items, _ = ev.build_pool(runs, CASES, TEXTS)
    assert all(set(it) == {"item_id", "case_id", "case_query", "age_group", "source", "text"} for it in items)
    blob = json.dumps(items, ensure_ascii=False)
    for secret in ("R0", "R3", "variant", "concepts", "score", "Bé sốt"):
        assert secret not in blob
    assert all(it["case_query"] == CASES["c1"]["en_query"] for it in items)     # the English query, never the Vietnamese one


def test_pool_order_is_shuffled_but_repeatable_and_ids_are_stable():
    runs = [run("c1", "en", "R0", list("abcde")), run("c2", "en", "R0", list("abcde"))]
    first, key1 = ev.build_pool(runs, CASES, TEXTS)
    second, key2 = ev.build_pool(runs, CASES, TEXTS)
    assert first == second and key1 == key2
    assert [(it["case_id"], it["text"]) for it in first] != sorted((it["case_id"], it["text"]) for it in first)
    other, _ = ev.build_pool(runs, CASES, TEXTS, seed=1)
    assert [it["item_id"] for it in other] != [it["item_id"] for it in first]
    assert ev.item_id("c1", "a") == ev.item_id("c1", "a") and ev.item_id("c1", "a") != ev.item_id("c1", "b")


def test_spot_check_sample_is_a_subset_with_an_empty_grade():
    runs = [run("c1", "en", "R0", list("abcde")), run("c2", "en", "R0", list("abcde"))]
    items, _ = ev.build_pool(runs, CASES, TEXTS)
    sample = ev.sample_spot_check(items, 4)
    assert len(sample) == 4 and all(s["user_grade"] is None for s in sample)
    assert {s["item_id"] for s in sample} <= {it["item_id"] for it in items}
    assert len(ev.sample_spot_check(items, 99)) == len(items)


# -- labels ---------------------------------------------------------------------------------------

FP = {"points": 7, "ids_sha256": "abc"}


def test_collection_fingerprint_ignores_order():
    assert ev.collection_fingerprint(["b", "a"]) == ev.collection_fingerprint(["a", "b"])
    assert ev.collection_fingerprint(["a"]) != ev.collection_fingerprint(["a", "b"])


def test_build_qrels_keeps_ids_grades_and_reasons_but_no_text():
    key = {"i1": ["c1", "a"], "i2": ["c1", "b"], "i3": ["c2", "a"]}
    grades = {"i1": {"g": 2, "why": "answers it"}, "i2": {"g": 0}, "i3": {"g": 1, "why": "wrong age"}}
    qrels = ev.build_qrels(grades, key, FP)
    assert qrels["judged"] == {"c1": {"a": {"g": 2, "why": "answers it"}, "b": {"g": 0, "why": ""}},
                               "c2": {"a": {"g": 1, "why": "wrong age"}}}
    assert qrels["collection"] == FP and "text" not in json.dumps(qrels)


def test_build_qrels_refuses_missing_extra_and_invalid_grades():
    key = {"i1": ["c1", "a"], "i2": ["c1", "b"]}
    with pytest.raises(ValueError, match="no grade"):
        ev.build_qrels({"i1": {"g": 2}}, key, FP)
    with pytest.raises(ValueError, match="not in the pool"):
        ev.build_qrels({"i1": {"g": 2}, "i2": {"g": 1}, "i9": {"g": 0}}, key, FP)
    with pytest.raises(ValueError, match="0, 1 or 2"):
        ev.build_qrels({"i1": {"g": 3}, "i2": {"g": 1}}, key, FP)


# -- scoring --------------------------------------------------------------------------------------

def scenario():
    """Case c1: chunk a answers it (2), b is on topic (1), c is unrelated (0). Case c2: d answers it, e does not."""
    qrels = {"collection": FP, "judged": {"c1": {"a": {"g": 2}, "b": {"g": 1}, "c": {"g": 0}},
                                          "c2": {"d": {"g": 2}, "e": {"g": 0}}}}
    good, bad = {"c1": ["a", "b", "c"], "c2": ["d", "e", "e"]}, {"c1": ["c", "b", "a"], "c2": ["e", "e", "e"]}
    tops = {}
    for case in CASES:
        for lang in ev.LANGS:
            for variant in ev.VARIANTS:
                better = variant == "R3" or lang == "en"
                tops[(case, lang, variant)] = (good if better else bad)[case]
    return {"meta": {"collection": FP}, "runs": all_runs(tops)}, qrels


def test_score_ranks_variants_and_languages():
    runs, qrels = scenario()
    res = ev.score(runs, qrels)
    assert res["cells"]["R3/vi"]["ndcg3"] == pytest.approx(1.0) and res["cells"]["R3/en"]["ndcg3"] == pytest.approx(1.0)
    assert res["cells"]["R0/vi"]["ndcg3"] < 0.5
    assert res["cells"]["R3/vi"]["hit3"] == 1.0 and res["cells"]["R0/vi"]["hit3"] < 1.0
    assert res["unjudged_returned"] == 0 and res["judged_pairs"] == 5
    assert res["jaccard"]["R3"] == 1.0 and res["jaccard"]["R0"] < 1.0


def test_score_differences_and_gap_closed():
    runs, qrels = scenario()
    res = ev.score(runs, qrels)
    d = res["diffs"]["R3-R0/vi"]
    assert d["mean"] > 0 and d["verdict"] in ("better", "inconclusive") and d["cases"] == 2
    assert res["diffs"]["R3-R0/en"]["mean"] == 0 and res["diffs"]["R3-R0/en"]["verdict"] == "inconclusive"
    assert res["gap"]["R3"][0] == pytest.approx(1.0)       # Vietnamese R3 reaches the English level
    assert res["gap"]["R1"][0] == pytest.approx(0.0)


def test_unjudged_returned_chunks_count_as_zero_and_are_reported():
    runs, qrels = scenario()
    runs["runs"][0]["top"] = ["a", "zzz", "c"]
    res = ev.score(runs, qrels)
    assert res["unjudged_returned"] == 1


def test_score_refuses_labels_made_for_another_knowledge_base():
    runs, qrels = scenario()
    qrels["collection"] = {"points": 8, "ids_sha256": "other"}
    with pytest.raises(ValueError, match="another version"):
        ev.score(runs, qrels)


def test_only_cases_with_a_relevant_chunk_enter_the_averages():
    runs, qrels = scenario()
    qrels["judged"]["c2"] = {"d": {"g": 0}, "e": {"g": 0}}
    res = ev.score(runs, qrels)
    assert res["cells"]["R0/en"]["ndcg_cases"] == 1 and res["cells"]["R0/en"]["hit_cases"] == 1


def test_spot_check_agreement_goes_into_the_result():
    runs, qrels = scenario()
    res = ev.score(runs, qrels, spot=[(2, 2), (1, 1), (0, 1), (2, 2)])
    assert res["spot"]["n"] == 4 and res["spot"]["exact"] == 0.75 and res["spot"]["within1"] == 1.0


def test_latency_percentiles_and_steps_come_from_the_runs():
    runs, qrels = scenario()
    for i, r in enumerate(runs["runs"]):
        r["timings_ms"]["total"] = float(i)
    res = ev.score(runs, qrels)
    assert res["cells"]["R0/en"]["lat_p50"] == pytest.approx(ev.percentile([float(i) for i, r in enumerate(runs["runs"])
                                                                           if r["variant"] == "R0" and r["lang"] == "en"], 50))
    assert res["cells"]["R3/en"]["steps_p50"]["rerank"] == 5.0


def test_keyword_hit_is_the_old_metric():
    chunks = [{"text": "Fever in infants"}, {"text": "x"}, {"text": "y"}, {"text": "convulsions"}]
    assert ev.keyword_hit(chunks, ["FEVER"]) is True
    assert ev.keyword_hit(chunks, ["convulsions"]) is False      # fourth chunk is outside the top 3


# -- report ---------------------------------------------------------------------------------------

def test_report_has_every_section_and_no_text_or_queries():
    runs, qrels = scenario()
    report = ev.render_report(ev.score(runs, qrels), {**runs["meta"], "ontology": "0.9.0", "ontology_fingerprint": "x"})
    for heading in ("## Setup", "## Quality and speed", "## What each part adds", "## Vietnamese gap closed",
                    "## Where the time goes", "## Per case"):
        assert heading in report
    assert "inconclusive" in report and "R3 - R0" in report
    for secret in ("text of", "My baby", "Bé sốt"):
        assert secret not in report


def test_report_is_deterministic():
    runs, qrels = scenario()
    meta = {**runs["meta"], "ontology": "0.9.0", "ontology_fingerprint": "x"}
    assert ev.render_report(ev.score(runs, qrels), meta) == ev.render_report(ev.score(runs, qrels), meta)


# -- command line ---------------------------------------------------------------------------------

def test_cli_build_qrels_then_score_and_spot_check(tmp_path):
    runs, _ = scenario()
    out = tmp_path / "out"
    out.mkdir()
    items, key = ev.build_pool(runs["runs"], CASES, {**TEXTS, "e": TEXTS["e"]})
    (out / "runs.json").write_text(json.dumps(runs))
    (out / "pool_key.json").write_text(json.dumps(key))
    truth = {("c1", "a"): 2, ("c1", "b"): 1, ("c1", "c"): 0, ("c2", "d"): 2, ("c2", "e"): 0}
    grades = {"grades": {iid: {"g": truth[tuple(k)], "why": "w"} for iid, k in key.items()}}
    (tmp_path / "grades.json").write_text(json.dumps(grades))
    qrels_path, report_path = tmp_path / "qrels.json", tmp_path / "rep" / "report.md"
    assert ev.main(["--build-qrels", str(tmp_path / "grades.json"), "--out-dir", str(out), "--qrels", str(qrels_path)]) == 0
    answers = tmp_path / "answers.jsonl"
    answers.write_text("\n".join(json.dumps({"item_id": iid, "user_grade": truth[tuple(k)]}) for iid, k in list(key.items())[:3])
                       + "\n" + json.dumps({"item_id": list(key)[3], "user_grade": None}) + "\n")
    assert ev.main(["--score", "--out-dir", str(out), "--qrels", str(qrels_path), "--report", str(report_path),
                    "--spot-answers", str(answers)]) == 0
    report = report_path.read_text()
    assert "Spot check" in report and "3 pairs" in report and "exact agreement 1.00" in report


def test_whole_workflow_runs_on_a_fake_knowledge_base(tmp_path, monkeypatch):
    """--pool, judging, --build-qrels and --score end to end, with the in-memory Qdrant and fake models of
    test_graph_retriever.py. It proves the script the owner runs on the real knowledge base is wired right."""
    import rag.qdrant_client
    import rag.reranker

    import common.embedder
    from tests.test_graph_retriever import fake_embed, fake_rerank, make_manager

    manager = make_manager()
    monkeypatch.setattr(common.embedder, "embed", fake_embed)
    monkeypatch.setattr(rag.reranker, "get_reranker", lambda: None)
    monkeypatch.setattr(rag.reranker, "rerank", fake_rerank)
    monkeypatch.setattr(rag.qdrant_client, "get_qdrant_manager", lambda: manager)

    out = tmp_path / "out"
    assert ev.main(["--pool", "--out-dir", str(out), "--spot-n", "5"]) == 0
    runs_doc = json.loads((out / "runs.json").read_text())
    assert len(runs_doc["runs"]) == 240 and runs_doc["meta"]["collection"]["points"] == 8
    assert {r["variant"] for r in runs_doc["runs"]} == set(ev.VARIANTS)
    items = [json.loads(line) for line in (out / "pool_items.jsonl").read_text().splitlines()]
    assert items and "variant" not in json.dumps(items)
    assert len((out / "spot_check.jsonl").read_text().splitlines()) == 5

    key = json.loads((out / "pool_key.json").read_text())
    grades = {"grades": {iid: {"g": i % 3, "why": "test"} for i, iid in enumerate(sorted(key))}}
    (tmp_path / "grades.json").write_text(json.dumps(grades))
    qrels_path, report = tmp_path / "qrels.json", tmp_path / "report.md"
    assert ev.main(["--build-qrels", str(tmp_path / "grades.json"), "--out-dir", str(out), "--qrels", str(qrels_path)]) == 0
    assert ev.main(["--score", "--out-dir", str(out), "--qrels", str(qrels_path), "--report", str(report)]) == 0
    text = report.read_text()
    assert "## Quality and speed" in text and "Returned chunks with no label (counted as 0): 0" in text


def test_only_the_top_three_count_even_when_five_were_returned():
    runs, qrels = scenario()
    for r in runs["runs"]:
        if r["case_id"] == "c1" and r["variant"] == "R0" and r["lang"] == "vi":
            r["top"] = ["c", "c", "c", "a", "b"]       # the relevant chunks are at ranks 4 and 5
    res = ev.score(runs, qrels)
    assert res["per_case"]["R0/vi"]["c1"] == 0.0
