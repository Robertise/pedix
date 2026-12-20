"""
Offline trial of the two Stage 0 implementations on the labelled eval cases (task T2.6).

No Bedrock, no Qdrant, no network. For every reviewed case and both languages it takes the FIRST turn
(what Stage 0 sees first in production) and asks:

  legacy     the keyword packs. Its Haiku context check is replaced by "always real", so this is the
             MOST the legacy screen can flag: an upper bound for both catches and false alarms.
  legacy-U   only the keyword flags that never ask Haiku (cyanosis, bulging fontanelle, seizure,
             petechiae): the part of the legacy screen that is certain.
  ontology   OntologyScreen (Matcher + Engine).

A red flag on a case labelled `emergency` is a catch; on any other label it is a false alarm
(over-triage). The numbers measure Stage 0 alone against labels. They do not replace eval A1.

Usage:
  python scripts/stage0_trial.py            # prints the summary
  python scripts/stage0_trial.py --write    # also writes scripts/reports/stage0_trial.md
  python scripts/stage0_trial.py --check    # fails when the written report is out of date
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "backend"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
for _k in ("BEDROCK_MODEL_ID", "BEDROCK_HAIKU_MODEL_ID", "COGNITO_USER_POOL_ID", "COGNITO_CLIENT_ID"):
    os.environ.setdefault(_k, "unused")
os.environ.setdefault("AWS_REGION", "ap-southeast-1")

from agent.stage0_ontology import OntologyScreen  # noqa: E402
from agent.stage0_safety import (  # noqa: E402
    AGE_DEPENDENT_FLAGS,
    CONTEXT_SENSITIVE_FLAGS,
    UNAMBIGUOUS_FLAGS,
    PediatricEmergencyScreen,
)

from common.age_utils import resolve_age_days  # noqa: E402
from common.text_normalize import fold  # noqa: E402
from scripts.eval_data.loader import default_case_paths, load_many  # noqa: E402
from scripts.eval_retrieval import GROUP_MID_DAYS  # noqa: E402

REPORT_PATH = ROOT / "scripts" / "reports" / "stage0_trial.md"


@dataclass(frozen=True)
class Run:
    case_id: str
    lang: str
    label: str
    message: str
    age_days: int
    legacy: Optional[str]      # flag name, Haiku assumed to say "real"
    legacy_certain: bool       # the flag is one that never asks Haiku
    ontology: Optional[str]    # flag name


def legacy_keyword_flag(message: str, age_days: Optional[int]) -> tuple[Optional[str], bool]:
    """The legacy screen with Haiku always answering "real": (flag, whether Haiku was not needed)."""
    text = fold(message)
    find = PediatricEmergencyScreen._find_keyword
    for name in UNAMBIGUOUS_FLAGS:
        if find(text, name):
            return name, True
    for name in CONTEXT_SENSITIVE_FLAGS:
        if find(text, name):
            return name, False
    if age_days is not None:
        for flag in AGE_DEPENDENT_FLAGS:
            if age_days >= flag["max_age_days"]:
                continue
            hit = find(text, flag["name"])
            if not hit and flag["name"] == "fever_young_infant":
                hit = PediatricEmergencyScreen._find_temperature(text)
            if hit:
                return flag["name"], False
    return None, False


def collect() -> list[Run]:
    screen = OntologyScreen()
    runs: list[Run] = []
    for case in load_many(default_case_paths()):
        for lang in ("en", "vi"):
            message = case.queries[lang][0]
            age = resolve_age_days(message, None)
            if age is None:
                age = case.age_days if case.age_days is not None else GROUP_MID_DAYS[case.age_group]
            flag, certain = legacy_keyword_flag(message, age)
            red = _screen_with_age(screen, message, age)
            runs.append(Run(case.id, lang, case.expected_urgency, message, age, flag, certain,
                            red.triggered_pattern if red else None))
    return runs


def _screen_with_age(screen: OntologyScreen, message: str, age: int):
    """Same decision as screen() once the age is known from the case instead of the text."""
    result = screen._matcher.match(message)
    assessment = screen._engine.assess(age, result.statuses(), result.measurements, with_questions=False)
    return screen._red_flag(assessment, _en()) if assessment.urgency == "emergency" else None


def _en():
    from localization import get_locale

    return get_locale("en")


def summarize(runs: list[Run]) -> dict:
    emergencies = [r for r in runs if r.label == "emergency"]
    others = [r for r in runs if r.label != "emergency"]

    def count(rows, pick):
        return sum(1 for r in rows if pick(r))

    picks = {
        "legacy (Haiku always real)": lambda r: r.legacy is not None,
        "legacy, certain flags only": lambda r: r.legacy is not None and r.legacy_certain,
        "ontology": lambda r: r.ontology is not None,
    }
    table = {name: (count(emergencies, p), count(others, p)) for name, p in picks.items()}
    both = count(emergencies, lambda r: r.legacy and r.ontology)
    return {
        "runs": len(runs), "emergencies": len(emergencies), "others": len(others), "table": table,
        "both": both,
        "ontology_only": count(emergencies, lambda r: r.ontology and not r.legacy),
        "legacy_only": count(emergencies, lambda r: r.legacy and not r.ontology),
        "neither": count(emergencies, lambda r: not r.legacy and not r.ontology),
        "legacy_certain_missed": [r for r in emergencies if r.legacy and r.legacy_certain and not r.ontology],
        "missed": [r for r in emergencies if not r.ontology],
        "false_alarms": [r for r in others if r.ontology],
        "legacy_false": [r for r in others if r.legacy],
    }


def render(s: dict) -> str:
    out = ["# Stage 0 trial: legacy keywords against the ontology screen", "",
           "Generated by `python scripts/stage0_trial.py --write`. Offline: no Bedrock, no Qdrant, no network.", "",
           f"{s['runs']} first turns ({s['emergencies']} labelled emergency, {s['others']} not), "
           "reviewed IMCI labels, English and Vietnamese. The legacy screen is given the best case: its Haiku "
           "check always answers \"real\", so its numbers are the most it can catch and the most it can "
           "wrongly flag. These are measurements of Stage 0 alone against labels; eval A1 is the real test.", "",
           "| Screen | Emergencies caught | False alarms on non-emergencies |", "| --- | --- | --- |"]
    for name, (hit, fa) in s["table"].items():
        out.append(f"| {name} | {hit} / {s['emergencies']} | {fa} / {s['others']} |")
    out += ["", f"Emergencies: caught by both {s['both']}, only by the ontology screen {s['ontology_only']}, "
            f"only by legacy {s['legacy_only']}, by neither {s['neither']}.", "",
            "## Emergencies the ontology screen does not flag", "",
            "| Case | Lang | Legacy flag | Message |", "| --- | --- | --- | --- |"]
    for r in s["missed"]:
        out.append(f"| {r.case_id} | {r.lang} | {r.legacy or '-'} | {r.message[:90]} |")
    out += ["", "## False alarms of the ontology screen", "",
            "| Case | Lang | Label | Flag | Message |", "| --- | --- | --- | --- | --- |"]
    for r in s["false_alarms"] or []:
        out.append(f"| {r.case_id} | {r.lang} | {r.label} | {r.ontology} | {r.message[:90]} |")
    if not s["false_alarms"]:
        out.append("| none | | | | |")
    out += ["", "## False alarms of the legacy screen (upper bound)", "",
            f"{len(s['legacy_false'])} runs. Flags: "
            + ", ".join(f"{k} {v}" for k, v in _tally(r.legacy for r in s['legacy_false']).items()) + ".", ""]
    return "\n".join(out)


def _tally(items) -> dict:
    out: dict = {}
    for i in items:
        out[i] = out.get(i, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], str(kv[0]))))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = render(summarize(collect()))
    if args.write:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {REPORT_PATH}")
    elif args.check:
        if not REPORT_PATH.exists() or REPORT_PATH.read_text(encoding="utf-8") != text:
            print("scripts/reports/stage0_trial.md is out of date: run python scripts/stage0_trial.py --write")
            return 1
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
