"""
Age utility functions for Pedix.

Used by Stage 0 (safety screen) and Stage 1 (query analysis).
Centralising here ensures age parsing logic is identical across all call sites.

Design goals:
- Pure functions, no LLM dependency, runs in <1ms
- Handle English and Vietnamese age expressions
- Conservative estimates when exact age is ambiguous ("newborn" → 14 days)
- Priority: Child Profile DOB > regex parse from free text > None
"""

import re
from datetime import date
from enum import Enum
from typing import Optional

from common.text_normalize import fold


# ── Age group enum ─────────────────────────────────────────────────────────────

class AgeGroup(str, Enum):
    NEWBORN = "newborn"            # 0–28 days
    YOUNG_INFANT = "young_infant"  # 29–90 days
    INFANT = "infant"              # 91–365 days
    TODDLER = "toddler"            # 366–1095 days
    PRESCHOOL = "preschool"        # 1096–1825 days


# A number as parents write it: "2", "2.5" or "2,5" (Vietnamese decimal comma).
_NUM = r"(\d+(?:[.,]\d+)?)"


def _to_days(number: str, days_per_unit: int) -> int:
    return int(float(number.replace(",", ".")) * days_per_unit)


# ── Regex patterns for age extraction from free text ──────────────────────────
# Each entry: (regex_pattern, unit_name, multiplier_to_days)
# Evaluated top-to-bottom; first match wins.

_AGE_PATTERNS: list[tuple[str, str, Optional[int]]] = [
    # ── English ───────────────────────────────────────────────────────────────
    # "X day(s) old" / "X-day-old"
    (_NUM + r"\s*[-–]?\s*days?\s*[-–]?\s*old", "days", 1),
    # "X week(s) old" / "X-week-old"
    (_NUM + r"\s*[-–]?\s*weeks?\s*[-–]?\s*old", "weeks", 7),
    # "X month(s) old" / "X-month-old"
    (_NUM + r"\s*[-–]?\s*months?\s*[-–]?\s*old", "months", 30),
    # "2 and a half years old": the half counts, see below
    (r"(\d+)\s*(?:and\s+a\s+half|½)\s*[-–]?\s*years?\s*[-–]?\s*old", "years_and_half", 365),
    # "X year(s) old" / "X-year-old" / "2.5-year-old"
    (_NUM + r"\s*[-–]?\s*years?\s*[-–]?\s*old", "years", 365),
    # Shorthand: "3mo", "6mo", "2wk"
    (_NUM + r"\s*mo\b", "months", 30),
    (_NUM + r"\s*wk\b", "weeks", 7),
    # Keyword-only: "newborn" / "neonatal" / "neonate"
    # No digit group — handled separately with a fixed return value
    (r"\b(newborn|neonate|neonatal)\b", "keyword_newborn", None),
]

# Conservative estimate for "newborn" keyword with no numeric value.
# 14 days = middle of newborn window (0–28 days). Chosen conservatively so that
# a 1-day-old calling themselves "newborn" still triggers emergency screens.
_NEWBORN_KEYWORD_DAYS = 14

# ── Vietnamese age extraction ─────────────────────────────────────────────────
# Runs on accent-folded text ("tháng" -> "thang"), so it also works for parents
# who type without tone marks. Order matters: most specific first.
#
# Deliberately conservative to avoid reading a symptom DURATION as an age:
#   "bé 3 tháng tuổi"  -> age   (explicit "tuổi" = years old)
#   "con 3 tháng"      -> age   (subject word directly before the number)
#   "sốt 3 ngày"       -> NOT an age (it is how long the fever has lasted)
_VI_SUBJECT = r"(?:be|con|em|chau|tre|bao bao|nhoc)"
_VI_UNIT_DAYS = {"ngay": 1, "tuan": 7, "thang": 30}


