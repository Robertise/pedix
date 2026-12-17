"""
PedOnto schema: the shape every record in ontology/src/*.yaml must have.

Why a typed schema: the ontology is hand-written YAML (easy to review in a git
diff). Pydantic rejects typos, wrong types and unknown keys at load time, so a
mistake in a rule never reaches the rule engine. Cross-record checks (does the
referenced Finding exist? is there a subClassOf cycle?) live in loader.py.

Record kinds (see the spec, "PedOnto: detailed design"):

  AgeGroup        age window in days (Pedix groups and WHO IMCI bands)
  UrgencyLevel    emergency / urgent / soon / routine / self_care
  CareSetting     where the child should be seen
  Action          what the parent should do
  ColorMapping    IMCI colour -> Pedix urgency (a reviewed design decision)
  Finding         symptom, sign or measurement   (+ DangerSign subtype)
  AssessmentGroup one IMCI box: the classifications that answer one question (jaundice, ...)
  Classification  IMCI classification (pink / yellow / green)
  Medication      drug, with age contraindications
  EvidenceSource  a document that supports rules or classifications
  TriageRule      conditions -> classification, with mandatory citation
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.0"

ID_RE = re.compile(r"^PO:[a-z0-9][a-z0-9_]*$")
HPO_RE = re.compile(r"^HP:\d{7}$")
# ICD-11 uses codes such as "CA40.0" (MMS linearization); accept the common shapes.
ICD11_RE = re.compile(r"^[0-9A-Z]{2,4}(\.[0-9A-Z]{1,3})?$")

# Same values as backend/agent/models.py UrgencyLevel and common/age_utils.py AgeGroup.
URGENCY_VALUES = ("emergency", "urgent", "soon", "routine", "self_care")
PEDIX_AGE_GROUPS = ("newborn", "young_infant", "infant", "toddler", "preschool")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LocalizedText(_Strict):
    """A string in both supported languages. Both are mandatory (EN and VI parity)."""

    en: str = Field(min_length=1)
    vi: str = Field(min_length=1)


class LocalizedAlts(_Strict):
    """Synonyms per language. Accent-free spellings ("sot" for "sốt") are not listed: the
    matcher folds tone marks itself (see ontology/README.md, "Synonyms and the matcher")."""

    en: list[str] = Field(default_factory=list)
    vi: list[str] = Field(default_factory=list)


class SearchTerms(LocalizedAlts):
    """Search-only terms (skos:hiddenLabel): how guidelines and clinicians write a finding
    ("lethargy", "chest wall indrawing", "hypoxaemia"). The concept tagger of the knowledge
    base (ingestion/concept_tagger.py) matches them; the matcher that reads parents' messages
    does not, so they never change a triage result. Shown to nobody."""


# Measures a Threshold may test, with the one unit each is stored in. The matcher (T2.1)
# converts what a parent types (Fahrenheit, "3 weeks") into these units before comparing.
MEASURES = {
    "temperature": "C",                # axillary or unspecified, degrees Celsius
    "respiratory_rate": "/min",        # breaths counted over a full minute
    "capillary_refill_time": "s",
    "skin_pinch_time": "s",            # time for a skin pinch to go back
    "oxygen_saturation": "%",          # SpO2 from a pulse oximeter
    "fever_duration": "day",
    "cough_duration": "day",
    "diarrhoea_duration": "day",
    "ear_discharge_duration": "day",
    "jaundice_duration": "day",
    "weight": "kg",
    "feeds_per_day": "/day",           # breastfeeds in 24 hours
    "muac": "mm",                      # mid-upper arm circumference
    "burn_area": "%",                  # body surface; the child's palm is about 1 %
}


class Threshold(_Strict):
    """A numeric criterion for a measurement Finding, e.g. fast breathing = rate >= 50/min.

    `appliesToAge` lists AgeGroup ids; empty means every age. A Finding whose cut-off
    depends on age (fever, fast breathing) carries one Threshold per age window, and the
    loader checks that the windows of one Finding never overlap.
    """

    measure: str
    unit: str
    gte: Optional[float] = None
    gt: Optional[float] = None
    lte: Optional[float] = None
    lt: Optional[float] = None
    appliesToAge: list[str] = Field(default_factory=list)
    note: Optional[str] = None

    @model_validator(mode="after")
    def _one_bound(self) -> "Threshold":
        if all(v is None for v in (self.gte, self.gt, self.lte, self.lt)):
            raise ValueError("threshold needs at least one of gte/gt/lte/lt")
        if self.measure not in MEASURES:
            raise ValueError(f"unknown measure {self.measure!r}; known: {sorted(MEASURES)}")
        if self.unit != MEASURES[self.measure]:
            raise ValueError(f"{self.measure} is stored in {MEASURES[self.measure]!r}, not {self.unit!r}")
        return self

    def met(self, value: float) -> bool:
        """True when `value` (already in `unit`) satisfies every bound."""
        return ((self.gte is None or value >= self.gte) and (self.gt is None or value > self.gt)
                and (self.lte is None or value <= self.lte) and (self.lt is None or value < self.lt))


class Citation(_Strict):
    """Where a rule or classification comes from. `source` is an EvidenceSource id."""

    source: str
    page: Optional[str] = None
    note: Optional[str] = None


class Concept(_Strict):
    id: str
    label: LocalizedText
    alt: LocalizedAlts = Field(default_factory=LocalizedAlts)
    definition: Optional[LocalizedText] = None

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id {v!r} must look like PO:snake_case")
        return v


# ----------------------------------------------------------------------------- core vocabulary

class AgeGroup(Concept):
    type: Literal["AgeGroup"] = "AgeGroup"
    # pedix     = the five Pedix groups (common/age_utils.py)
    # imci      = the two WHO chart bands, which partition birth to 5 years
    # imci_sub  = a window inside one IMCI band, used only for age-dependent cut-offs
    scheme: Literal["pedix", "imci", "imci_sub"]
    min_days: int = Field(ge=0)
    max_days: int = Field(ge=0)            # inclusive
    pedixGroup: Optional[str] = None        # only for scheme == "pedix"

    @model_validator(mode="after")
    def _check(self) -> "AgeGroup":
        if self.max_days < self.min_days:
            raise ValueError("max_days < min_days")
        if self.scheme == "pedix":
            if self.pedixGroup not in PEDIX_AGE_GROUPS:
                raise ValueError(f"pedixGroup must be one of {PEDIX_AGE_GROUPS}")
        elif self.pedixGroup is not None:
            raise ValueError("pedixGroup is only for scheme 'pedix'")
        return self

    def contains(self, age_days: int) -> bool:
        return self.min_days <= age_days <= self.max_days


class UrgencyLevel(Concept):
    type: Literal["UrgencyLevel"] = "UrgencyLevel"
    value: str                              # the string the backend uses
    rank: int = Field(ge=0, le=4)           # 0 = most urgent

    @field_validator("value")
    @classmethod
    def _value(cls, v: str) -> str:
        if v not in URGENCY_VALUES:
            raise ValueError(f"value must be one of {URGENCY_VALUES}")
        return v


class CareSetting(Concept):
    type: Literal["CareSetting"] = "CareSetting"


class Action(Concept):
    type: Literal["Action"] = "Action"


class ColorMapping(_Strict):
    """IMCI colour -> Pedix urgency. One record per row of the mapping table in the spec."""

    id: str
    type: Literal["ColorMapping"] = "ColorMapping"
    color: Literal["pink", "yellow", "green"]
    # pink only: does the child also have a GENERAL danger sign? (None = not relevant)
    requiresGeneralDangerSign: Optional[bool] = None
    urgency: str                             # UrgencyLevel id
    note: Optional[LocalizedText] = None

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id {v!r} must look like PO:snake_case")
        return v

    @model_validator(mode="after")
    def _gds_only_for_pink(self) -> "ColorMapping":
        if self.color != "pink" and self.requiresGeneralDangerSign is not None:
            raise ValueError("requiresGeneralDangerSign is only meaningful for pink")
        return self


# ----------------------------------------------------------------------------- clinical content

# Who can tell whether a finding is present (T1.2 doc, "observability"):
#   reported  = a parent can say it without help ("he had a fit", "blood in the stool")
#   guided    = a parent can check it if the app explains how (count breaths, look at the palms)
#   clinician = needs an examiner or an instrument (skin pinch, SpO2, MUAC); never asked
OBSERVABILITY = ("reported", "guided", "clinician")


class Finding(Concept):
    type: Literal["Finding"] = "Finding"
    subClassOf: list[str] = Field(default_factory=list)
    hidden: SearchTerms = Field(default_factory=SearchTerms)
    observability: Literal["reported", "guided", "clinician"]
    thresholds: list[Threshold] = Field(default_factory=list)
    exactMatch: list[str] = Field(default_factory=list)   # HPO ids (HP:0001945)
    closeMatch: list[str] = Field(default_factory=list)
    supportedBy: list[Citation] = Field(default_factory=list)
    # Stage 0 keyword flags (backend/agent/safety_rules/*.yaml) whose keywords this
    # concept takes over. ontology/coverage.py proves every old keyword has a home.
    legacyFlags: list[str] = Field(default_factory=list)

    @field_validator("exactMatch", "closeMatch")
    @classmethod
    def _hpo(cls, v: list[str]) -> list[str]:
        for code in v:
            if not HPO_RE.match(code):
                raise ValueError(f"{code!r} is not an HPO id like HP:0001945")
        return v


class DangerSign(Finding):
    """A Finding that signals serious illness.

    generalDangerSign  one of the IMCI *general* danger signs of the sick child
                       (2 months to 5 years); any one makes a pink classification an emergency.
    emergencyFor       IMCI age bands (AgeGroup ids) in which this sign ALONE means
                       emergency (decision D1: IMCI general danger signs, WHO ETAT
                       emergency signs, non-blanching rash, bulging fontanelle).
                       Empty = serious, but the urgency comes from the triage rules.
    """

    type: Literal["DangerSign"] = "DangerSign"  # type: ignore[assignment]
    generalDangerSign: bool = False
    emergencyFor: list[str] = Field(default_factory=list)


class AssessmentGroup(Concept):
    """One box of an IMCI chart: classifications that answer the same question.

    Inside a group the most severe classification whose rule fires wins (pink over yellow
    over green); the `isDefault` classification applies when none fires. Different groups
    never compete: the child's urgency is the most urgent result over all groups.

    entryAny   Findings that start the assessment (diarrhoea starts the dehydration box);
               empty = every child of the age is assessed.
    """

    type: Literal["AssessmentGroup"] = "AssessmentGroup"
    appliesToAge: list[str] = Field(min_length=1)          # AgeGroup ids
    entryAny: list[str] = Field(default_factory=list)      # Finding ids


class Classification(Concept):
    """An IMCI classification, or a Pedix rule outcome that has no IMCI row (decision D2c, Q3).

    hasUrgency   explicit UrgencyLevel id. Required for every classification of the sick
                 young infant (under 2 months): the colour mapping asks about a GENERAL danger
                 sign, which IMCI defines only from 2 months, so it must not be applied there.
    group        the AssessmentGroup this classification belongs to (None for Pedix rules)
    isDefault    the green "nothing found" classification of its group; concluded by no rule
    """

    type: Literal["Classification"] = "Classification"
    color: Literal["pink", "yellow", "green"]
    appliesToAge: list[str] = Field(default_factory=list)          # AgeGroup ids
    group: Optional[str] = None
    isDefault: bool = False
    hasUrgency: Optional[str] = None       # explicit UrgencyLevel id; else derived from ColorMapping
    recommends: list[str] = Field(default_factory=list)           # Action / CareSetting ids
    closeMatch: list[str] = Field(default_factory=list)           # ICD-11 codes
    supportedBy: list[Citation] = Field(default_factory=list)

    @field_validator("closeMatch")
    @classmethod
    def _icd(cls, v: list[str]) -> list[str]:
        for code in v:
            if not ICD11_RE.match(code):
                raise ValueError(f"{code!r} does not look like an ICD-11 code")
        return v

    @model_validator(mode="after")
    def _default_shape(self) -> "Classification":
        if self.isDefault and (self.group is None or self.color != "green"):
            raise ValueError("a default classification must be green and belong to a group")
        return self


class Medication(Concept):
    """A medicine a parent may mention or ask about. PedOnto only records when NOT to give
    it at home; Pedix never computes doses.

    contraindicatedFor  AgeGroup ids in which the medicine should not be given at home
    minAgeDays          do not give below this age in days (months count as 30 days and
                        years as 365, as in common/age_utils.py; "under 2 years" = 720)
    avoidWith           Finding ids: do not give when any of them is present
                        (e.g. ibuprofen with suspected dengue or bleeding)
    openfdaName         generic name for the OpenFDA lookup of the Medication agent
    """

    type: Literal["Medication"] = "Medication"
    hidden: SearchTerms = Field(default_factory=SearchTerms)
    contraindicatedFor: list[str] = Field(default_factory=list)
    minAgeDays: Optional[int] = Field(default=None, ge=1)
    avoidWith: list[str] = Field(default_factory=list)
    openfdaName: Optional[str] = None
    supportedBy: list[Citation] = Field(default_factory=list)


class EvidenceSource(_Strict):
    id: str
    type: Literal["EvidenceSource"] = "EvidenceSource"
    title: str
    publisher: str
    year: Optional[int] = None
    url: Optional[str] = None
    license: str                             # e.g. "CC BY-NC-SA 3.0 IGO", "All rights reserved"
    # logic_only = we encode the clinical logic, never copy or ingest the text
    usage: Literal["logic_only", "ingested", "reference"]

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id {v!r} must look like PO:snake_case")
        return v


class AtLeast(_Strict):
    """"At least `n` of these findings" (IMCI dehydration: two of three signs)."""

    n: int = Field(ge=2)
    of: list[str] = Field(min_length=2)

    @model_validator(mode="after")
    def _n_fits(self) -> "AtLeast":
        if self.n > len(self.of):
            raise ValueError(f"n={self.n} but only {len(self.of)} findings listed")
        return self


class TriageRule(_Strict):
    """All conditions given must hold: every `requiresAll`, one of `requiresAny` (when listed),
    `requiresAtLeast.n` of its list, and none of `excludes`. A Finding counts as present when
    one of its subclasses is present."""

    id: str
    type: Literal["TriageRule"] = "TriageRule"
    description: Optional[LocalizedText] = None
    appliesToAge: list[str] = Field(min_length=1)
    requiresAll: list[str] = Field(default_factory=list)
    requiresAny: list[str] = Field(default_factory=list)
    requiresAtLeast: Optional[AtLeast] = None
    excludes: list[str] = Field(default_factory=list)
    concludes: str                           # Classification id
    supportedBy: list[Citation] = Field(min_length=1)   # a rule without a source is invalid
    version: str = "1.0.0"

    @field_validator("id")
    @classmethod
    def _id_shape(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id {v!r} must look like PO:snake_case")
        return v

    @model_validator(mode="after")
    def _has_condition(self) -> "TriageRule":
        if not (self.requiresAll or self.requiresAny or self.requiresAtLeast):
            raise ValueError("a rule needs requiresAll, requiresAny or requiresAtLeast")
        return self


Record = Annotated[
    Union[AgeGroup, UrgencyLevel, CareSetting, Action, ColorMapping,
          Finding, DangerSign, AssessmentGroup, Classification, Medication, EvidenceSource, TriageRule],
    Field(discriminator="type"),
]
