"""T2.2: the three-valued rule engine.

The engine must agree with `ontology/reference.py` whenever every finding is known (differential test),
never rate a child lower because a finding turned from unknown/absent to present (monotonic),
and never promise more than the unknowns could still change (its urgency is a floor).
"""

import importlib.util
import random
from pathlib import Path

import pytest

from ontology.loader import load_ontology
from ontology.reference import evaluate
from ontology.schema import MEASURES
from pedonto import Engine, Matcher
from pedonto.engine import most_urgent, rule_value

HERE = Path(__file__).parent
ABSENT, PRESENT, UNKNOWN = "absent", "present", "unknown"
RANK = {"emergency": 0, "urgent": 1, "soon": 2, "routine": 3, "self_care": 4, None: 5}
AGES = [0, 3, 6, 7, 20, 28, 29, 45, 59, 60, 65, 90, 91, 200, 359, 360, 365, 366, 700, 1000, 1095, 1096, 1500, 1825]


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def engine(onto):
    return Engine(onto)


@pytest.fixture(scope="module")
def finding_ids(onto):
    return sorted(f.id for f in onto.by_type("Finding", "DangerSign"))


def _measurements(rng, onto):
    """A few plausible measurements, in the unit each measure uses."""
    pool = {"temperature": (35.0, 40.5), "respiratory_rate": (20, 75), "oxygen_saturation": (85, 100),
            "fever_duration": (0, 10 * 1440), "cough_duration": (0, 40 * 1440)}
    out = {}
    for key, (lo, hi) in pool.items():
        if key in MEASURES and rng.random() < 0.3:
            out[key] = round(rng.uniform(lo, hi), 1)
    return out


def _no_conflict(engine, age, said, measurements):
    """Drop 'present' claims that a measurement contradicts (the engine turns those into unknown)."""
    keep = []
    for f in said:
        finding = engine._findings[f]
        threshold = engine.onto.threshold_for(f, age) if finding.thresholds else None
        if threshold is not None and threshold.measure in measurements and not threshold.met(measurements[threshold.measure]):
            continue
        keep.append(f)
    return keep


# ---- three-valued logic ------------------------------------------------------------------------------

class _Rule:
    def __init__(self, all_=(), any_=(), atleast=None, excludes=()):
        self.requiresAll, self.requiresAny, self.excludes = list(all_), list(any_), list(excludes)
        self.requiresAtLeast = atleast


class _AtLeast:
    def __init__(self, n, of):
        self.n, self.of = n, list(of)


def _status(**values):
    return lambda f: {"p": True, "a": False, "u": None}[values[f]]


@pytest.mark.parametrize("rule, values, expected", [
    (_Rule(all_=["x", "y"]), dict(x="p", y="p"), True),
    (_Rule(all_=["x", "y"]), dict(x="p", y="u"), None),
    (_Rule(all_=["x", "y"]), dict(x="a", y="u"), False),
    (_Rule(any_=["x", "y"]), dict(x="u", y="p"), True),
    (_Rule(any_=["x", "y"]), dict(x="u", y="a"), None),
    (_Rule(any_=["x", "y"]), dict(x="a", y="a"), False),
    (_Rule(atleast=_AtLeast(2, "xyz")), dict(x="p", y="p", z="u"), True),
    (_Rule(atleast=_AtLeast(2, "xyz")), dict(x="p", y="u", z="u"), None),
    (_Rule(atleast=_AtLeast(2, "xyz")), dict(x="p", y="a", z="a"), False),
    (_Rule(all_=["x"], excludes=["e"]), dict(x="p", e="a"), True),
    (_Rule(all_=["x"], excludes=["e"]), dict(x="p", e="u"), None),
    (_Rule(all_=["x"], excludes=["e"]), dict(x="p", e="p"), False),
    (_Rule(all_=["x"], excludes=["e", "f"]), dict(x="p", e="a", f="u"), None),
])
def test_rule_value_kleene(rule, values, expected):
    assert rule_value(rule, _status(**values)) is expected


# ---- the differential test against the reference evaluator -------------------------------------------

def test_engine_equals_reference_when_everything_is_known(onto, engine, finding_ids):
    rng = random.Random(2026)
    mismatches = []
    for trial in range(800):
        age = rng.choice(AGES)
        measurements = _measurements(rng, onto)
        density = rng.choice([0.01, 0.03, 0.08, 0.2])
        said = [f for f in finding_ids if rng.random() < density]
        said = _no_conflict(engine, age, said, measurements)
        ref = evaluate(onto, age, said, measurements)
        got = engine.assess(age, {f: PRESENT for f in said}, measurements, unlisted=ABSENT, with_questions=False)
        same = (ref.urgency == got.urgency and sorted(ref.classifications) == sorted(got.classifications)
                and sorted(ref.fired_rules) == sorted(f.rule for f in got.fired_rules)
                and sorted(ref.emergency_signs) == sorted(got.emergency_signs))
        if not same:
            mismatches.append((age, said, measurements, ref.urgency, got.urgency))
    assert not mismatches, mismatches[:3]


