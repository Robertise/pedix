"""Numbers in a parent's message: temperature, breathing rate, oxygen, how long, weight, feeds.

Returns values in the units of `ontology.schema.MEASURES` (Celsius, breaths per minute, days, kg), so
they can be compared with a finding's `thresholds` (`Ontology.threshold_for(...).met(value)`).

Only numbers with a clear context are taken: "38.5", "38,5 độ", "101F", "thở 62 lần/phút", "SpO2 91%".
A bare number never becomes a temperature, and "3 tháng tuổi" is an age, not a duration
(ages are read by `common.age_utils`).
"""

from __future__ import annotations

import re
from typing import Optional

from common.text_normalize import fold

_NUM = r"(\d{1,3}(?:[.,]\d{1,2})?)"
_FEVER_WORDS = r"(?:sot|fever|temp(?:erature)?|nhiet\s*do|nhiet|do\s*duoc|do\s*co|measured|reading|reads|ran|running|hit|reached|len)"
_UNIT_DAYS = {"ngay": 1.0, "day": 1.0, "days": 1.0, "tuan": 7.0, "week": 7.0, "weeks": 7.0, "wk": 7.0,
              "thang": 30.0, "month": 30.0, "months": 30.0, "gio": 1 / 24, "tieng": 1 / 24, "hour": 1 / 24,
              "hours": 1 / 24, "hr": 1 / 24, "hrs": 1 / 24, "h": 1 / 24}


def _f(text: str) -> float:
    return float(text.replace(",", "."))


def temperature_c(text: str) -> Optional[float]:
    """Highest plausible body temperature in the text, in Celsius (Fahrenheit is converted)."""
    t = fold(text)
    found: list[float] = []
    # 38.5 C / 38,5 độ C / 38.5° / 38 do / 38 degrees
    for m in re.finditer(rf"(?<![\d.,]){_NUM}\s*(?:°|o)?\s*(c\b|celsius|degrees?\b|deg\b|do\b|do c\b|f\b|fahrenheit)", t):
        v, unit = _f(m.group(1)), m.group(2)
        if unit.startswith(("f",)):
            v = (v - 32) * 5 / 9
        if 33.0 <= v <= 43.5:
            found.append(round(v, 1))
    # a bare number right after a fever word: "sốt 39", "fever of 101", "temp 38.2"
    for m in re.finditer(rf"{_FEVER_WORDS}\s*(?:la|of|is|was|at|to|about|around|khoang|tam|hon|over|than|:|=)?\s*(?:khoang\s*)?{_NUM}(?!\s*(?:ngay|tuan|thang|gio|tieng|day|week|month|hour|h\b|lan|nhip|%|kg|ki|phut|min))", t):
        v = _f(m.group(1))
        if 94.0 <= v <= 109.0:
            v = (v - 32) * 5 / 9
        if 33.0 <= v <= 43.5:
            found.append(round(v, 1))
    return max(found) if found else None


def respiratory_rate(text: str) -> Optional[float]:
    """Breaths per minute when the parent counted them: "62 lần/phút", "breathing 55 times a minute"."""
    t = fold(text)
    patterns = [
        rf"{_NUM}\s*(?:lan|nhip)\s*(?:/|tren|mot|1|moi|trong)?\s*(?:1\s*)?(?:phut|ph\b|p\b)",
        rf"{_NUM}\s*(?:breaths?|times|resp(?:irations)?)\s*(?:per|a|/|each)?\s*(?:min(?:ute)?s?\b)",
        rf"{_NUM}\s*(?:/|per)\s*min\b",
        rf"(?:nhip\s*tho|respiratory\s*rate|breathing\s*rate|tho)\s*(?:la|of|is|:)?\s*{_NUM}\s*(?:lan|nhip|/)",
    ]
    for pat in patterns:
        for m in re.finditer(pat, t):
            v = _f(m.group(1))
            if 8 <= v <= 120:
                return v
    return None


def oxygen_saturation(text: str) -> Optional[float]:
    t = fold(text)
    for pat in (rf"(?:spo2|sp02|o2|oxy(?:gen)?|saturation|sat)\s*(?:la|of|is|:|=|at)?\s*{_NUM}\s*%?",
                rf"{_NUM}\s*%\s*(?:spo2|oxy|oxygen|saturation)"):
        for m in re.finditer(pat, t):
            v = _f(m.group(1))
            if 50 <= v <= 100:
                return v
    return None


