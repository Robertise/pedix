"""
The interview planner: which questions to ask next, and when there is enough to answer.

Pure and deterministic: no LLM, no I/O. After every Intake the graph asks this module one thing:

    "Is there still something unknown, related to THIS child, that could make the answer more urgent?"

  * candidates   come from the rule engine (`Assessment.questions`): unknown findings that would raise the urgency;
  * relevance    keeps those that belong to the same IMCI box as a symptom the child has, plus the few concepts the
                 Intake model suggested. The model can only point at candidates; it cannot invent a question;
  * grouping     turns related findings into one tick-list, and "how long" findings into one choice;
  * limits       see `Limits`: three rounds are normal; two more are allowed only while a relevant unknown could still
                 make the case urgent or an emergency.

Order of a first round: age, then the general danger signs, then the other main symptoms, as in the IMCI charts.
The words are in ontology/interview.yaml.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

from common.text_normalize import fold

from . import routing

PRESENT, ABSENT, UNKNOWN = "present", "absent", "unknown"
KNOWN = (PRESENT, ABSENT)

AGE = "age"
DANGER = "danger"
OTHER = "other_symptoms"

# Why the interview ended (state["interview"]["stop"])
STOP_EMERGENCY = "emergency"        # an emergency sign is present: answer now
STOP_URGENT = "urgent"              # a rule already says urgent and the danger signs were asked
STOP_ENOUGH = "enough"              # nothing relevant left that could change the answer
STOP_SKIPPED = "skipped"            # the parent pressed Skip
STOP_LIMIT = "limit"                # out of rounds or questions
STOP_NO_AGE = "age_unknown"         # the parent did not give an age: the rules cannot be applied

FONTANELLE_CLOSED_DAYS = 540        # ~18 months: the soft spot has closed
FONTANELLE_SIGNS = {"PO:ds_bulging_fontanelle", "PO:fd_sunken_fontanelle"}
BREASTFED_DAYS = 180                # breastfeeding questions only make sense for a young baby
BREASTFEEDING_SIGNS = {"PO:fd_poor_attachment", "PO:fd_ineffective_suckling", "PO:fd_few_breastfeeds",
                       "PO:fd_other_foods_drinks", "PO:fd_spitting_up"}
STAND_IN_AGE_DAYS = 365             # used only to recognise emergency signs while the age is unknown
MAX_UNKNOWN_SHOWN = 3
# A reply that only says no, after folding: "No, none of those." / "Không, không có dấu hiệu nào."
_PLAIN_NO = re.compile(r"(?:no|nope|none|khong)(?: (?:no|none|not|khong|of|these|those|them|co|dau hieu|trieu chung|cai|gi|"
                       r"nao|ca|het|trong so do|a))*")


@dataclass(frozen=True)
class Limits:
    per_round: int = 3
    usual_rounds: int = 3           # soft limit: enough for almost every child
    max_rounds: int = 5             # hard limit: rounds 4 and 5 only while the case is still uncertain
    usual_total: int = 7
    max_total: int = 11
    extra_per_round: int = 2        # an extra round is shorter


LIMITS = Limits()


@dataclass
class Plan:
    items: list[dict[str, Any]] = field(default_factory=list)
    stop: Optional[str] = None
    keys: list[str] = field(default_factory=list)            # question keys, remembered so none is asked twice
    unknown: list[str] = field(default_factory=list)         # relevant findings still unknown when it stopped
    danger_unknown: list[str] = field(default_factory=list)  # danger signs still unknown when it stopped
    extended: bool = False                                   # this round is beyond the usual limit


def update_findings(before: Mapping[str, str], new: Mapping[str, str]) -> dict[str, str]:
    """Add newer statuses to older ones. Present is never taken back; a clear answer replaces "unknown"."""
    out = dict(before)
    for finding, status in new.items():
        if out.get(finding) == PRESENT or status not in (PRESENT, ABSENT, UNKNOWN):
            continue
        if status in KNOWN or finding not in out:
            out[finding] = status
    return out


class Interviewer:
    def __init__(self, onto, engine, spec, limits: Limits = LIMITS) -> None:
        self.onto, self.engine, self.spec, self.limits = onto, engine, spec, limits
        self._groups = onto.by_type("AssessmentGroup")
        self._rules = [(r, set(r.requiresAll) | set(r.requiresAny)
                        | set(r.requiresAtLeast.of if r.requiresAtLeast else [])) for r in onto.by_type("TriageRule")]
        self._findings = {f.id: f for f in onto.by_type("Finding", "DangerSign")}
        self._key_of: dict[str, str] = {}                     # finding -> the question that covers it
        for group in spec.groups:
            if group.id != OTHER:
                self._key_of.update({f: group.id for f in group.findings})
        for duration in spec.durations:
            self._key_of.update({f: duration.id for f in duration.answers})
        self._group = {g.id: g for g in spec.groups}
        self._duration = {d.id: d for d in spec.durations}

    # ---- relevance ---------------------------------------------------------------------------------

    def _related(self, age_days: int, present: set[str]) -> set[str]:
        """Findings named by a rule of an IMCI box this child is in, or by a rule that already matches in part,
        plus the more specific forms of what is present."""
        in_age = lambda ages: any(self.onto.get(a).contains(age_days) for a in ages)      # noqa: E731
        active = {g.id for g in self._groups if in_age(g.appliesToAge) and set(g.entryAny) & present}
        related: set[str] = set()
        for rule, named in self._rules:
            if not in_age(rule.appliesToAge):
                continue
            group = self.onto.get(rule.concludes).group
            if group in active or (group is None and len(named) > 1 and named & present):
                related |= named
        related |= {f.id for f in self._findings.values() if set(f.subClassOf) & present}
        return related - present

    def _fits_age(self, finding: str, age_days: int) -> bool:
        if finding in FONTANELLE_SIGNS:
            return age_days < FONTANELLE_CLOSED_DAYS
        if finding in BREASTFEEDING_SIGNS:
            return age_days < BREASTFED_DAYS
        return True

    def _candidates(self, assessment, statuses: Mapping[str, str], suggested: Iterable[str], asked: set[str]) -> list:
        """The engine's open questions that matter for this child, most useful first."""
        present = {f for f, s in statuses.items() if s == PRESENT}
        related = self._related(assessment.age_days, present)
        suggested = set(suggested)
        out = [q for q in assessment.questions
               if (q.finding in related or q.finding in suggested)
               and self._key_of.get(q.finding) != DANGER
               and self._key_of.get(q.finding, q.finding) not in asked and q.finding not in asked
               and self._fits_age(q.finding, assessment.age_days)]
        return sorted(out, key=lambda q: (q.needs_others, routing.rank(q.raises_to), q.finding not in suggested,
                                          q.observability != "reported", -len(q.because), q.finding))

    # ---- items -------------------------------------------------------------------------------------

    def _age_item(self, locale) -> dict[str, Any]:
        return {"id": AGE, "kind": "age", "question": locale.t("age_question_short"), "options": locale.tl("age_options")}

    def _group_item(self, key: str, statuses: Mapping[str, str], lang: str, locale, *, first: bool = False) -> Optional[dict]:
        group = self._group[key]
        options = [{"id": o.id, "label": o.get(lang)} for o in group.options if statuses.get(o.id) not in KNOWN]
        if not options:
            return None
        text = group.question_first if first and group.question_first else group.question
        return {"id": key, "kind": "multi", "question": text.get(lang), "options": options,
                "none_label": locale.t("clarify_none_label")}

    def _item(self, question, statuses: Mapping[str, str], lang: str, locale) -> Optional[dict[str, Any]]:
        key = self._key_of.get(question.finding, question.finding)
        if key in self._duration:
            d = self._duration[key]
            if statuses.get(d.about) != PRESENT:
                return None
            return {"id": key, "kind": "choice", "question": d.question.get(lang), "options": [o.get(lang) for o in d.options]}
        if key in self._group:
            item = self._group_item(key, statuses, lang, locale)
            if item and len(item["options"]) > 1:
                return item
        return {"id": question.finding, "kind": "yes_no", "question": self.spec.questions[question.finding].get(lang),
                "symptom": self.onto.label(question.finding, lang), "options": locale.tl("clarify_item_options"),
                "raises_to": question.raises_to}

    # ---- the decision --------------------------------------------------------------------------------

    def plan(self, *, age_days: Optional[int], findings: Mapping[str, str], measurements: Mapping[str, float],
             locale, asked: Iterable[str] = (), suggested: Iterable[str] = (), rounds: int = 0, total: int = 0,
             skipped: bool = False) -> Plan:
        """What to ask in round `rounds + 1`, or why to stop. `total` counts the questions asked so far."""
        lang = locale.lang if locale.lang in ("en", "vi") else "en"
        asked, limits = set(asked), self.limits
        assessment = self.engine.assess(STAND_IN_AGE_DAYS if age_days is None else age_days, findings, measurements,
                                        with_questions=age_days is not None)
        if (age_days is None and assessment.emergency_signs) or (age_days is not None and assessment.urgency == "emergency"):
            return Plan(stop=STOP_EMERGENCY)
        statuses = assessment.statuses
        danger = self._group_item(DANGER, statuses, lang, locale)
        danger_unknown = [o["id"] for o in danger["options"]] if danger else []
        open_questions = self._candidates(assessment, statuses, suggested, asked) if age_days is not None else []

        def stop(reason: str) -> Plan:
            return Plan(stop=reason, unknown=[q.finding for q in open_questions[:MAX_UNKNOWN_SHOWN]],
                        danger_unknown=danger_unknown)

        if skipped:
            return stop(STOP_SKIPPED)
        if age_days is None and AGE in asked:
            return stop(STOP_NO_AGE)

        items: list[dict[str, Any]] = []
        keys: list[str] = []

        def add(item: Optional[dict[str, Any]], covers: Iterable[str] = ()) -> None:
            if item and item["id"] not in keys:
                items.append(item)
                keys.append(item["id"])

        if age_days is None:
            add(self._age_item(locale))
        if DANGER not in asked:
            add(danger)
        if assessment.urgency == "urgent" and age_days is not None:
            return Plan(items=items, keys=keys) if items and rounds < limits.max_rounds else stop(STOP_URGENT)

        # Beyond the usual limit, go on only while a relevant unknown could by itself make this urgent or worse.
        extended = rounds >= limits.usual_rounds or total >= limits.usual_total
        candidates = open_questions
        if extended:
            candidates = [q for q in open_questions if not q.needs_others and routing.rank(q.raises_to) <= routing.rank("urgent")]
            room = min(limits.extra_per_round, limits.max_total - total)
        else:
            room = min(limits.per_round, limits.usual_total - total)
        out_of_rounds = rounds >= limits.max_rounds or room <= 0

        has_symptom = any(s == PRESENT for s in statuses.values())
        other = None
        if OTHER not in asked and not extended:
            other = self._group_item(OTHER, statuses, lang, locale, first=not has_symptom)
        reserve = 1 if other else 0
        for q in candidates:
            if len(items) + reserve >= room:
                break
            add(self._item(q, statuses, lang, locale))
        add(other)
        if not items:
            return stop(STOP_LIMIT if extended and open_questions else STOP_ENOUGH)
        if out_of_rounds:
            return stop(STOP_LIMIT)
        items, keys = items[:room], keys[:room]
        return Plan(items=items, keys=keys, extended=extended)

    # ---- reading the reply -----------------------------------------------------------------------------

    def answers_from_text(self, items: Iterable[Mapping[str, Any]], text: str) -> list[dict[str, Any]]:
        """Structured answers for a TYPED reply, only where the words leave no doubt: an option of a "how long"
        question written out, or a bare "no / none of these" to the whole card. The rest is left to Matcher and model."""
        folded = " ".join(re.findall(r"[a-z0-9]+", fold(text)))
        none = bool(_PLAIN_NO.fullmatch(folded))
        out: list[dict[str, Any]] = []
        for item in items:
            kind = item.get("kind", "yes_no")
            if kind == "choice":
                written = [(len(o), i) for i, o in enumerate(item["options"])
                           if f" {' '.join(re.findall(r'[a-z0-9]+', fold(o)))} " in f" {folded} "]
                if written:
                    out.append({"item_id": item["id"], "value": max(written)[1]})
            elif none and kind in ("multi", "yes_no"):
                out.append({"item_id": item["id"], "value": [] if kind == "multi" else "no"})
        return out

    def read_answers(self, items: Iterable[Mapping[str, Any]], answers: Iterable[Mapping[str, Any]]
                     ) -> tuple[dict[str, str], dict[str, float], Optional[int]]:
        """(findings, measurements, age_days) from the card. Only questions that were really asked count, and a
        malformed value is ignored: the finding then stays unknown."""
        asked = {i["id"]: i for i in items}
        findings: dict[str, str] = {}
        measurements: dict[str, float] = {}
        age: Optional[int] = None
        for answer in answers:
            item, value = asked.get(answer.get("item_id")), answer.get("value")
            if item is None:
                continue
            kind = item.get("kind", "yes_no")
            if kind == "yes_no":
                status = {"yes": PRESENT, "no": ABSENT, "unsure": UNKNOWN}.get(value) if isinstance(value, str) else None
                if status:
                    findings[item["id"]] = status
            elif kind == "age":
                age = age_from_answer(value)
            elif kind == "choice":
                duration = self._duration.get(item["id"])
                if duration and isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(duration.options):
                    measurements[item["id"]] = duration.options[value].days
            elif kind == "multi" and isinstance(value, list):
                offered = {o["id"] for o in item["options"]}
                if value:                                     # unticked options stay unknown: the parent did not deny them
                    findings.update({f: PRESENT for f in value if isinstance(f, str) and f in offered})
                else:                                         # "none of these"
                    covers = {o.id: o.covers for o in self._group[item["id"]].options}
                    findings.update({f: ABSENT for o in offered for f in (o, *covers.get(o, ()))})
        return findings, measurements, age


AGE_UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}      # as in common/age_utils.py


def age_from_answer(value: Any) -> Optional[int]:
    """{"n": 4, "unit": "years"} -> 1460. None for anything that is not a plausible child's age."""
    if not isinstance(value, Mapping):
        return None
    n, unit = value.get("n"), str(value.get("unit", "")).rstrip("s")
    if isinstance(n, bool) or not isinstance(n, (int, float)) or unit not in AGE_UNIT_DAYS or not 0 <= n < 1000:
        return None
    days = int(n * AGE_UNIT_DAYS[unit])
    return days if days <= 18 * 365 else None
