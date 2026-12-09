"""English: symptom durations must not be mistaken for the child's age."""
import pytest

from common.age_utils import extract_age_days_from_text as age


@pytest.mark.parametrize("text", [
    "my baby has had a fever for 3 days",
    "fever 3 days",
    "cough for 2 weeks",
    "she has been vomiting since 2 days",
    "rash for the last 3-5 days",
])
def test_durations_are_not_ages(text):
    assert age(text) is None


@pytest.mark.parametrize("text,days", [
    ("my 2 year old has had a rash for 3 days", 730),
    ("my 3 year old has had fever 3-5 days", 1095),
    ("newborn with fever for 3-5 days", 14),
    ("baby 3 days", 3),
    ("she is 3 weeks", 21),
    ("she's 6 weeks", 42),
    ("my son is 2 years", 730),
    ("he turned 2 years", 730),
    ("6 months", 180),
    ("about 6 months", 180),
    ("Under 6 months", 90),
    ("under 6 months old", 90),
    ("3 – 12 months", 225),
])
def test_ages_still_recognised(text, days):
    assert age(text) == days