# trigger words (folded) per duration measure
_DURATION_TRIGGERS = {
    "fever_duration": ("sot", "fever", "temperature", "nhiet do"),
    "cough_duration": ("ho", "cough", "coughing"),
    "diarrhoea_duration": ("tieu chay", "di ngoai", "diarrhea", "diarrhoea", "loose stool", "loose stools", "watery stool", "phan long"),
    "ear_discharge_duration": ("chay mu tai", "chay dich tai", "ear discharge", "discharge from the ear", "mu tai"),
    "jaundice_duration": ("vang da", "jaundice", "yellow skin", "yellowing"),
}
_DUR = r"(?:(?P<n>\d{1,3}(?:[.,]\d)?)|(?P<word>a|an|one|two|three|four|five|six|seven|mot|hai|ba|bon|nam|sau|bay))\s*(?:-\s*)?(?P<unit>ngay|tuan|thang|gio|tieng|days?|weeks?|months?|hours?|hrs?)\b"
_WORD_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
             "mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7}


def durations(text: str) -> dict[str, float]:
    """Days a symptom has lasted, for the trigger words found in the same clause as "N days".

    The caller decides whether the symptom itself is present; this only reads the numbers.
    "sốt 3 ngày", "fever for 3 days", "3 ngày nay bé sốt", "ho kéo dài 2 tuần", "cough since yesterday".
    """
    t = fold(text)
    out: dict[str, float] = {}
    for clause in re.split(r"[,;.!?\n]+(?!\d)|\s-\s", t):
        if not clause.strip():
            continue
        for measure, triggers in _DURATION_TRIGGERS.items():
            trig = None
            for w in triggers:
                m = re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", clause)
                if m:
                    trig = m
                    break
            if trig is None:
                continue
            best: Optional[float] = None
            for dm in re.finditer(_DUR, clause):
                n = dm.group("n")
                value = _f(n) if n else float(_WORD_NUM[dm.group("word")])
                # an age ("3 tháng tuổi", "2 months old") is not a duration
                tail = clause[dm.end():dm.end() + 8]
                if re.match(r"[\s-]*(tuoi|old)\b", tail):
                    continue
                # "bé 8 tháng sốt", "con 3 tháng bị sốt": a subject word right before the number makes it
                # the child's age (as in common/age_utils.py), unless "nay/rồi/qua" says how long
                if re.search(r"(?<![a-z])(?:be|con|em|chau|tre|bao bao|nhoc)\s*$", clause[:dm.start()]) \
                        and not re.match(r"\s*(nay|roi|qua)\b", tail):
                    continue
                gap = clause[trig.end():dm.start()] if dm.start() >= trig.end() else clause[dm.end():trig.start()]
                if len(gap.split()) > 5:
                    continue
                days = value * _UNIT_DAYS[dm.group("unit")]
                best = days if best is None else max(best, days)
            if re.search(r"(?<![a-z])(since yesterday|tu hom qua|hom qua|yesterday)(?![a-z])", clause) and best is None:
                best = 1.0
            if best is not None:
                out[measure] = max(out.get(measure, 0.0), round(best, 2))
    return out


def weight_kg(text: str) -> Optional[float]:
    t = fold(text)
    m = re.search(r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,3})?)\s*(?:kg|ki lo|kilo|kilos|kilogram|ki|kí)\b", t)
    if not m:
        return None
    v = _f(m.group(1))
    return v if 0.5 <= v <= 30 else None


def feeds_per_day(text: str) -> Optional[float]:
    t = fold(text)
    m = re.search(rf"(?:bu|an|feeds?|fed|nursed|nurses|breastfed|breastfeeds?)\s*(?:chi|only|duoc|about|khoang)?\s*{_NUM}\s*(?:lan|times|feeds?)\s*(?:/|trong|a|per|moi)?\s*(?:ngay|day|24\s*(?:h|hours?|gio|tieng))", t)
    if m:
        return _f(m.group(1))
    m = re.search(rf"{_NUM}\s*(?:lan|times|feeds?)\s*(?:/|trong|a|per|moi)\s*(?:ngay|day)\b", t)
    if m and re.search(r"\b(bu|feed|nurs|breast|sua)", t):
        return _f(m.group(1))
    return None


def extract(text: str) -> dict[str, float]:
    """All measurements found, keyed by the names in `ontology.schema.MEASURES`."""
    out: dict[str, float] = {}
    for key, value in (("temperature", temperature_c(text)), ("respiratory_rate", respiratory_rate(text)),
                       ("oxygen_saturation", oxygen_saturation(text)), ("weight", weight_kg(text)),
                       ("feeds_per_day", feeds_per_day(text))):
        if value is not None:
            out[key] = value
    out.update(durations(text))
    return out
