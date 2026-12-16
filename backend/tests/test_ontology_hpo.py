"""HPO mappings of PedOnto findings (T1.8).

The HPO file is not in the repository, so most checks compare the YAML with the committed report
`ontology/reports/hpo_mappings.md`. When the environment variable PEDIX_HPO_OBO points at hp.obo,
every id is also checked against the real file.
"""

import os
from pathlib import Path

import pytest

from ontology import hpo_report, load_ontology

REPORT = hpo_report.REPORT
NOTICE = Path(hpo_report.__file__).resolve().parent / "NOTICE.md"


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


@pytest.fixture(scope="module")
def report():
    return hpo_report.parse_report(REPORT.read_text(encoding="utf-8"))


def test_report_lists_exactly_the_mappings_in_the_yaml(onto, report):
    assert {r[:4] for r in report["rows"]} == set(hpo_report.mappings(onto))
    assert len(report["rows"]) == len(set(report["rows"])), "a mapping is listed twice"


def test_report_header_matches_the_ontology(onto, report):
    meta = report["meta"]
    assert meta["pedonto_version"] == onto.version, "regenerate the report: python -m ontology.hpo_report --obo ... --write"
    mapped = len({r[0] for r in report["rows"]})
    assert meta["findings_mapped"] == f"{mapped} of {len(onto.by_type('Finding', 'DangerSign'))}"
    assert meta["hpo_release"].startswith("hp/releases/")
    assert len(meta["hpo_file_sha256"]) == 64


def test_every_unmapped_finding_is_listed_in_the_report(onto):
    text = REPORT.read_text(encoding="utf-8")
    for finding_id, _ in hpo_report.unmapped(onto):
        assert f"`{finding_id}`" in text.split("## Findings with no HPO term")[1], finding_id


def test_every_danger_sign_has_an_hpo_term(onto):
    # the signs that alone mean emergency are the ones most worth linking to a standard vocabulary
    missing = [d.id for d in onto.by_type("DangerSign") if not (d.exactMatch or d.closeMatch)]
    assert missing == []


def test_an_hpo_term_is_the_exact_match_of_at_most_one_finding(onto):
    owners: dict[str, list[str]] = {}
    for f in onto.by_type("Finding", "DangerSign"):
        for hp in f.exactMatch:
            owners.setdefault(hp, []).append(f.id)
    for hp, ids in owners.items():
        for a in ids:
            for b in ids:
                assert a == b or a in onto.ancestors(b) or b in onto.ancestors(a), (hp, a, b)


def test_a_term_is_never_both_exact_and_close_for_one_finding(onto):
    for f in onto.by_type("Finding", "DangerSign"):
        assert not set(f.exactMatch) & set(f.closeMatch), f.id


def test_a_child_finding_does_not_claim_a_looser_parent_term_as_exact(onto):
    # fd_fever_over_2_days is a kind of fever: it may be close to "persistent fever" but not exact to "fever"
    for f in onto.by_type("Finding", "DangerSign"):
        for parent in f.subClassOf:
            if parent in onto:
                assert not set(f.exactMatch) & set(onto.get(parent).exactMatch), f.id


def test_notice_names_every_source_used_by_the_ontology(onto):
    text = NOTICE.read_text(encoding="utf-8")
    for source in onto.by_type("EvidenceSource"):
        if source.id == "PO:src_pedix_decisions":
            continue
        licence = source.license.lower()
        assert source.license in text or ("public domain" in licence and "public domain" in text.lower()), source.id
    assert "Human Phenotype Ontology" in text and "ICD-11" in text


@pytest.mark.skipif(not os.environ.get("PEDIX_HPO_OBO"), reason="set PEDIX_HPO_OBO to the path of hp.obo")
def test_every_id_exists_in_the_hpo_file_with_the_recorded_label(onto, report):
    obo = hpo_report.read_obo(Path(os.environ["PEDIX_HPO_OBO"]))
    assert hpo_report.verify(onto, obo) == []
    for _, _, _, hp, name in report["rows"]:
        assert obo["terms"][hp][0] == name, hp
