"""
Safety / content-check keyword packs, one YAML file per language.

Every pack is loaded and ALL of them are applied to every message, regardless
of the detected or selected language. That makes Stage 0 robust to language
detection errors and code-mixing ("bé bị fever").

Adding a language = add `<lang>.yaml` with the same keys as en.yaml.
"""

from functools import lru_cache
from pathlib import Path
from typing import Iterable

import yaml

from common.text_normalize import fold

_DIR = Path(__file__).parent


@lru_cache(maxsize=1)
def load_packs() -> dict[str, dict]:
    """Load every <lang>.yaml in this folder, keyed by language code."""
    packs: dict[str, dict] = {}
    for path in sorted(_DIR.glob("*.yaml")):
        with path.open(encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        packs[data["language"]] = data
    return packs


def flag_keywords(flag_name: str) -> list[str]:
    """Folded keywords for a flag, merged across all languages (order: pack order)."""
    seen: list[str] = []
    for pack in load_packs().values():
        for kw in pack["flags"].get(flag_name, []):
            folded = fold(kw)
            if folded and folded not in seen:
                seen.append(folded)
    return seen


def content_terms(section: str) -> list[str]:
    """Folded content-check terms ('greetings', 'vague', 'passlist', 'stop_words') merged across languages."""
    seen: list[str] = []
    for pack in load_packs().values():
        for term in pack["content_check"].get(section, []):
            folded = fold(term)
            if folded and folded not in seen:
                seen.append(folded)
    return seen


def flag_names() -> Iterable[str]:
    names: list[str] = []
    for pack in load_packs().values():
        for name in pack["flags"]:
            if name not in names:
                names.append(name)
    return names
