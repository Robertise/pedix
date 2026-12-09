"""
Language resolution.

Order of precedence:
  1. An explicit choice from the UI ("en" or "vi") always wins.
  2. Otherwise ("auto" / missing) detect from the message text.
  3. Unknown -> English.

IMPORTANT: detection is used ONLY for choosing the response language.
Safety screening (Stage 0) never depends on it: every language's rule pack
runs on every message, so a wrong guess can never skip a red flag.
"""

import re
from typing import Optional

from localization.locale import Locale, get_locale, normalize_lang_code
from common.text_normalize import fold, has_vietnamese_diacritics

# Folded (accent-free) Vietnamese words common in parents' messages.
# Deliberately excludes tokens that are also everyday English words
# ("be", "ho", "non", "an", "do", "la", "me", "can", "ban", "the", "so").
_VI_WORDS = frozenset({
    "toi", "con", "em", "chau", "bi", "khong", "cua", "nay", "nhieu",
    "nhung", "sot", "tuoi", "thang", "tuan", "ngay", "bao", "duoc",
    "voi", "nao", "khoc", "quay", "tieu", "chay", "hom", "qua", "roi", "xin",
    "chao", "giup", "bu", "ngu",
})
# Distinctive enough that at least one must be present for an accent-free match.
_VI_STRONG = frozenset({
    "toi", "khong", "sot", "tuoi", "thang", "tuan", "cua", "nhieu", "duoc",
    "nhung", "chau",
})

_TOKEN = re.compile(r"[a-z]+")


def detect_language(text: str) -> str:
    """
    Detect "vi", "en" or "unknown" from free text.

    - Any Vietnamese-specific character => "vi" (strong signal).
    - Else accent-free Vietnamese, needing at least one distinctive ("strong")
      word AND either 2+ distinct Vietnamese words making up >= 30% of the
      tokens, or Vietnamese words making up >= 50% (covers short replies
      such as "2 thang") => "vi".
    - Else if there are Latin tokens => "en"; no letters at all => "unknown".
    """
    if not text or not text.strip():
        return "unknown"
    if has_vietnamese_diacritics(text):
        return "vi"

    tokens = _TOKEN.findall(fold(text))
    if not tokens:
        return "unknown"

    hits = [t for t in tokens if t in _VI_WORDS]
    distinct = set(hits)
    ratio = len(hits) / len(tokens)
    strong = bool(distinct & _VI_STRONG)
    if strong and ((len(distinct) >= 2 and ratio >= 0.30) or ratio >= 0.50):
        return "vi"
    return "en"


def resolve_locale(requested_lang: Optional[str], message: str = "") -> Locale:
    """Pick the response Locale: explicit UI choice > detection > English."""
    explicit = normalize_lang_code(requested_lang)
    if explicit:
        return get_locale(explicit)
    detected = detect_language(message)
    return get_locale(detected if detected in ("en", "vi") else None)
