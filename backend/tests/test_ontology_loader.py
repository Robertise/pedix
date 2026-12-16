"""PedOnto schema + loader: valid input loads, every kind of mistake is reported."""

import textwrap
from pathlib import Path

import pytest

from ontology import OntologyError, load_ontology

MINI = textwrap.dedent("""\
    - id: PO:age_0_2m
      type: AgeGroup
      scheme: imci
      min_days: 0
      max_days: 59
      label: {en: young infant, vi: trẻ nhỏ}

    - id: PO:fever
      type: Finding
      label: {en: fever, vi: sốt}
      alt: {en: [high temperature], vi: [sot, nóng]}
      observability: reported
      thresholds: [{measure: temperature, unit: C, gte: 37.5}]
      exactMatch: [HP:0001945]

    - id: PO:high_fever
      type: Finding
      subClassOf: [PO:fever]
      label: {en: high fever, vi: sốt cao}
      observability: reported

    - id: PO:convulsions
      type: DangerSign
      generalDangerSign: true
      label: {en: convulsions, vi: co giật}
      observability: reported

    - id: PO:src_test
      type: EvidenceSource
      title: Test source
      publisher: Test
      license: All rights reserved
      usage: logic_only

    - id: PO:urg_emergency
      type: UrgencyLevel
      value: emergency
      rank: 0
      label: {en: emergency, vi: cấp cứu}

    - id: PO:grp_infection
      type: AssessmentGroup
      label: {en: infection, vi: nhiễm khuẩn}
      appliesToAge: [PO:age_0_2m]

    - id: PO:cls_vsd
      type: Classification
      color: pink
      label: {en: very severe disease, vi: bệnh rất nặng}
      appliesToAge: [PO:age_0_2m]
      group: PO:grp_infection
      hasUrgency: PO:urg_emergency
      closeMatch: [MG50]
      supportedBy: [{source: PO:src_test, page: "4"}]

    - id: PO:rule_fever_young_infant
      type: TriageRule
      appliesToAge: [PO:age_0_2m]
      requiresAll: [PO:fever]
      concludes: PO:cls_vsd
      supportedBy: [{source: PO:src_test, page: "4"}]
""")


