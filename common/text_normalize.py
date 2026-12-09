"""
Text normalization for safety matching.

Why this exists
---------------
Vietnamese uses tone marks (diacritics): "co giật" (seizure). Many parents type
without them on phones: "co giat". Matching must treat both the same, so we
compare a *folded* form: Unicode NFD, combining marks removed, "đ" -> "d".

Trade-off (accepted): folding can create look-alikes ("ngất" = fainted vs
"ngạt" = stuffy). Safety rules only ever err toward a false alarm, and the
context-sensitive rules are then filtered by an LLM check, so this is the safe
direction. Unambiguous rules use keywords that do not collide.

Matching is whole-word (so "fitting" no longer matches inside "benefitting")
but allows simple English inflections (seizure -> seizures, convulse -> ...).
"""

import re
import unicodedata
from functools import lru_cache

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'"})
_WS = re.compile(r"\s+")


def nfc_lower(text: str) -> str:
    """NFC-normalize and lowercase (keeps diacritics)."""
    return unicodedata.normalize("NFC", text).translate(_APOSTROPHES).lower()


def fold(text: str) -> str:
    """
    Diacritic-insensitive form: lowercase, no tone marks, "đ" -> "d",
    typographic apostrophes straightened, whitespace collapsed.
    """
    decomposed = unicodedata.normalize("NFD", nfc_lower(text))
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    stripped = stripped.replace("đ", "d")  # đ is not decomposable
    return _WS.sub(" ", stripped).strip()


@lru_cache(maxsize=4096)
def keyword_regex(keyword: str) -> re.Pattern:
    """
    Compile a whole-word pattern for a folded keyword.

    - leading/trailing boundary: not preceded/followed by a letter or digit
    - spaces inside the keyword match any run of whitespace
    - optional English inflection suffix (s, es, ed, ing) before the end boundary
    """
    folded = fold(keyword)
    body = r"\s+".join(re.escape(part) for part in folded.split(" "))
    return re.compile(rf"(?<![a-z0-9]){body}(?:s|es|ed|ing)?(?![a-z0-9])")


def contains_keyword(folded_text: str, keyword: str) -> bool:
    """True if `keyword` occurs as a whole word/phrase in already-folded text."""
    return keyword_regex(keyword).search(folded_text) is not None


def has_vietnamese_diacritics(text: str) -> bool:
    """True if the text contains characters that exist in Vietnamese but not in plain English."""
    return any(ch in _VI_ONLY_CHARS for ch in nfc_lower(text))


# Characters specific to Vietnamese (horn/breve/circumflex vowels, đ, and
# vowels carrying hook-above / tilde / dot-below / grave combos). Characters
# such as é or à alone are shared with French/Spanish, so they are excluded.
_VI_ONLY_CHARS = set(
    "ăâđêôơư"
    "ảãạẳẵặằắẩẫậầấ"
    "ẻẽẹểễệềế"
    "ỉĩịỏõọổỗộồốởỡợờớ"
    "ủũụửữựừứỷỹỵỳ"
)
