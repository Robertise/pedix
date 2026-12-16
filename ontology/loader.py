"""
Load and validate PedOnto from YAML.

    from ontology import load_ontology
    onto = load_ontology()                  # ontology/src/*.yaml
    onto.get("PO:fever"), onto.by_type("TriageRule")

Validation happens in two layers:
  1. schema.py (pydantic): each record is well-formed.
  2. here: the records fit together (every reference points at an existing record
     of the right kind, no subClassOf cycles, the core vocabulary is complete).

All problems are collected and raised together as one OntologyError, so a
contributor sees every mistake at once instead of fixing them one by one.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Optional

import yaml
from pydantic import TypeAdapter, ValidationError

from .schema import (SCHEMA_VERSION, URGENCY_VALUES, AgeGroup, AssessmentGroup, Classification,
                     ColorMapping, Finding, Medication, Record, Threshold, TriageRule, UrgencyLevel)

DEFAULT_SRC_DIR = Path(__file__).resolve().parent / "src"
META_FILE = "meta.yaml"
_RECORD_ADAPTER = TypeAdapter(Record)

FINDING_TYPES = ("Finding", "DangerSign")


class OntologyError(Exception):
    """Raised with every problem found, one per line in str()."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("\n".join(problems))


class Ontology:
    def __init__(self, records: dict[str, Any], meta: dict[str, Any]) -> None:
        self.records = records
        self.meta = meta

    # --- basic access -------------------------------------------------------
    @property
    def version(self) -> str:
        return str(self.meta.get("version", "0.0.0"))

    def __len__(self) -> int:
        return len(self.records)

    def __contains__(self, id_: str) -> bool:
        return id_ in self.records

    def get(self, id_: str):
        return self.records[id_]

    def by_type(self, *types: str) -> list:
        return [r for r in self.records.values() if r.type in types]

    def label(self, id_: str, lang: str = "en") -> str:
        return getattr(self.records[id_].label, lang)

    # --- helpers used by later components (rule engine, tagger) ---------------
    def age_groups_for(self, age_days: int, scheme: Optional[str] = None) -> list[AgeGroup]:
        """All AgeGroup concepts whose window contains `age_days` (optionally one scheme)."""
        return [a for a in self.by_type("AgeGroup")
                if a.contains(age_days) and (scheme is None or a.scheme == scheme)]

    def ancestors(self, id_: str) -> set[str]:
        """All Findings reachable through subClassOf (excluding the start)."""
        seen: set[str] = set()
        stack = list(getattr(self.records[id_], "subClassOf", []))
        while stack:
            cur = stack.pop()
            if cur not in seen:
                seen.add(cur)
                stack.extend(getattr(self.records[cur], "subClassOf", []))
        return seen

    def threshold_for(self, finding_id: str, age_days: int) -> Optional[Threshold]:
        """The Threshold of a measurement Finding that applies at `age_days`, or None.

        The loader guarantees at most one window of a Finding contains any given age.
        """
        for t in self.records[finding_id].thresholds:
            if not t.appliesToAge or any(self.records[a].contains(age_days) for a in t.appliesToAge):
                return t
        return None

    def medication_cautions(self, med_id: str, age_days: int, present: Iterable[str] = ()) -> list[str]:
        """Why `med_id` should not be given at home to this child; empty list = no recorded caution.

        `present` holds Finding ids known to be present. A finding counts when it or any of
        its subclasses is present (black stool is a kind of bleeding). Returns readable
        reasons such as "age: under 720 days" or "avoid with: PO:fd_suspected_dengue".
        """
        med = self.records[med_id]
        reasons: list[str] = []
        for a in med.contraindicatedFor:
            if self.records[a].contains(age_days):
                reasons.append(f"age group: {a}")
        if med.minAgeDays is not None and age_days < med.minAgeDays:
            reasons.append(f"age: under {med.minAgeDays} days")
        expanded = {p for f in present for p in ({f} | self.ancestors(f))}
        for f in med.avoidWith:
            if f in expanded:
                reasons.append(f"avoid with: {f}")
        return reasons

    def urgency_of(self, classification_id: str, general_danger_sign: bool = False) -> UrgencyLevel:
        """Urgency of a Classification: its explicit `hasUrgency`, else the colour mapping."""
        cls = self.records[classification_id]
        if cls.hasUrgency:
            return self.records[cls.hasUrgency]
        return self.urgency_for(cls.color, general_danger_sign)

    def urgency_for(self, color: str, general_danger_sign: bool = False) -> UrgencyLevel:
        """The Pedix urgency for an IMCI colour (the reviewed mapping table in core.yaml)."""
        for m in self.by_type("ColorMapping"):
            if m.color != color:
                continue
            if m.requiresGeneralDangerSign is None or m.requiresGeneralDangerSign == general_danger_sign:
                return self.records[m.urgency]
        raise KeyError(f"no ColorMapping for {color!r} (gds={general_danger_sign})")

    def fingerprint(self) -> str:
        """Short hash of the whole content; recorded with each answer next to `version`."""
        payload = json.dumps({k: v.model_dump(mode="json") for k, v in sorted(self.records.items())},
                             sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:10]

    def stats(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for r in self.records.values():
            counts[r.type] += 1
        return dict(sorted(counts.items()))


# ----------------------------------------------------------------------------- loading

def _read_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_ontology(src_dir: Optional[Path | str] = None, *, check_core: bool = True) -> Ontology:
    """Read every *.yaml in `src_dir` (default ontology/src), validate, return an Ontology."""
    src = Path(src_dir) if src_dir else DEFAULT_SRC_DIR
    problems: list[str] = []
    files = sorted(p for p in src.glob("*.yaml"))
    if not files:
        raise OntologyError([f"{src}: no .yaml files found"])

    meta: dict[str, Any] = {}
    records: dict[str, Any] = {}
    origin: dict[str, str] = {}

    for path in files:
        try:
            data = _read_yaml(path)
        except yaml.YAMLError as exc:
            problems.append(f"{path.name}: invalid YAML: {exc}")
            continue
        if path.name == META_FILE:
            meta = data or {}
            continue
        if isinstance(data, dict):
            data = data.get("records", [])
        if not isinstance(data, list):
            problems.append(f"{path.name}: expected a list of records")
            continue
        for i, raw in enumerate(data):
            where = f"{path.name}[{i}]" + (f" ({raw.get('id')})" if isinstance(raw, dict) and raw.get("id") else "")
            try:
                rec = _RECORD_ADAPTER.validate_python(raw)
            except ValidationError as exc:
                for err in exc.errors():
                    loc = ".".join(str(x) for x in err["loc"][1:]) or "record"
                    problems.append(f"{where}: {loc}: {err['msg']}")
                continue
            if rec.id in records:
                problems.append(f"{where}: duplicate id {rec.id} (first seen in {origin[rec.id]})")
                continue
            records[rec.id] = rec
            origin[rec.id] = path.name

    if meta.get("schema_version") not in (None, SCHEMA_VERSION):
        problems.append(f"{META_FILE}: schema_version {meta['schema_version']!r} != {SCHEMA_VERSION!r}")

    onto = Ontology(records, meta)
    problems += _check_references(onto, origin)
    problems += _check_cycles(onto)
    if check_core:
        problems += _check_core(onto)
    if problems:
        raise OntologyError(problems)
    return onto


# ----------------------------------------------------------------------------- cross-record checks

def _check_references(onto: Ontology, origin: dict[str, str]) -> list[str]:
    problems: list[str] = []

    def ref(owner, field: str, target: str, allowed: Iterable[str]) -> None:
        allowed = tuple(allowed)
        where = f"{origin[owner.id]}: {owner.id}.{field}"
        t = onto.records.get(target)
        if t is None:
            problems.append(f"{where}: unknown reference {target}")
        elif t.type not in allowed:
            problems.append(f"{where}: {target} is a {t.type}, expected {'/'.join(allowed)}")

    for r in onto.records.values():
        if isinstance(r, Finding):                       # also DangerSign
            for t in r.subClassOf:
                ref(r, "subClassOf", t, FINDING_TYPES)
            for c in r.supportedBy:
                ref(r, "supportedBy.source", c.source, ("EvidenceSource",))
            problems += _check_thresholds(onto, r, origin)
            for t in getattr(r, "emergencyFor", []):
                ref(r, "emergencyFor", t, ("AgeGroup",))
                band = onto.records.get(t)
                if band is not None and getattr(band, "scheme", None) == "pedix":
                    problems.append(f"{origin[r.id]}: {r.id}.emergencyFor: {t} is a Pedix group; use an IMCI band")
        elif isinstance(r, AssessmentGroup):
            for t in r.appliesToAge:
                ref(r, "appliesToAge", t, ("AgeGroup",))
            for t in r.entryAny:
                ref(r, "entryAny", t, FINDING_TYPES)
        elif isinstance(r, Classification):
            for t in r.appliesToAge:
                ref(r, "appliesToAge", t, ("AgeGroup",))
            if r.group:
                ref(r, "group", r.group, ("AssessmentGroup",))
            if r.hasUrgency:
                ref(r, "hasUrgency", r.hasUrgency, ("UrgencyLevel",))
            for t in r.recommends:
                ref(r, "recommends", t, ("Action", "CareSetting"))
            for c in r.supportedBy:
                ref(r, "supportedBy.source", c.source, ("EvidenceSource",))
        elif isinstance(r, Medication):
            for t in r.contraindicatedFor:
                ref(r, "contraindicatedFor", t, ("AgeGroup",))
            for t in r.avoidWith:
                ref(r, "avoidWith", t, FINDING_TYPES)
            if not r.supportedBy:
                problems.append(f"{origin[r.id]}: {r.id}: a Medication needs a source (supportedBy)")
            for c in r.supportedBy:
                ref(r, "supportedBy.source", c.source, ("EvidenceSource",))
        elif isinstance(r, ColorMapping):
            ref(r, "urgency", r.urgency, ("UrgencyLevel",))
        elif isinstance(r, TriageRule):
            for t in r.appliesToAge:
                ref(r, "appliesToAge", t, ("AgeGroup",))
            for fld in ("requiresAll", "requiresAny", "excludes"):
                for t in getattr(r, fld):
                    ref(r, fld, t, FINDING_TYPES)
            if r.requiresAtLeast:
                for t in r.requiresAtLeast.of:
                    ref(r, "requiresAtLeast.of", t, FINDING_TYPES)
            ref(r, "concludes", r.concludes, ("Classification",))
            for c in r.supportedBy:
                ref(r, "supportedBy.source", c.source, ("EvidenceSource",))
            both = set(r.requiresAll + r.requiresAny + (r.requiresAtLeast.of if r.requiresAtLeast else [])) & set(r.excludes)
            if both:
                problems.append(f"{origin[r.id]}: {r.id}: {sorted(both)} are both required and excluded")
    problems += _check_classifications(onto, origin)
    return problems


def _check_classifications(onto: Ontology, origin: dict[str, str]) -> list[str]:
    """Structure of the rule set: who concludes what, defaults, and explicit urgency under 2 months."""
    problems: list[str] = []
    concluded: dict[str, list[TriageRule]] = defaultdict(list)
    for r in onto.by_type("TriageRule"):
        concluded[r.concludes].append(r)
    defaults: dict[str, list[str]] = defaultdict(list)
    for c in onto.by_type("Classification"):
        where = f"{origin[c.id]}: {c.id}"
        if c.isDefault:
            defaults[c.group].append(c.id)
            if c.id in concluded:
                problems.append(f"{where}: a default classification must not be concluded by a rule")
        elif c.id not in concluded:
            problems.append(f"{where}: no rule concludes this classification")
        under_two_months = [a for a in c.appliesToAge
                            if a in onto.records and onto.records[a].type == "AgeGroup" and onto.records[a].max_days < 60]
        if under_two_months and not c.hasUrgency:
            problems.append(f"{where}: needs an explicit hasUrgency (the general-danger-sign colour "
                            f"mapping is not defined under 2 months)")
        if c.appliesToAge:                 # a rule must reach some age the classification is defined for
            for rule in concluded.get(c.id, []):
                if not _ages_overlap(onto, rule.appliesToAge, c.appliesToAge):
                    problems.append(f"{origin[rule.id]}: {rule.id}: ages {rule.appliesToAge} never meet "
                                    f"the ages of {c.id} {c.appliesToAge}")
    for group, ids in defaults.items():
        if len(ids) > 1:
            problems.append(f"group {group}: more than one default classification {sorted(ids)}")
    return problems


def _ages_overlap(onto: Ontology, first: list[str], second: list[str]) -> bool:
    spans = [(onto.records[a].min_days, onto.records[a].max_days) for a in first + second
             if a in onto.records and onto.records[a].type == "AgeGroup"]
    if len(spans) != len(first) + len(second):
        return True                       # unknown references are reported elsewhere
    k = len(first)
    return any(lo1 <= hi2 and lo2 <= hi1 for lo1, hi1 in spans[:k] for lo2, hi2 in spans[k:])


def _check_thresholds(onto: Ontology, r: Finding, origin: dict[str, str]) -> list[str]:
    """Age windows of one Finding's thresholds must be AgeGroups, share one measure and
    never overlap, so that exactly one cut-off applies to a child of a given age."""
    problems: list[str] = []
    where = f"{origin[r.id]}: {r.id}.thresholds"
    if len({t.measure for t in r.thresholds}) > 1:
        problems.append(f"{where}: mixes measures {sorted({t.measure for t in r.thresholds})}")
    windows: list[tuple[int, int, str]] = []
    for t in r.thresholds:
        if not t.appliesToAge:
            windows.append((0, 10 ** 6, "every age"))
        for a in t.appliesToAge:
            band = onto.records.get(a)
            if band is None:
                problems.append(f"{where}: unknown reference {a}")
            elif band.type != "AgeGroup":
                problems.append(f"{where}: {a} is a {band.type}, expected AgeGroup")
            else:
                windows.append((band.min_days, band.max_days, a))
    windows.sort()
    for (lo1, hi1, a1), (lo2, hi2, a2) in zip(windows, windows[1:]):
        if lo2 <= hi1:
            problems.append(f"{where}: age windows {a1} and {a2} overlap")
    return problems


def _check_cycles(onto: Ontology) -> list[str]:
    problems: list[str] = []
    state: dict[str, int] = {}   # 1 = visiting, 2 = done

    def visit(node: str, path: list[str]) -> None:
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            problems.append("subClassOf cycle: " + " -> ".join(path[path.index(node):] + [node]))
            return
        state[node] = 1
        for parent in getattr(onto.records[node], "subClassOf", []):
            if parent in onto.records:        # unknown refs are reported elsewhere
                visit(parent, path + [node])
        state[node] = 2

    for r in onto.records.values():
        if isinstance(r, Finding):
            visit(r.id, [])
    return problems


def _check_core(onto: Ontology) -> list[str]:
    """The vocabulary every other component relies on must be complete."""
    problems: list[str] = []
    values = sorted(u.value for u in onto.by_type("UrgencyLevel"))
    if values != sorted(URGENCY_VALUES):
        problems.append(f"core: UrgencyLevel values {values} != {sorted(URGENCY_VALUES)}")
    ranks = sorted(u.rank for u in onto.by_type("UrgencyLevel"))
    if ranks != list(range(len(ranks))):
        problems.append(f"core: UrgencyLevel ranks {ranks} must be 0..{len(ranks) - 1} without gaps")
    pedix = sorted(a.pedixGroup for a in onto.by_type("AgeGroup") if a.scheme == "pedix")
    if pedix != sorted(["newborn", "young_infant", "infant", "toddler", "preschool"]):
        problems.append(f"core: Pedix age groups {pedix} incomplete")
    bands = [a for a in onto.by_type("AgeGroup") if a.scheme == "imci"]
    for sub in (a for a in onto.by_type("AgeGroup") if a.scheme == "imci_sub"):
        if not any(b.min_days <= sub.min_days and sub.max_days <= b.max_days for b in bands):
            problems.append(f"core: {sub.id} ({sub.min_days}-{sub.max_days} days) is not inside one IMCI band")
    combos = {(m.color, m.requiresGeneralDangerSign) for m in onto.by_type("ColorMapping")}
    needed = {("pink", True), ("pink", False), ("yellow", None), ("green", None)}
    if not needed <= combos:
        problems.append(f"core: ColorMapping missing {sorted(map(str, needed - combos))}")
    return problems