def _extract_vi_age_days(text: str) -> Optional[int]:
    t = fold(text)

    # "2 tuổi 3 tháng"  (years + months)
    m = re.search(r"\b(\d+)\s*tuoi\s*(\d+)\s*thang\b", t)
    if m:
        return int(m.group(1)) * 365 + int(m.group(2)) * 30

    # "10 ngày tuổi" / "3 tuần tuổi" / "5 tháng tuổi"
    m = re.search(rf"\b{_NUM}\s*(ngay|tuan|thang)\s*tuoi\b", t)
    if m:
        return _to_days(m.group(1), _VI_UNIT_DAYS[m.group(2)])

    # "1 tuổi rưỡi" (one and a half) / "2 tuổi"
    m = re.search(r"\b(\d+)\s*tuoi\s*ruoi\b", t)
    if m:
        return int(m.group(1)) * 365 + 182
    m = re.search(rf"\b{_NUM}\s*tuoi\b", t)          # also "2,5 tuổi"
    if m:
        return _to_days(m.group(1), 365)

    # "bé 3 tháng", "con 2 tuần", "bé 10 ngày" (subject word directly before number)
    m = re.search(rf"\b{_VI_SUBJECT}\s+{_NUM}\s*(ngay|tuan|thang)\b", t)
    if m:
        return _to_days(m.group(1), _VI_UNIT_DAYS[m.group(2)])

    # "sơ sinh" / "mới sinh" (newborn) — same conservative default as English
    if re.search(r"\b(so sinh|moi sinh)\b", t):
        return _NEWBORN_KEYWORD_DAYS

    return None


def extract_age_days_from_text(text: str) -> Optional[int]:
    """
    Parse child age in days from a free-text message.

    Does NOT call any LLM. Uses regex only. Runs in <1ms.

    Handles:
      - Explicit ages: "6 months old", "2 weeks old", "3mo"
      - Range expressions: "3 - 12 months", "1-3 years" (midpoint used)
      - Under/Less than: "under 6 months" (midpoint used)
      - Short units: "6 months", "2 years"

    Args:
        text: Free-text input from a parent.

    Returns:
        Age in days as an integer, or None if no recognisable pattern found.
    """
    # 0. Vietnamese expressions ("3 tháng tuổi", "bé 2 tuần", "sơ sinh")
    vi_days = _extract_vi_age_days(text)
    if vi_days is not None:
        return vi_days

    text_lower = text.lower()

    # 1. Range patterns: "3 - 12 months", "6-12 months", "1-3 years"
    range_match = re.search(_NUM + r"\s*[-–—]\s*" + _NUM + r"\s*(days?|weeks?|months?|years?)", text_lower)
    if range_match and _looks_like_age(text_lower, range_match):
        avg = sum(float(range_match.group(i).replace(",", ".")) for i in (1, 2)) / 2.0
        return int(avg * _unit_days(range_match.group(3)))

    # 2. "Under / less than" patterns: "under 6 months", "less than 1 year"
    under_match = re.search(r"(?:under|less than|<)\s*" + _NUM + r"\s*(days?|weeks?|months?|years?)", text_lower)
    if under_match and _looks_like_age(text_lower, under_match):
        half_val = max(1, float(under_match.group(1).replace(",", ".")) / 2.0)
        return int(half_val * _unit_days(under_match.group(2)))

    # 3. Explicit patterns with 'old' / 'mo' / 'wk'
    for pattern, unit, multiplier in _AGE_PATTERNS:
        match = re.search(pattern, text_lower, re.IGNORECASE)
        if not match:
            continue

        if unit == "keyword_newborn":
            return _NEWBORN_KEYWORD_DAYS

        if unit == "years_and_half":
            return int(match.group(1)) * 365 + 182
        return _to_days(match.group(1), multiplier)  # type: ignore[arg-type]

    # 4. Fallback plain unit patterns: "6 months", "2 years" (without 'old').
    # Only accepted when it really reads as an AGE, not a symptom duration:
    # "fever for 3 days" must NOT become a 3-day-old newborn.
    plain_match = re.search(r"\b" + _NUM + r"\s*(days?|weeks?|months?|years?)\b", text_lower)
    if plain_match and _looks_like_age(text_lower, plain_match):
        return _to_days(plain_match.group(1), _unit_days(plain_match.group(2)))

    return None


