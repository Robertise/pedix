"""
Backend message catalogs.

Messages live in JSON files (messages/<lang>.json) so that translators and
reviewers can edit text without touching Python. Keys are identical across
languages; a test enforces that (tests/test_localization_catalog.py).

Placeholders use str.format syntax, e.g. "call {emergency_number}".
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Union

_MESSAGES_DIR = Path(__file__).parent / "messages"
_FALLBACK_LANG = "en"

Message = Union[str, list[str]]


@lru_cache(maxsize=None)
def _load(lang: str) -> dict[str, Message]:
    path = _MESSAGES_DIR / f"{lang}.json"
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _lookup(lang: str, key: str) -> Message:
    try:
        catalog = _load(lang)
    except FileNotFoundError:
        catalog = {}
    if key in catalog:
        return catalog[key]
    # Missing key or language: fall back to English; English must be complete.
    return _load(_FALLBACK_LANG)[key]


def get_message(lang: str, key: str, **fmt: object) -> str:
    value = _lookup(lang, key)
    if not isinstance(value, str):
        raise TypeError(f"Catalog key {key!r} is a list; use get_list()")
    return value.format(**fmt) if fmt else value


def get_list(lang: str, key: str) -> list[str]:
    value = _lookup(lang, key)
    if not isinstance(value, list):
        raise TypeError(f"Catalog key {key!r} is a string; use get_message()")
    return list(value)


def available_languages() -> list[str]:
    return sorted(p.stem for p in _MESSAGES_DIR.glob("*.json"))
