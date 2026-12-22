"""The PedOnto rule engine: findings with three values in, an urgency and the next questions out.

    from ontology import load_ontology
    from pedonto import Engine

    engine = Engine(load_ontology())
    a = engine.assess(age_days=65, statuses={"PO:fd_fever": "present"}, measurements={"temperature": 38.4})
    a.urgency            # "urgent"          what is certain from what is known
    a.fired_rules        # which rules fired, what matched, where they come from
    a.questions          # unknown findings that would raise the urgency, most useful first

What it adds to `ontology/reference.py` (the two-valued evaluator it is tested against):

* every finding is present, absent or unknown, and a rule is true, false or unknown (Kleene logic);
* `urgency` is a floor: it uses only what is certain, so asking more can raise it and never lower it;
* `questions` names the unknown findings that would raise it, so the agents ask what matters;
* a measurement beats the parent's word: "fever" with 37.8 at 65 days (cut-off 38.0) is not a fever,
  the finding becomes unknown and is listed in `conflicts`, so the parent is asked once more.

For fully known inputs the answer equals the reference evaluator (differential test in
backend/tests/test_pedonto_engine.py). The engine never calls an LLM and never changes the ontology.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Mapping, Optional

from ontology.loader import Ontology

from .matcher import ABSENT, PRESENT, UNKNOWN, Matcher

_COLOR_SEVERITY = {"pink": 0, "yellow": 1, "green": 2}
_T, _F, _U = True, False, None          # a rule or finding: true, false, unknown


# ---- three-valued helpers ---------------------------------------------------------------------------

def _all(values: Iterable[Optional[bool]]) -> Optional[bool]:
    values = list(values)
    if any(v is _F for v in values):
        return _F
    return _U if any(v is _U for v in values) else _T


def _any(values: Iterable[Optional[bool]]) -> Optional[bool]:
    values = list(values)
    if any(v is _T for v in values):
        return _T
    return _U if any(v is _U for v in values) else _F


def _not(value: Optional[bool]) -> Optional[bool]:
    return _U if value is _U else (not value)


def rule_value(rule, status: Callable[[str], Optional[bool]]) -> Optional[bool]:
    """True when the rule fires for sure, False when it cannot, None while the unknowns decide."""
    parts = [status(f) for f in rule.requiresAll]
    if rule.requiresAny:
        parts.append(_any(status(f) for f in rule.requiresAny))
    if rule.requiresAtLeast:
        values = [status(f) for f in rule.requiresAtLeast.of]
        present, unknown = sum(v is _T for v in values), sum(v is _U for v in values)
        parts.append(_T if present >= rule.requiresAtLeast.n
                     else _F if present + unknown < rule.requiresAtLeast.n else _U)
    if rule.excludes:
        parts.append(_not(_any(status(f) for f in rule.excludes)))
    return _all(parts)


# ---- result types -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class FiredRule:
    rule: str
    classification: str
    urgency: str
    matched: tuple[str, ...]            # findings that made the rule true
    sources: tuple[tuple[str, Optional[str]], ...]    # (EvidenceSource id, page)


@dataclass(frozen=True)
class Question:
    """An unknown finding whose answer could raise the urgency."""
    finding: str
    raises_to: str                      # the most urgent level it could reach
    because: tuple[str, ...]            # rule ids (and the finding itself when it is enough alone)
    observability: str                  # reported | guided
    needs_others: bool = False          # True: only together with other unknown findings of the same rule


@dataclass(frozen=True)
class Conflict:
    finding: str
    said: str                           # what the message said
    measure: str
    value: float
    threshold_met: bool


@dataclass
class Assessment:
    urgency: Optional[str]              # None: no rule, default or danger sign applies yet
    urgency_if_unmentioned_absent: Optional[str] = None   # the answer if every finding not mentioned were absent
    classifications: list[str] = field(default_factory=list)
    fired_rules: list[FiredRule] = field(default_factory=list)
    emergency_signs: list[str] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    general_danger_sign: bool = False
    statuses: dict[str, str] = field(default_factory=dict)      # every finding after measurements and the tree
    sources: list[tuple[str, Optional[str]]] = field(default_factory=list)
    age_days: int = 0
    ontology_version: str = ""
    ontology_fingerprint: str = ""

    def as_dict(self) -> dict:
        return {
            "urgency": self.urgency,
            "urgency_if_unmentioned_absent": self.urgency_if_unmentioned_absent,
            "classifications": self.classifications,
            "fired_rules": [{"rule": f.rule, "classification": f.classification, "urgency": f.urgency,
                             "matched": list(f.matched),
                             "sources": [{"source": s, "page": p} for s, p in f.sources]}
                            for f in self.fired_rules],
            "emergency_signs": self.emergency_signs,
            "questions": [{"finding": q.finding, "raises_to": q.raises_to, "because": list(q.because),
                           "observability": q.observability, "needs_others": q.needs_others}
                          for q in self.questions],
            "conflicts": [c.__dict__ for c in self.conflicts],
            "general_danger_sign": self.general_danger_sign,
            "sources": [{"source": s, "page": p} for s, p in self.sources],
            "age_days": self.age_days,
            "ontology_version": self.ontology_version,
            "ontology_fingerprint": self.ontology_fingerprint,
        }


@dataclass
class _Decision:
    winners: list[str]
    fired: dict[str, list[str]]
    emergency_signs: list[str]
    gds: bool
    rank: Optional[int]                 # best (lowest) urgency rank, None when nothing applies


# ---- the engine -------------------------------------------------------------------------------------

class Engine:
    def __init__(self, onto: Ontology) -> None:
        self.onto = onto
        self._findings = {f.id: f for f in onto.by_type("Finding", "DangerSign")}
        self._children: dict[str, set[str]] = {}
        for f in self._findings.values():
            for parent in f.subClassOf:
                self._children.setdefault(parent, set()).add(f.id)
        self._rules = onto.by_type("TriageRule")
        self._groups = onto.by_type("AssessmentGroup")
        self._defaults = {g.id: [c for c in onto.by_type("Classification") if c.group == g.id and c.isDefault]
                          for g in self._groups}
        self._levels = {u.rank: u.value for u in onto.by_type("UrgencyLevel")}
        self._rank_of = {u.value: u.rank for u in onto.by_type("UrgencyLevel")}
        self._ancestors = {f: onto.ancestors(f) for f in self._findings}

    # -- inputs ------------------------------------------------------------------------------------

    def _descendants(self, finding: str) -> set[str]:
        out, stack = set(), [finding]
        while stack:
            for child in self._children.get(stack.pop(), ()):
                if child not in out:
                    out.add(child)
                    stack.append(child)
        return out

    def _statuses(self, age_days: int, statuses: Mapping[str, str], measurements: Mapping[str, float],
                  unlisted: str) -> tuple[dict[str, str], list[Conflict]]:
        """Every finding gets present / absent / unknown: the message, then the measurements, then the tree."""
        st = {f: s for f, s in statuses.items() if f in self._findings}
        conflicts: list[Conflict] = []
        for finding in self._findings.values():
            if not finding.thresholds:
                continue
            threshold = self.onto.threshold_for(finding.id, age_days)
            if threshold is None or threshold.measure not in measurements:
                continue
            value = measurements[threshold.measure]
            met = threshold.met(value)
            said = st.get(finding.id)
            if met:
                st[finding.id] = PRESENT
            elif said == PRESENT:
                st[finding.id] = UNKNOWN       # the number does not support the word: ask again
                conflicts.append(Conflict(finding.id, said, threshold.measure, value, False))
            else:
                st[finding.id] = ABSENT
        # present reaches up the tree, absent reaches down, so rules that name a parent see it
        for f in [f for f, s in st.items() if s == PRESENT]:
            for a in self._ancestors[f]:
                st[a] = PRESENT
        for f in [f for f, s in st.items() if s == ABSENT]:
            for d in self._descendants(f):
                if st.get(d) != PRESENT:
                    st[d] = ABSENT
        full = {f: st.get(f, unlisted) for f in self._findings}
        return full, conflicts

    # -- one decision from the current statuses ----------------------------------------------------

    def _decide(self, age_days: int, st: Mapping[str, str]) -> _Decision:
        onto = self.onto
        in_age = lambda ages: any(onto.get(a).contains(age_days) for a in ages)      # noqa: E731
        truth = lambda f: _T if st.get(f) == PRESENT else (_F if st.get(f) == ABSENT else _U)  # noqa: E731
        present = {f for f, s in st.items() if s == PRESENT}
        gds = onto.get("PO:band_child").contains(age_days) and any(
            getattr(self._findings[f], "generalDangerSign", False) for f in present)

        fired: dict[str, list[str]] = {}
        for rule in self._rules:
            if in_age(rule.appliesToAge) and rule_value(rule, truth) is _T:
                fired.setdefault(rule.concludes, []).append(rule.id)
        winners: list[str] = []
        by_group: dict[Optional[str], list[str]] = {}
        for cls_id in fired:
            by_group.setdefault(onto.get(cls_id).group, []).append(cls_id)
        for group_id, members in by_group.items():
            if group_id is None:
                winners += members
            else:
                winners.append(min(members, key=lambda c: (_COLOR_SEVERITY[onto.get(c).color],
                                                          onto.urgency_of(c, gds).rank)))
        for group in self._groups:
            assessed = in_age(group.appliesToAge) and (not group.entryAny or any(f in present for f in group.entryAny))
            if assessed and group.id not in by_group:
                winners += [c.id for c in self._defaults[group.id] if not c.appliesToAge or in_age(c.appliesToAge)]
        emergency = [f for f in sorted(present)
                     if getattr(self._findings[f], "emergencyFor", None) and in_age(self._findings[f].emergencyFor)]
        ranks = [onto.urgency_of(c, gds).rank for c in winners]
        if emergency:
            ranks.append(self._rank_of["emergency"])
        return _Decision(winners, fired, emergency, gds, min(ranks) if ranks else None)

    # -- questions ---------------------------------------------------------------------------------

    def _questions(self, age_days: int, st: dict[str, str], base: _Decision) -> list[Question]:
        """Unknown findings that, if present, would make the answer more urgent."""
        onto = self.onto
        unknown = [f for f, s in st.items() if s == UNKNOWN and self._findings[f].observability != "clinician"]
        alone: dict[str, int] = {}                       # finding -> best rank when it is enough by itself
        together: dict[str, int] = {}                    # finding -> best rank when other unknowns are needed too
        why: dict[str, set[str]] = {}

        def consider(assume: list[str], reasons: Iterable[str], credit: Iterable[str]) -> None:
            trial = dict(st)
            for f in assume:
                trial[f] = PRESENT
                for a in self._ancestors[f]:
                    trial[a] = PRESENT
            rank = self._decide(age_days, trial).rank
            if rank is None or (base.rank is not None and rank >= base.rank):
                return
            target = alone if len(assume) == 1 else together
            for f in credit:
                target[f] = min(target.get(f, 99), rank)
                why.setdefault(f, set()).update(reasons)

        for f in unknown:                                # one finding is enough
            consider([f], [f], [f])
        in_age = lambda ages: any(onto.get(a).contains(age_days) for a in ages)      # noqa: E731
        truth = lambda f: _T if st.get(f) == PRESENT else (_F if st.get(f) == ABSENT else _U)  # noqa: E731
        for rule in self._rules:                         # a rule that needs several unknown findings
            if not in_age(rule.appliesToAge) or rule_value(rule, truth) is not _U:
                continue
            need = [f for f in rule.requiresAll if truth(f) is _U]
            if rule.requiresAtLeast:
                have = sum(truth(f) is _T for f in rule.requiresAtLeast.of)
                pool = [f for f in rule.requiresAtLeast.of if truth(f) is _U]
                need += pool[:max(0, rule.requiresAtLeast.n - have)]
            if rule.requiresAny and not any(truth(f) is _T for f in rule.requiresAny):
                options = [f for f in rule.requiresAny if truth(f) is _U]
                for option in options:
                    consider(need + [option], [rule.id], [f for f in need + [option] if f in unknown])
                continue
            if need:
                consider(need, [rule.id], [f for f in need if f in unknown])
        questions = [Question(f, self._levels[alone.get(f, together.get(f))], tuple(sorted(why[f])),
                              self._findings[f].observability, needs_others=f not in alone)
                     for f in set(alone) | set(together)]
        return sorted(questions, key=lambda q: (self._rank_of[q.raises_to], -len(q.because), q.finding))

    # -- public ------------------------------------------------------------------------------------

    def assess(self, age_days: int, statuses: Optional[Mapping[str, str]] = None,
               measurements: Optional[Mapping[str, float]] = None, *, unlisted: str = UNKNOWN,
               with_questions: bool = True) -> Assessment:
        """Urgency for a child of `age_days` from finding statuses and measurements.

        `statuses` maps finding ids to "present" / "absent" / "unknown" (what the matcher returns);
        ids that are not findings (medicines) are ignored. `unlisted` is the status of every finding the
        message does not mention: "unknown" in the product, "absent" for the differential test.
        `with_questions=False` skips the search for next questions (about 20 ms of the 25 ms an answer takes).
        """
        if not isinstance(age_days, int) or age_days < 0:
            raise ValueError("age_days must be a whole number of days, 0 or more")
        if unlisted not in (PRESENT, ABSENT, UNKNOWN):
            raise ValueError(f"unlisted must be present, absent or unknown, not {unlisted!r}")
        st, conflicts = self._statuses(age_days, statuses or {}, measurements or {}, unlisted)
        decision = self._decide(age_days, st)
        onto = self.onto

        fired = []
        for cls_id, rule_ids in decision.fired.items():
            for rule_id in rule_ids:
                rule = onto.get(rule_id)
                wanted = list(rule.requiresAll) + list(rule.requiresAny) + \
                    (list(rule.requiresAtLeast.of) if rule.requiresAtLeast else [])
                fired.append(FiredRule(
                    rule_id, cls_id, onto.urgency_of(cls_id, decision.gds).value,
                    tuple(f for f in wanted if st.get(f) == PRESENT),
                    tuple((c.source, c.page) for c in rule.supportedBy)))
        sources: list[tuple[str, Optional[str]]] = []
        for item in [s for f in fired for s in f.sources] + \
                [(c.source, c.page) for cid in decision.winners for c in onto.get(cid).supportedBy] + \
                [(c.source, c.page) for f in decision.emergency_signs for c in self._findings[f].supportedBy]:
            if item not in sources:
                sources.append(item)
        closed = decision
        if unlisted != ABSENT:      # the same input with every unmentioned finding absent
            closed_st = {f: (ABSENT if s == UNKNOWN else s) for f, s in st.items()}
            closed = self._decide(age_days, closed_st)
        return Assessment(
            urgency=None if decision.rank is None else self._levels[decision.rank],
            urgency_if_unmentioned_absent=None if closed.rank is None else self._levels[closed.rank],
            classifications=decision.winners,
            fired_rules=fired,
            emergency_signs=decision.emergency_signs,
            questions=self._questions(age_days, st, decision) if with_questions else [],
            conflicts=conflicts,
            general_danger_sign=decision.gds,
            statuses=st,
            sources=sources,
            age_days=age_days,
            ontology_version=onto.version,
            ontology_fingerprint=onto.fingerprint(),
        )

    def assess_text(self, text: str, age_days: Optional[int] = None, *, matcher: Optional[Matcher] = None) -> Assessment:
        """Match `text`, then assess. The age comes from the text unless `age_days` is given."""
        result = (matcher or Matcher.default()).match(text)
        age = age_days if age_days is not None else result.age_days
        if age is None:
            raise ValueError("no age in the message: pass age_days")
        return self.assess(age, result.statuses(), result.measurements)


def most_urgent(onto: Ontology, *levels: Optional[str]) -> Optional[str]:
    """The more urgent of several urgency values; this is how agents combine their answers with the rules.

    An agent may raise the urgency the rules gave and may never lower it (the only-escalate invariant).
    """
    rank = {u.value: u.rank for u in onto.by_type("UrgencyLevel")}
    known = [lv for lv in levels if lv is not None]
    return min(known, key=lambda lv: rank[lv]) if known else None