# ── Age vs. duration disambiguation ───────────────────────────────────────────
# A number+unit without the word "old" is ambiguous:
#   "my baby 3 months"      -> age
#   "she's 6 weeks"         -> age
#   "6 months"              -> age (a short reply to "how old is your child?")
#   "fever for 3 days"      -> DURATION, not age
#   "fever 3 days"          -> DURATION, not age
_DURATION_PREFIX = re.compile(
    r"\b(?:for|since|last|past|within|after|during|over|in|next|another|through|until|by)\s*"
    r"(?:the\s+)?(?:last\s+|past\s+|next\s+)?$"
)
_AGE_SUBJECT_PREFIX = re.compile(
    r"\b(?:baby|child|son|daughter|infant|toddler|boy|girl|kid|he|she)(?:'s|\s+is|\s+was)?\s*$"
    r"|\b(?:aged?|turned|turns|just\s+turned)\s*$"
)
_ANSWER_FILLER = frozenset({
    "about", "around", "approximately", "almost", "nearly", "just", "over", "roughly",
    "like", "is", "it's", "he's", "she's", "they're", "my", "baby", "child", "son",
    "daughter", "he", "she", "they", "are", "i", "think", "age", "aged", "of", "the",
    "a", "an", "and", "old", "months", "days", "weeks", "years", "to", "or", "between",
    "under", "less", "than", "was", "turned", "turns",
})
_UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "year": 365}


def _unit_days(unit: str) -> int:
    return _UNIT_DAYS[unit.rstrip("s")]


def _looks_like_age(text_lower: str, match: "re.Match[str]") -> bool:
    """True if a matched number+unit reads as the child's age rather than a duration."""
    before = text_lower[: match.start()]
    if _DURATION_PREFIX.search(before[-30:]):
        return False
    if re.match(r"\s*[-–]?\s*old\b", text_lower[match.end():]):
        return True
    if _AGE_SUBJECT_PREFIX.search(before[-25:]):
        return True
    # Short answer consisting only of the age expression plus filler words.
    leftover = re.sub(r"[^a-z0-9' ]", " ", before + " " + text_lower[match.end():])
    return all(tok in _ANSWER_FILLER for tok in leftover.split())


def map_age_to_group(age_days: int) -> AgeGroup:
    """
    Map an age in days to a clinical age group.

    Clinical boundaries per WHO / NICE / AAP convention:
      Newborn:      0–28 days    — highest risk, distinct physiology
      Young infant: 29–90 days   — high-risk, immature immune response
      Infant:       91–365 days  — transitional thresholds
      Toddler:      366–1095 days — more robust
      Preschool:    1096–1825 days — closer to standard child thresholds

    Args:
        age_days: Age in days (must be >= 0).

    Returns:
        AgeGroup enum value.
    """
    if age_days <= 28:
        return AgeGroup.NEWBORN
    elif age_days <= 90:
        return AgeGroup.YOUNG_INFANT
    elif age_days <= 365:
        return AgeGroup.INFANT
    elif age_days <= 1095:
        return AgeGroup.TODDLER
    else:
        return AgeGroup.PRESCHOOL


def resolve_age_days(
    message: str,
    profile_dob: Optional[str] = None,
) -> Optional[int]:
    """
    Resolve the child's age in days using all available sources.

    Resolution priority (highest to lowest):
      1. Child Profile DOB (ISO string "YYYY-MM-DD") — exact, reliable
      2. Regex extraction from free-text message — approximate, safe
      3. None — not enough information

    Args:
        message: The parent's free-text message.
        profile_dob: Date of birth string in ISO format, or None if no profile.

    Returns:
        Age in days, or None if unresolvable.
    """
    if profile_dob:
        try:
            dob = date.fromisoformat(profile_dob)
            return (date.today() - dob).days
        except ValueError:
            pass  # Malformed DOB — fall through to regex

    return extract_age_days_from_text(message)


def age_days_to_display(age_days: int) -> str:
    """
    Convert age in days to a human-readable string.

    Used in UI displays and agent prompts.

    Examples:
        7  → "7 days old"
        60 → "2 months old"
        400 → "1 year 1 month old"
    """
    if age_days < 28:
        return f"{age_days} day{'s' if age_days != 1 else ''} old"
    elif age_days < 365:
        months = age_days // 30
        return f"{months} month{'s' if months != 1 else ''} old"
    else:
        years = age_days // 365
        remaining_months = (age_days % 365) // 30
        if remaining_months > 0:
            return f"{years} year{'s' if years != 1 else ''} {remaining_months} month{'s' if remaining_months != 1 else ''} old"
        return f"{years} year{'s' if years != 1 else ''} old"
