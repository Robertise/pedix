"""
Stage 0 keyword coverage report (task T1.4).

Question it answers: if PedOnto replaces the Stage 0 keyword packs
(backend/agent/safety_rules/<lang>.yaml), does every old keyword still have a home,
and where does the new behaviour differ from the old one?

For every keyword of every flag it finds the concept whose label or `alt` contains the
keyword (compared in folded form, the same way Stage 0 matches) and whose `legacyFlags`
names that flag. Exactly one concept must match. Then it compares behaviour:

  old  Stage 0: emergency on a match (some flags after an LLM context check, two only
       under an age limit)
  new  DangerSign.emergencyFor: emergency on its own in those IMCI bands;
       anything else is decided by the triage rules (T1.6, T1.7)

Usage:
    python -m ontology.coverage            # markdown report on stdout
    python -m ontology.coverage --write    # also write ontology/reports/stage0_coverage.md
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

CODE_DIR = Path(__file__).resolve().parent.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from common.text_normalize import fold  # noqa: E402
from ontology.loader import Ontology, load_ontology  # noqa: E402

PACK_DIR = CODE_DIR / "backend" / "agent" / "safety_rules"
REPORT_PATH = Path(__file__).resolve().parent / "reports" / "stage0_coverage.md"

# Mirrors backend/agent/stage0_safety.py (UNAMBIGUOUS_FLAGS, CONTEXT_SENSITIVE_FLAGS,
# AGE_DEPENDENT_FLAGS). Kept here so the report does not import the backend (boto3, ...).
LEGACY_BEHAVIOUR = {
    "cyanosis": "emergency",
    "bulging_fontanelle": "emergency",
    "febrile_seizure": "emergency",
    "petechiae_purpura": "emergency",
    "breathing_difficulty": "emergency after LLM check",
    "unresponsive": "emergency after LLM check",
    "severe_dehydration": "emergency after LLM check",
    "inconsolable_cry": "emergency after LLM check",
    "dengue": "emergency after LLM check",
    "fever_young_infant": "emergency under 90 days, after LLM check",
    "not_feeding_newborn": "emergency under 28 days, after LLM check",
}
BOTH_BANDS = {"PO:band_young_infant", "PO:band_child"}


@dataclass
class Row:
    lang: str
    flag: str
    keyword: str
    concepts: list[str] = field(default_factory=list)
    new_behaviour: str = ""
    change: str = ""          # "", "looser", "wider"

    @property
    def concept(self) -> Optional[str]:
        return self.concepts[0] if len(self.concepts) == 1 else None


def load_packs(pack_dir: Path = PACK_DIR) -> dict[str, dict[str, list[str]]]:
    """{lang: {flag: [keywords]}} from every safety pack."""
    packs: dict[str, dict[str, list[str]]] = {}
    for path in sorted(pack_dir.glob("*.yaml")):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        packs[data.get("language", path.stem)] = data.get("flags", {}) or {}
    return packs


def _terms(rec) -> set[str]:
    words = [rec.label.en, rec.label.vi, *rec.alt.en, *rec.alt.vi]
    return {fold(w) for w in words}


def describe(rec) -> str:
    bands = set(getattr(rec, "emergencyFor", []) or [])
    if bands >= BOTH_BANDS:
        return "emergency (any age)"
    if bands == {"PO:band_child"}:
        return "emergency from 2 months; rules under 2 months"
    if bands == {"PO:band_young_infant"}:
        return "emergency under 2 months; rules after"
    return "decided by triage rules"


def _change(flag: str, rec) -> str:
    old = LEGACY_BEHAVIOUR.get(flag, "")
    new = describe(rec)
    if new != "emergency (any age)":
        return "looser"            # an old emergency now depends on age or rules: review
    if "under" in old:
        return "wider"             # old flag was age-limited, the sign is now an emergency at any age
    return ""


def build_rows(onto: Ontology, packs: dict[str, dict[str, list[str]]]) -> list[Row]:
    findings = onto.by_type("Finding", "DangerSign")
    rows: list[Row] = []
    for lang, flags in packs.items():
        for flag, keywords in flags.items():
            for kw in keywords:
                key = fold(kw)
                hits = [r for r in findings if flag in r.legacyFlags and key in _terms(r)]
                row = Row(lang=lang, flag=flag, keyword=kw, concepts=[r.id for r in hits])
                if len(hits) == 1:
                    row.new_behaviour = describe(hits[0])
                    row.change = _change(flag, hits[0])
                rows.append(row)
    return rows


def problems(onto: Ontology, packs: dict[str, dict[str, list[str]]]) -> list[str]:
    """Empty list = every keyword has exactly one home and every legacyFlags entry is real."""
    out: list[str] = []
    for row in build_rows(onto, packs):
        if not row.concepts:
            out.append(f"{row.lang}/{row.flag}: keyword {row.keyword!r} has no concept")
        elif len(row.concepts) > 1:
            out.append(f"{row.lang}/{row.flag}: keyword {row.keyword!r} matches {row.concepts}")
    known = {flag for flags in packs.values() for flag in flags}
    for rec in onto.by_type("Finding", "DangerSign"):
        for flag in rec.legacyFlags:
            if flag not in known:
                out.append(f"{rec.id}: legacy flag {flag!r} is not in any safety pack")
    return out


def render(onto: Ontology, packs: dict[str, dict[str, list[str]]]) -> str:
    rows = build_rows(onto, packs)
    by_change = {c: sum(1 for r in rows if r.change == c) for c in ("", "looser", "wider")}
    lines = [
        "# Stage 0 keyword coverage by PedOnto",
        "",
        "Generated by `python -m ontology.coverage --write`. Do not edit by hand.",
        "",
        f"PedOnto {onto.version}, fingerprint `{onto.fingerprint()}`.",
        f"{len(rows)} keywords, {sum(1 for r in rows if r.concept)} with exactly one concept.",
        f"Same behaviour: {by_change['']}. Looser (needs review, decided by age or rules): {by_change['looser']}. "
        f"Wider (emergency at more ages than before): {by_change['wider']}.",
        "",
        "| Lang | Old flag | Keyword | Old behaviour | Concept | New behaviour | Change |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in sorted(rows, key=lambda r: (r.flag, r.lang, r.keyword)):
        concept = r.concept or ("MISSING" if not r.concepts else "AMBIGUOUS: " + ", ".join(r.concepts))
        lines.append(f"| {r.lang} | {r.flag} | {r.keyword} | {LEGACY_BEHAVIOUR.get(r.flag, '?')} | "
                     f"{concept} | {r.new_behaviour} | {r.change} |")
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write", action="store_true", help=f"write {REPORT_PATH.relative_to(CODE_DIR)}")
    args = ap.parse_args(argv)
    onto, packs = load_ontology(), load_packs()
    report = render(onto, packs)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    print(report)
    if args.write:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(report, encoding="utf-8", newline="\n")
        print(f"written: {REPORT_PATH}")
    issues = problems(onto, packs)
    for p in issues:
        print("PROBLEM:", p, file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
