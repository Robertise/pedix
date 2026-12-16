"""A plain, two-valued reference evaluator for PedOnto rules.

It exists so the rules can be tested before the real rule engine (task T2.2) is written, and
so T2.2 has something to be compared against: the engine adds three-valued logic (present /
absent / unknown), explanations and "what to ask next", but for fully known inputs it must
return the same urgency as `evaluate` here (a differential test is planned for T2.2).

Do not use this in the product. It never asks questions and treats every finding that is not
listed as absent.

    from ontology import load_ontology
    from ontology.reference import evaluate
    result = evaluate(onto, age_days=20, present=["PO:ds_lethargic"], measurements={"temperature": 38.5})
    result.urgency                 # "emergency"
    result.classifications         # the winning classification of each group, plus Pedix rules
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from .loader import Ontology

_COLOR_SEVERITY = {"pink": 0, "yellow": 1, "green": 2}


@dataclass
class Result:
    urgency: Optional[str]                       # None when no rule, default or danger sign applies
    classifications: list[str] = field(default_factory=list)   # ids of the winners
    fired_rules: list[str] = field(default_factory=list)
    emergency_signs: list[str] = field(default_factory=list)   # DangerSigns that alone mean emergency
    reasons: list[str] = field(default_factory=list)


def present_findings(onto: Ontology, age_days: int, present: Iterable[str] = (),
                     measurements: Optional[Mapping[str, float]] = None) -> set[str]:
    """Findings named by the caller, findings whose cut-off the measurements meet, and all parents."""
    found = set(present)
    for value_key, value in (measurements or {}).items():
        for f in onto.by_type("Finding", "DangerSign"):
            threshold = onto.threshold_for(f.id, age_days) if f.thresholds else None
            if threshold is not None and threshold.measure == value_key and threshold.met(value):
                found.add(f.id)
    expanded = set(found)
    for f in found:
        expanded |= onto.ancestors(f)
    return expanded


def _rule_fires(rule, present: set[str]) -> bool:
    if any(f not in present for f in rule.requiresAll):
        return False
    if rule.requiresAny and not any(f in present for f in rule.requiresAny):
        return False
    if rule.requiresAtLeast and sum(f in present for f in rule.requiresAtLeast.of) < rule.requiresAtLeast.n:
        return False
    return not any(f in present for f in rule.excludes)


def evaluate(onto: Ontology, age_days: int, present: Iterable[str] = (),
             measurements: Optional[Mapping[str, float]] = None) -> Result:
    found = present_findings(onto, age_days, present, measurements)
    in_age = lambda ages: any(onto.get(a).contains(age_days) for a in ages)    # noqa: E731
    gds = onto.get("PO:band_child").contains(age_days) and any(
        getattr(onto.get(f), "generalDangerSign", False) for f in found if f in onto)

    fired: dict[str, list[str]] = {}                           # classification id -> rule ids
    for rule in onto.by_type("TriageRule"):
        if in_age(rule.appliesToAge) and _rule_fires(rule, found):
            fired.setdefault(rule.concludes, []).append(rule.id)

    winners: list[str] = []
    by_group: dict[Optional[str], list[str]] = {}
    for cls_id in fired:
        by_group.setdefault(onto.get(cls_id).group, []).append(cls_id)
    for group_id, members in by_group.items():
        if group_id is None:
            winners += members                                  # Pedix rules do not compete
        else:
            winners.append(min(members, key=lambda c: (_COLOR_SEVERITY[onto.get(c).color],
                                                      onto.urgency_of(c, gds).rank)))
    for group in onto.by_type("AssessmentGroup"):
        assessed = in_age(group.appliesToAge) and (not group.entryAny or any(f in found for f in group.entryAny))
        if assessed and group.id not in by_group:
            default = [c for c in onto.by_type("Classification") if c.group == group.id and c.isDefault]
            winners += [c.id for c in default if not c.appliesToAge or in_age(c.appliesToAge)]

    emergency_signs = [f for f in sorted(found)
                       if f in onto and getattr(onto.get(f), "emergencyFor", None)
                       and in_age(onto.get(f).emergencyFor)]

    ranks = [onto.urgency_of(c, gds).rank for c in winners]
    if emergency_signs:
        ranks.append(onto.get("PO:urg_emergency").rank)
    urgency = None
    if ranks:
        urgency = next(u.value for u in onto.by_type("UrgencyLevel") if u.rank == min(ranks))
    reasons = [f"{c}: {onto.urgency_of(c, gds).value}" for c in winners] + [f"{f}: emergency sign" for f in emergency_signs]
    return Result(urgency, winners, [r for rules in fired.values() for r in rules], emergency_signs, reasons)