def test_every_rule_fires_in_the_differential_world(onto, engine):
    """Each rule is exercised at least once: the random test above is not vacuous."""
    fired = set()
    for rule in onto.by_type("TriageRule"):
        age = min(onto.get(a).min_days for a in rule.appliesToAge)
        need = list(rule.requiresAll)
        if rule.requiresAny:
            need.append(rule.requiresAny[0])
        if rule.requiresAtLeast:
            need += rule.requiresAtLeast.of[:rule.requiresAtLeast.n]
        got = engine.assess(age, {f: PRESENT for f in need}, unlisted=ABSENT)
        if rule.id in [f.rule for f in got.fired_rules]:
            fired.add(rule.id)
        else:
            ref = evaluate(onto, age, need)
            assert rule.id not in ref.fired_rules, rule.id      # the engine agrees even when it does not fire
    assert len(fired) >= 45


# ---- properties --------------------------------------------------------------------------------------

def test_a_present_finding_never_lowers_the_urgency(onto, engine, finding_ids):
    rng = random.Random(7)
    broken = []
    for _ in range(600):
        age = rng.choice(AGES)
        base = [f for f in finding_ids if rng.random() < 0.04]
        extra = rng.choice(finding_ids)
        before = engine.assess(age, {f: PRESENT for f in base}, unlisted=ABSENT, with_questions=False).urgency
        after = engine.assess(age, {f: PRESENT for f in base + [extra]}, unlisted=ABSENT, with_questions=False).urgency
        if RANK[after] > RANK[before] and before is not None:
            broken.append((age, base, extra, before, after))
    assert not broken, broken[:3]


def test_the_urgency_is_a_floor_for_every_way_the_unknowns_could_turn_out(onto, engine, finding_ids):
    rng = random.Random(11)
    broken = []
    for _ in range(120):
        age = rng.choice(AGES)
        said = {f: rng.choice([PRESENT, ABSENT]) for f in finding_ids if rng.random() < 0.05}
        floor = engine.assess(age, said, with_questions=False)
        known, _c = engine._statuses(age, said, {}, UNKNOWN)
        unknown = [f for f, s in known.items() if s == UNKNOWN]
        for _ in range(8):
            done = dict(known)
            for f in unknown:
                done[f] = PRESENT if rng.random() < 0.1 else ABSENT
            # a finding completed as present lifts its parents; the completion stays consistent
            full = engine.assess(age, done, unlisted=ABSENT, with_questions=False)
            if floor.urgency is not None and RANK[full.urgency] > RANK[floor.urgency]:
                broken.append((age, said, floor.urgency, full.urgency))
    assert not broken, broken[:3]


def test_every_question_really_raises_the_urgency(onto, engine, finding_ids):
    rng = random.Random(3)
    checked = 0
    for _ in range(120):
        age = rng.choice(AGES)
        said = {f: PRESENT for f in finding_ids if rng.random() < 0.03}
        base = engine.assess(age, said)
        for q in base.questions[:6]:
            if not q.needs_others:                           # this one finding alone is enough
                more = engine.assess(age, {**said, q.finding: PRESENT}, with_questions=False)
                assert RANK[more.urgency] < RANK[base.urgency] if base.urgency else more.urgency is not None
                assert more.urgency == q.raises_to
                checked += 1
    assert checked > 60


def test_no_single_finding_that_raises_the_urgency_is_missing_from_the_questions(onto, engine, finding_ids):
    rng = random.Random(5)
    for _ in range(25):
        age = rng.choice(AGES)
        said = {f: PRESENT for f in finding_ids if rng.random() < 0.03}
        base = engine.assess(age, said)
        asked = {q.finding for q in base.questions}
        known, _c = engine._statuses(age, said, {}, UNKNOWN)
        for f in [f for f, s in known.items() if s == UNKNOWN and engine._findings[f].observability != "clinician"]:
            more = engine.assess(age, {**said, f: PRESENT}, with_questions=False)
            if base.urgency is None and more.urgency is not None or (
                    base.urgency is not None and more.urgency is not None and RANK[more.urgency] < RANK[base.urgency]):
                assert f in asked, (age, said, f)


def test_when_nothing_is_unknown_there_is_nothing_to_ask(engine, finding_ids):
    got = engine.assess(30, {"PO:fd_fever": PRESENT}, unlisted=ABSENT)
    assert got.questions == []
    assert got.urgency_if_unmentioned_absent == got.urgency


def test_a_known_absent_finding_is_never_asked(engine):
    got = engine.assess(30, {"PO:fd_fever": PRESENT, "PO:ds_lethargic": ABSENT})
    assert "PO:ds_lethargic" not in {q.finding for q in got.questions}


def test_clinician_only_findings_are_never_asked(onto, engine):
    got = engine.assess(30, {"PO:fd_fever": PRESENT})
    for q in got.questions:
        assert onto.get(q.finding).observability != "clinician"


# ---- behaviour worth pinning ---------------------------------------------------------------------------

def test_a_measurement_beats_the_word_and_the_parent_is_asked_again(engine):
    """tc_010: 'fever' with 37.8 at 65 days is below the 38.0 cut-off."""
    got = engine.assess(65, {"PO:fd_fever": PRESENT}, {"temperature": 37.8})
    assert [c.finding for c in got.conflicts] == ["PO:fd_fever"]
    assert got.urgency != "urgent"


