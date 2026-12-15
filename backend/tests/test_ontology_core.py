"""The shipped core vocabulary (ontology/src/core.yaml) must agree with the backend."""

import pytest

from agent.models import UrgencyLevel as BackendUrgency
from common.age_utils import AgeGroup as BackendAgeGroup, map_age_to_group
from ontology import load_ontology


@pytest.fixture(scope="module")
def onto():
    return load_ontology()


def test_loads_and_has_version(onto):
    assert onto.version and onto.stats()["UrgencyLevel"] == 5


def test_urgency_values_match_backend_enum(onto):
    assert {u.value for u in onto.by_type("UrgencyLevel")} == {u.value for u in BackendUrgency}


def test_urgency_rank_order(onto):
    order = [u.value for u in sorted(onto.by_type("UrgencyLevel"), key=lambda u: u.rank)]
    assert order == ["emergency", "urgent", "soon", "routine", "self_care"]


def test_pedix_age_groups_match_age_utils_for_every_day(onto):
    for day in range(0, 1826):
        groups = onto.age_groups_for(day, scheme="pedix")
        assert len(groups) == 1, f"day {day} maps to {[g.id for g in groups]}"
        assert groups[0].pedixGroup == map_age_to_group(day).value, f"day {day}"


def test_pedix_groups_cover_the_enum(onto):
    assert {a.pedixGroup for a in onto.by_type("AgeGroup") if a.scheme == "pedix"} == {g.value for g in BackendAgeGroup}


def test_imci_bands_partition_birth_to_five_years(onto):
    for day in range(0, 1826):
        bands = onto.age_groups_for(day, scheme="imci")
        assert len(bands) == 1, f"day {day}"
    assert onto.age_groups_for(59, "imci")[0].id == "PO:band_young_infant"
    assert onto.age_groups_for(60, "imci")[0].id == "PO:band_child"


def test_imci_sub_bands_partition_the_child_band(onto):
    # fast-breathing cut-offs (T1.5a) need 2-11 and 12-59 months; together they cover the band
    child = onto.get("PO:band_child")
    for day in range(child.min_days, child.max_days + 1):
        assert len(onto.age_groups_for(day, scheme="imci_sub")) == 1, f"day {day}"


@pytest.mark.parametrize("color,gds,expected", [
    ("pink", True, "emergency"),
    ("pink", False, "urgent"),
    ("yellow", False, "soon"),
    ("yellow", True, "soon"),
    ("green", False, "self_care"),
])
def test_color_to_urgency_mapping(onto, color, gds, expected):
    assert onto.urgency_for(color, gds).value == expected


def test_every_core_concept_is_bilingual_and_has_unaccented_alt(onto):
    for r in onto.by_type("CareSetting", "Action"):
        assert r.label.en and r.label.vi
        assert r.alt.vi, f"{r.id} needs at least one no-diacritics Vietnamese alias"
        assert all(a == a.lower() for a in r.alt.vi)
