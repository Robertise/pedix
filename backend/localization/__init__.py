"""
Pedix localization (EN + VN).

Named `localization` (not `locale` / `i18n`) on purpose: `locale` is a Python
standard-library module and `i18n` is a name used by a popular PyPI package.

Modules:
  locale     - Locale dataclass + per-language settings (emergency number)
  (text matching helpers live in common/text_normalize.py)
  language   - Language resolution (explicit choice first, detection second)
  catalog    - JSON message catalogs (messages/en.json, messages/vi.json)
"""

from localization.locale import Locale, SUPPORTED_LANGS, DEFAULT_LANG, get_locale
from localization.language import detect_language, resolve_locale

__all__ = [
    "Locale",
    "SUPPORTED_LANGS",
    "DEFAULT_LANG",
    "get_locale",
    "detect_language",
    "resolve_locale",
]