def write(tmp_path: Path, text: str, name: str = "a.yaml") -> Path:
    (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def load(tmp_path, text, **kw):
    return load_ontology(write(tmp_path, text), check_core=False, **kw)


def problems(tmp_path, text) -> str:
    with pytest.raises(OntologyError) as exc:
        load(tmp_path, text)
    return str(exc.value)


def test_valid_mini_ontology_loads(tmp_path):
    o = load(tmp_path, MINI)
    assert len(o) == 9
    assert o.stats()["Finding"] == 2 and o.stats()["DangerSign"] == 1
    assert o.get("PO:fever").exactMatch == ["HP:0001945"]
    assert o.label("PO:fever", "vi") == "sốt"
    assert o.ancestors("PO:high_fever") == {"PO:fever"}
    assert [a.id for a in o.age_groups_for(30)] == ["PO:age_0_2m"]
    assert o.age_groups_for(100) == []


def test_fingerprint_changes_with_content(tmp_path):
    a = load(tmp_path, MINI).fingerprint()
    b = load(tmp_path, MINI.replace("sốt cao", "sốt rất cao")).fingerprint()
    assert a != b


def test_meta_and_dict_records_form(tmp_path):
    (tmp_path / "meta.yaml").write_text("name: T\nversion: 2.3.4\nschema_version: '1.0'\n", encoding="utf-8")
    (tmp_path / "a.yaml").write_text("records:\n" + textwrap.indent(MINI, "  "), encoding="utf-8")
    o = load_ontology(tmp_path, check_core=False)
    assert o.version == "2.3.4"


def test_wrong_schema_version(tmp_path):
    (tmp_path / "meta.yaml").write_text("schema_version: '9.9'\n", encoding="utf-8")
    write(tmp_path, MINI)
    with pytest.raises(OntologyError, match="schema_version"):
        load_ontology(tmp_path, check_core=False)


def test_empty_dir(tmp_path):
    with pytest.raises(OntologyError, match="no .yaml"):
        load_ontology(tmp_path)


def test_duplicate_id(tmp_path):
    assert "duplicate id PO:fever" in problems(tmp_path, MINI + MINI.split("\n\n")[1].replace("\n", "\n") + "\n")


def test_missing_vi_label(tmp_path):
    text = MINI.replace("label: {en: fever, vi: sốt}", "label: {en: fever}")
    assert "label.vi" in problems(tmp_path, text)


def test_unknown_key_rejected(tmp_path):
    text = MINI.replace("observability: reported\n  thresholds", "observability: reported\n  colour: red\n  thresholds")
    assert "colour" in problems(tmp_path, text)


def test_comma_in_flow_mapping_is_caught(tmp_path):
    # the classic YAML trap: an unquoted comma splits the value
    text = MINI.replace("label: {en: fever, vi: sốt}", "label: {en: fever, high, vi: sốt}")
    assert problems(tmp_path, text)


def test_bad_hpo_and_icd(tmp_path):
    assert "HPO" in problems(tmp_path, MINI.replace("HP:0001945", "HP:1945"))
    assert "ICD-11" in problems(tmp_path, MINI.replace("closeMatch: [MG50]", "closeMatch: ['bad code!']"))


def test_dangling_reference(tmp_path):
    text = MINI.replace("requiresAll: [PO:fever]", "requiresAll: [PO:fiever]")
    assert "unknown reference PO:fiever" in problems(tmp_path, text)


def test_reference_to_wrong_kind(tmp_path):
    text = MINI.replace("concludes: PO:cls_vsd", "concludes: PO:fever")
    assert "PO:fever is a Finding, expected Classification" in problems(tmp_path, text)


def test_rule_without_source_is_invalid(tmp_path):
    text = MINI.replace("supportedBy: [{source: PO:src_test, page: \"4\"}]\n", "supportedBy: []\n")
    assert "supportedBy" in problems(tmp_path, text)


def test_rule_without_condition_is_invalid(tmp_path):
    assert "requiresAll, requiresAny or requiresAtLeast" in problems(
        tmp_path, MINI.replace("  requiresAll: [PO:fever]\n", ""))


def test_required_and_excluded_conflict(tmp_path):
    text = MINI.replace("requiresAll: [PO:fever]", "requiresAll: [PO:fever]\n  excludes: [PO:fever]")
    assert "both required and excluded" in problems(tmp_path, text)


def test_subclass_cycle(tmp_path):
    text = MINI.replace("observability: reported\n  thresholds", "observability: reported\n  subClassOf: [PO:high_fever]\n  thresholds")
    assert "subClassOf cycle" in problems(tmp_path, text)


def test_bad_id_shape(tmp_path):
    assert "PO:snake_case" in problems(tmp_path, MINI.replace("PO:fever\n", "fever\n", 1))


def test_age_window_validation(tmp_path):
    text = MINI.replace("max_days: 59", "max_days: -1")
    assert problems(tmp_path, text)
    text = MINI.replace("min_days: 0\n  max_days: 59", "min_days: 60\n  max_days: 59")
    assert "max_days < min_days" in problems(tmp_path, text)


def test_threshold_needs_a_bound(tmp_path):
    assert "gte/gt/lte/lt" in problems(tmp_path, MINI.replace(", gte: 37.5", ""))


def test_general_danger_sign_only_on_danger_sign(tmp_path):
    text = MINI.replace("- id: PO:fever\n  type: Finding", "- id: PO:fever\n  type: Finding\n  generalDangerSign: true")
    assert "generalDangerSign" in problems(tmp_path, text)


def test_all_problems_reported_together(tmp_path):
    text = MINI.replace("PO:fever]", "PO:nope]").replace("HP:0001945", "bad")
    msg = problems(tmp_path, text)
    assert msg.count("\n") >= 1


def test_check_core_requires_core_vocabulary(tmp_path):
    write(tmp_path, MINI)
    with pytest.raises(OntologyError, match="core:"):
        load_ontology(tmp_path)   # check_core defaults to True


def test_threshold_unit_must_match_measure(tmp_path):
    assert "stored in 'C'" in problems(tmp_path, MINI.replace("unit: C, gte: 37.5", "unit: F, gte: 99.5"))
    assert "unknown measure" in problems(tmp_path, MINI.replace("measure: temperature", "measure: temp"))


def test_threshold_age_windows_must_not_overlap(tmp_path):
    two = ("thresholds: [{measure: temperature, unit: C, gte: 38.0, appliesToAge: [PO:age_0_2m]}, "
           "{measure: temperature, unit: C, gte: 37.5}]")
    text = MINI.replace("thresholds: [{measure: temperature, unit: C, gte: 37.5}]", two)
    assert "overlap" in problems(tmp_path, text)


def test_threshold_age_must_be_an_age_group(tmp_path):
    text = MINI.replace("gte: 37.5}]", "gte: 37.5, appliesToAge: [PO:fever]}]")
    assert "expected AgeGroup" in problems(tmp_path, text)
    text = MINI.replace("gte: 37.5}]", "gte: 37.5, appliesToAge: [PO:nowhere]}]")
    assert "unknown reference PO:nowhere" in problems(tmp_path, text)


MED = textwrap.dedent("""\

    - id: PO:med_test
      type: Medication
      label: {en: testamol, vi: testamol}
      contraindicatedFor: [PO:age_0_2m]
      minAgeDays: 720
      avoidWith: [PO:high_fever]
      supportedBy: [{source: PO:src_test}]
""")


def test_medication_references_are_checked(tmp_path):
    onto = load(tmp_path, MINI + MED)
    assert onto.get("PO:med_test").minAgeDays == 720
    assert "PO:cls_vsd is a Classification, expected Finding/DangerSign" in problems(
        tmp_path, MINI + MED.replace("avoidWith: [PO:high_fever]", "avoidWith: [PO:cls_vsd]"))
    assert "expected AgeGroup" in problems(
        tmp_path, MINI + MED.replace("contraindicatedFor: [PO:age_0_2m]", "contraindicatedFor: [PO:fever]"))


def test_medication_needs_a_source_and_a_positive_age(tmp_path):
    assert "needs a source" in problems(
        tmp_path, MINI + MED.replace("supportedBy: [{source: PO:src_test}]", "supportedBy: []"))
    assert "minAgeDays" in problems(tmp_path, MINI + MED.replace("minAgeDays: 720", "minAgeDays: 0"))


def test_medication_cautions_follow_age_and_subclasses(tmp_path):
    onto = load(tmp_path, MINI + MED)
    assert onto.medication_cautions("PO:med_test", 30) == ["age group: PO:age_0_2m", "age: under 720 days"]
    assert onto.medication_cautions("PO:med_test", 800) == []
    assert onto.medication_cautions("PO:med_test", 800, ["PO:high_fever"]) == ["avoid with: PO:high_fever"]
    assert onto.medication_cautions("PO:med_test", 800, ["PO:fever"]) == []      # parent does not count


def test_rule_conditions_may_use_at_least(tmp_path):
    text = MINI.replace("requiresAll: [PO:fever]", "requiresAtLeast: {n: 2, of: [PO:fever, PO:high_fever, PO:convulsions]}")
    assert load(tmp_path, text).get("PO:rule_fever_young_infant").requiresAtLeast.n == 2
    bad = MINI.replace("requiresAll: [PO:fever]", "requiresAtLeast: {n: 3, of: [PO:fever, PO:high_fever]}")
    assert "only 2 findings listed" in problems(tmp_path, bad)
    bad = MINI.replace("requiresAll: [PO:fever]", "requiresAtLeast: {n: 2, of: [PO:fever, PO:nowhere]}")
    assert "unknown reference PO:nowhere" in problems(tmp_path, bad)
    both = MINI.replace("requiresAll: [PO:fever]",
                        "requiresAtLeast: {n: 2, of: [PO:fever, PO:convulsions]}\n  excludes: [PO:fever]")
    assert "both required and excluded" in problems(tmp_path, both)


DEFAULT_CLS = textwrap.dedent("""\

    - id: PO:cls_ok
      type: Classification
      color: green
      label: {en: ok, vi: ổn}
      appliesToAge: [PO:age_0_2m]
      group: PO:grp_infection
      isDefault: true
      hasUrgency: PO:urg_emergency
""")


def test_default_classification_rules(tmp_path):
    assert load(tmp_path, MINI + DEFAULT_CLS).get("PO:cls_ok").isDefault
    assert "default classification must be green" in problems(
        tmp_path, MINI + DEFAULT_CLS.replace("color: green", "color: yellow"))
    assert "must be green and belong to a group" in problems(
        tmp_path, MINI + DEFAULT_CLS.replace("  group: PO:grp_infection\n", ""))
    assert "more than one default" in problems(
        tmp_path, MINI + DEFAULT_CLS + DEFAULT_CLS.replace("PO:cls_ok", "PO:cls_ok2"))
    twice = MINI + DEFAULT_CLS + textwrap.dedent("""\

        - id: PO:rule_bad
          type: TriageRule
          appliesToAge: [PO:age_0_2m]
          requiresAll: [PO:fever]
          concludes: PO:cls_ok
          supportedBy: [{source: PO:src_test}]
    """)
    assert "must not be concluded by a rule" in problems(tmp_path, twice)


def test_classification_needs_a_rule_a_group_and_an_urgency_under_two_months(tmp_path):
    assert "no rule concludes" in problems(tmp_path, MINI + DEFAULT_CLS.replace("isDefault: true", "isDefault: false"))
    assert "unknown reference PO:grp_nowhere" in problems(
        tmp_path, MINI.replace("group: PO:grp_infection", "group: PO:grp_nowhere"))
    assert "needs an explicit hasUrgency" in problems(tmp_path, MINI.replace("  hasUrgency: PO:urg_emergency\n", ""))


def test_rule_ages_must_meet_the_classification_ages(tmp_path):
    text = MINI.replace("""- id: PO:rule_fever_young_infant
type: TriageRule
appliesToAge: [PO:age_0_2m]""".replace("\ntype", "\n  type").replace("\nappliesToAge", "\n  appliesToAge"), """- id: PO:age_old
  type: AgeGroup
  scheme: imci
  min_days: 60
  max_days: 1825
  label: {en: older, vi: lớn}

- id: PO:rule_fever_young_infant
  type: TriageRule
  appliesToAge: [PO:age_old]""")
    assert "never meet the ages" in problems(tmp_path, text)


def test_urgency_of_prefers_explicit_urgency(tmp_path):
    onto = load(tmp_path, MINI)
    assert onto.urgency_of("PO:cls_vsd").value == "emergency"
