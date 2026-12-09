"""
Locale: everything that varies by language.

Design: one small immutable object is created per request and passed down the
pipeline, instead of sprinkling `if lang == "vi"` checks across the code base.
Adding a third language = one entry here + one rule pack + one message catalog.
"""

from dataclasses import dataclass
from typing import Optional

from localization.catalog import get_message, get_list

SUPPORTED_LANGS: tuple[str, ...] = ("en", "vi")
DEFAULT_LANG = "en"

# Emergency numbers shown in safety messages.
# Product decision (2026-12-09): English shows 911, Vietnamese shows 115.
EMERGENCY_NUMBERS: dict[str, str] = {
    "en": "911",
    "vi": "115",
}


def normalize_lang_code(value: Optional[str]) -> Optional[str]:
    """
    Turn a user/browser language value into a supported code, or None.

    "vi", "vi-VN", "VI_vn" -> "vi";  "en-US" -> "en";  "auto", "", None, "fr" -> None
    """
    if not value:
        return None
    code = value.strip().lower().replace("_", "-").split("-")[0]
    return code if code in SUPPORTED_LANGS else None


@dataclass(frozen=True)
class Locale:
    lang: str
    emergency_number: str

    def t(self, key: str, **fmt: object) -> str:
        """Look up a message in this locale's catalog (falls back to English)."""
        fmt.setdefault("emergency_number", self.emergency_number)
        return get_message(self.lang, key, **fmt)

    def tl(self, key: str) -> list[str]:
        """Look up a list-valued message (for example quick-tap chip options)."""
        return get_list(self.lang, key)


def get_locale(lang: Optional[str]) -> Locale:
    """Build a Locale for a language code; unsupported values fall back to English."""
    code = normalize_lang_code(lang) or DEFAULT_LANG
    return Locale(lang=code, emergency_number=EMERGENCY_NUMBERS[code])
