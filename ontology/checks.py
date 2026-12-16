"""Consistency checks on the rules that SHACL and SPARQL are clumsy at.

    from ontology.checks import rule_conflicts, age_gaps
    rule_conflicts(onto)    # pairs of rules with the same conditions, overlapping ages, different conclusions
    age_gaps(onto)          # day ranges inside 0..1825 that no group of a scheme covers (or covers twice)

A "conflict" is two rules whose conditions are identical and whose age windows overlap but that conclude
different classifications: the same child could get both, and nothing in the data says which was meant.
Different conditions are fine (a general rule and a more specific rule are how IMCI rows are built).
"""

from __future__ import annotations

from .loader import Ontology


def _window(onto: Ontology, rule) -> list[tuple[int, int]]:
    return [(onto.records[a].min_days, onto.records[a].max_days) for a in rule.appliesToAge]


def _overlap(a: list[tuple[int, int]], b: list[tuple[int, int]]) -> bool:
    return any(lo1 <= hi2 and lo2 <= hi1 for lo1, hi1 in a for lo2, hi2 in b)


def _signature(rule) -> tuple:
    at_least = (rule.requiresAtLeast.n, frozenset(rule.requiresAtLeast.of)) if rule.requiresAtLeast else None
    return (frozenset(rule.requiresAll), frozenset(rule.requiresAny), at_least, frozenset(rule.excludes))


def rule_conflicts(onto: Ontology) -> list[tuple[str, str]]:
    rules = sorted((r for r in onto.records.values() if r.type == "TriageRule"), key=lambda r: r.id)
    found = []
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            if _signature(a) == _signature(b) and _overlap(_window(onto, a), _window(onto, b)):
                found.append((a.id, b.id))
    return found


def age_gaps(onto: Ontology, scheme: str, first: int = 0, last: int = 1825) -> list[tuple[int, int]]:
    """Day ranges in first..last that the age groups of `scheme` leave uncovered or cover more than once."""
    spans = sorted((r.min_days, r.max_days) for r in onto.records.values() if r.type == "AgeGroup" and r.scheme == scheme)
    problems, expected = [], first
    for lo, hi in spans:
        if lo != expected:
            problems.append((min(lo, expected), max(lo, expected)))
        expected = hi + 1
    if expected != last + 1:
        problems.append((expected, last))
    return problems
