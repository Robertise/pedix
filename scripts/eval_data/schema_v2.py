"""
Eval case schema v2 for Pedix 2.0.

One case = one clinical scenario written in English AND Vietnamese, so every
metric can be compared across languages. Compared with the first paired file
(`vi_paired_cases.json`) a v2 case also carries:

  * the expected IMCI classification (`imci_class`, filled once PedOnto exists),
  * a dev/test split, so prompts and rules are tuned on dev only and the test
    split is run once for the final report (prevents leakage),
  * tags for the hard cases (negation, accent-free typing, medication, ...),
  * a rationale and a source, so a reviewer can see WHY the label is what it is,
  * multi-turn support: `queries[lang]` is a list of user turns.

Pure data validation: no network, no LLM, no backend imports except the age
helpers in `common`.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from common.age_utils import AgeGroup, map_age_to_group

URGENCY_LEVELS = ("emergency", "urgent", "soon", "routine", "self_care")
AGE_GROUPS = tuple(g.value for g in AgeGroup)
LANGS = ("en", "vi")

Tag = Literal[
    "negation",          # "no seizures", "khong co giat"
    "no_diacritics",     # Vietnamese typed without accents
    "local_term",        # dialect or colloquial term ("sot xuat huyet", "len con")
    "medication",        # parent mentions a drug or dose
    "multi_turn",        # more than one user turn
    "near_miss",         # sits right next to a rule boundary on purpose
    "mixed_language",    # EN and VI words in one message
    "unit_conversion",   # Fahrenheit, months written as weeks, ...
    "duration_not_age",  # "sick for 3 days" must not be read as age
    "ambiguous",         # key information missing, clarification expected
    "outside_imci",      # clinical scenario WHO IMCI has no classification for (LLM reasoner territory)
]


class EvalCase(BaseModel):
    id: str = Field(..., min_length=1)
    kind: str = Field(..., min_length=1, description="Short scenario family, e.g. 'translation'")
    origin: Literal["legacy", "v2"] = "v2"
    age_group: str
    age_days: Optional[int] = Field(None, ge=0, description="Exact age when the scenario states it")
    expected_urgency: str
    # Label before the IMCI relabel (T0.3); reports show both so a relabel can't hide a regression.
    legacy_urgency: Optional[str] = None
    imci_class: Optional[str] = Field(
        None, description="PedOnto classification id, e.g. 'PO:cls_very_severe_disease'"
    )
    split: Literal["dev", "test"]
    tags: list[Tag] = Field(default_factory=list)
    queries: dict[str, list[str]] = Field(
        ..., description="lang -> list of user turns; both 'en' and 'vi' are required"
    )
    expected_keywords: list[str] = Field(..., min_length=1)
    rationale: str = ""
    source: str = ""

    @field_validator("age_group")
    @classmethod
    def _age_group_known(cls, v: str) -> str:
        if v not in AGE_GROUPS:
            raise ValueError(f"age_group must be one of {AGE_GROUPS}, got {v!r}")
        return v

    @field_validator("expected_urgency", "legacy_urgency")
    @classmethod
    def _urgency_known(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in URGENCY_LEVELS:
            raise ValueError(f"expected_urgency must be one of {URGENCY_LEVELS}, got {v!r}")
        return v

    @field_validator("queries")
    @classmethod
    def _queries_valid(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        if set(v) != set(LANGS):
            raise ValueError(f"queries must have exactly the languages {LANGS}, got {sorted(v)}")
        for lang, turns in v.items():
            if not turns or any(not t.strip() for t in turns):
                raise ValueError(f"queries[{lang!r}] needs at least one non-empty turn")
        if len(v["en"]) != len(v["vi"]):
            raise ValueError("en and vi must have the same number of turns")
        return v

    @model_validator(mode="after")
    def _cross_checks(self) -> "EvalCase":
        if self.age_days is not None and map_age_to_group(self.age_days).value != self.age_group:
            raise ValueError(
                f"age_days={self.age_days} maps to {map_age_to_group(self.age_days).value}, "
                f"but age_group={self.age_group!r}"
            )
        if len(self.queries["en"]) > 1 and "multi_turn" not in self.tags:
            raise ValueError("a case with several turns must carry the 'multi_turn' tag")
        if self.origin == "v2" and (not self.rationale.strip() or not self.source.strip()):
            raise ValueError("v2 cases need a rationale and a source so a reviewer can check the label")
        return self

    def turns(self, lang: str) -> list[str]:
        return self.queries[lang]

    def first_turn(self, lang: str) -> str:
        return self.queries[lang][0]