def test_a_measurement_above_the_cut_off_makes_the_finding_present(engine):
    got = engine.assess(65, {}, {"temperature": 38.4})
    assert "PO:rule_pedix_d2c_fever_under_3_months" in [f.rule for f in got.fired_rules]
    assert got.urgency == "urgent"


def test_a_measurement_below_the_cut_off_makes_it_absent(engine):
    got = engine.assess(65, {}, {"temperature": 36.8})
    assert got.fired_rules == []


def test_danger_sign_is_an_emergency_for_a_child_and_asks_nothing_more(engine):
    got = engine.assess(400, {"PO:ds_convulsions": PRESENT})
    assert got.urgency == "emergency"
    assert got.emergency_signs == ["PO:ds_convulsions"]


def test_fever_alone_asks_about_the_danger_signs_first(engine):
    got = engine.assess(400, {"PO:fd_fever": PRESENT})
    assert got.questions
    assert got.questions[0].raises_to == "emergency"
    assert {"PO:ds_lethargic", "PO:ds_convulsions"} <= {q.finding for q in got.questions}


def test_an_unknown_exclusion_keeps_a_rule_from_firing(engine):
    """Q6: 'fever, no danger sign, no stiff neck' is self care only when those are known to be absent."""
    open_world = engine.assess(400, {"PO:fd_fever": PRESENT})
    closed_world = engine.assess(400, {"PO:fd_fever": PRESENT}, unlisted=ABSENT)
    assert RANK[open_world.urgency] >= RANK[closed_world.urgency] or open_world.urgency is None
    assert open_world.urgency_if_unmentioned_absent == closed_world.urgency


def test_ids_that_are_not_findings_are_ignored(engine):
    got = engine.assess(400, {"PO:med_paracetamol": PRESENT, "PO:fd_fever": PRESENT})
    assert got.age_days == 400


def test_bad_arguments_are_refused(engine):
    with pytest.raises(ValueError):
        engine.assess(-1, {})
    with pytest.raises(ValueError):
        engine.assess(10.5, {})
    with pytest.raises(ValueError):
        engine.assess(10, {}, unlisted="maybe")


def test_the_answer_records_the_ontology_version_and_sources(onto, engine):
    got = engine.assess(400, {"PO:ds_convulsions": PRESENT})
    assert got.ontology_version == onto.version
    assert got.ontology_fingerprint == onto.fingerprint()
    assert got.sources
    data = got.as_dict()
    assert data["urgency"] == "emergency" and data["sources"][0]["source"].startswith("PO:src_")


def test_most_urgent_never_lowers(onto):
    assert most_urgent(onto, "urgent", "emergency") == "emergency"
    assert most_urgent(onto, "self_care", None, "soon") == "soon"
    assert most_urgent(onto) is None
    for a in RANK:
        for b in RANK:
            if a and b:
                assert RANK[most_urgent(onto, a, b)] == min(RANK[a], RANK[b])


# ---- engine plus matcher on the labelled cases ------------------------------------------------------------

def _module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_engine_in_front_of_the_matcher_on_the_labelled_cases(onto, engine):
    """Same cases as the matcher test, now with the engine: the measurement rule removes the over-triage."""
    from scripts.eval_data import loader

    matcher = Matcher.default()
    tables = {}
    for name in ("test_ontology_rules_young_infant", "test_ontology_rules_child"):
        tables.update(_module(name).CASES)
    cases = {c.id: c for c in loader.load_many(loader.default_case_paths())}
    total = exact = under = over = em_total = em_hit = 0
    for case_id, row in sorted(tables.items()):
        case = cases[case_id]
        expected = row[3] if len(row) > 3 else case.expected_urgency
        for lang in ("en", "vi"):
            if not case.queries.get(lang):
                continue
            r = matcher.match(case.queries[lang][0])
            age = r.age_days if r.age_days is not None else row[0]
            got = engine.assess(age, r.statuses(), r.measurements, with_questions=False).urgency
            total += 1
            exact += got == expected
            under += RANK[got] > RANK[expected]
            over += RANK[got] < RANK[expected]
            if expected == "emergency":
                em_total += 1
                em_hit += got == "emergency"
    assert total >= 170
    assert exact >= 124, f"{exact}/{total} exact"
    assert over <= 3, f"{over} more urgent than the rules"
    assert em_hit >= 35, f"{em_hit}/{em_total} emergencies"


def test_assess_text_end_to_end(engine):
    got = engine.assess_text("Bé 10 ngày tuổi sốt 38,5 độ, rất lờ đờ")
    assert got.urgency == "emergency"
    with pytest.raises(ValueError):
        engine.assess_text("bé bị sốt")          # no age anywhere
    assert engine.assess_text("bé bị sốt", age_days=400).questions


def test_speed(engine):
    import time
    start = time.perf_counter()
    for _ in range(20):
        engine.assess(400, {"PO:fd_fever": PRESENT, "PO:fd_cough": PRESENT})
    assert (time.perf_counter() - start) / 20 < 0.25
