"""Load and check ontology/interview.yaml: the words and question groups of the parent interview.

    from ontology.interview import load_interview
    spec = load_interview(onto)
    spec.questions["PO:ds_stiff_neck"].vi
    spec.group("danger").options

It is kept apart from the clinical records in ontology/src/ on purpose: rewording a question must not change
the ontology version or fingerprint that every answer records.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .loader import Ontology, OntologyError
from .schema import MEASURES

SOURCE = Path(__file__).resolve().parent / "interview.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Text(_Strict):
    en: str = Field(min_length=1)
    vi: str = Field(min_length=1)

    def get(self, lang: str) -> str:
        return self.vi if lang == "vi" else self.en


class GroupOption(Text):
    id: str                                                  # Finding id
    covers: list[str] = Field(default_factory=list)          # findings a "none of these" also rules out


class Group(_Strict):
    id: str
    question: Text
    question_first: Optional[Text] = None
    options: list[GroupOption] = Field(min_length=2)

    @property
    def findings(self) -> list[str]:
        return [f for o in self.options for f in (o.id, *o.covers)]


class DurationOption(Text):
    days: float = Field(gt=0)


class Duration(_Strict):
    id: str                                                  # a measure of the rule engine, e.g. fever_duration
    about: str                                               # asked only when this finding is present
    answers: list[str] = Field(min_length=1)                 # findings the number of days decides
    question: Text
    options: list[DurationOption] = Field(min_length=2)


class InterviewSpec(_Strict):
    groups: list[Group]
    durations: list[Duration]
    questions: dict[str, Text]

    def group(self, id_: str) -> Group:
        return next(g for g in self.groups if g.id == id_)


def _problems(spec: InterviewSpec, onto: Ontology) -> list[str]:
    out: list[str] = []
    askable = {f.id for f in onto.by_type("Finding", "DangerSign") if f.observability != "clinician"}
    for id_ in sorted(askable - set(spec.questions)):
        out.append(f"interview.yaml: no question for {id_}")
    for id_ in sorted(set(spec.questions) - askable):
        out.append(f"interview.yaml: question for {id_}, which is not a finding a parent can answer")
    ids = [g.id for g in spec.groups] + [d.id for d in spec.durations]
    out += [f"interview.yaml: id {i!r} is used twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for needed in ("danger", "other_symptoms"):
        if needed not in ids:
            out.append(f"interview.yaml: the group {needed!r} is missing")
    seen: dict[str, str] = {}
    for g in spec.groups:
        for f in g.findings:
            if f not in askable:
                out.append(f"interview.yaml: group {g.id!r} names {f}, which is not a finding a parent can answer")
            if g.id == "other_symptoms":                     # main symptoms may also be asked elsewhere
                continue
            if f in seen:
                out.append(f"interview.yaml: {f} is in the groups {seen[f]!r} and {g.id!r}")
            seen[f] = g.id
    for d in spec.durations:
        if d.id not in MEASURES or MEASURES[d.id] != "day":
            out.append(f"interview.yaml: {d.id!r} is not a duration the rule engine knows")
        for f in (d.about, *d.answers):
            if f not in askable:
                out.append(f"interview.yaml: duration {d.id!r} names {f}, which is not a finding a parent can answer")
                continue
        for f in d.answers:
            if f in askable and not any(t.measure == d.id for t in onto.get(f).thresholds):
                out.append(f"interview.yaml: {f} has no {d.id} threshold")
    return out


def load_interview(onto: Ontology, path: Path = SOURCE) -> InterviewSpec:
    try:
        spec = InterviewSpec.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except ValidationError as exc:
        raise OntologyError([f"interview.yaml: {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]) from exc
    problems = _problems(spec, onto)
    if problems:
        raise OntologyError(problems)
    return spec
