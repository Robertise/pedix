"""
Static check: every catalog key the orchestrator asks for exists in BOTH languages.

Catches typos like locale.t("greting") without needing to import the orchestrator
(which pulls in Bedrock, Qdrant and DynamoDB clients).
"""
import re
from pathlib import Path

from localization.catalog import _load

ORCHESTRATOR = Path(__file__).resolve().parents[1] / "agent" / "orchestrator.py"
_CALL = re.compile(r"""locale\.(?:t|tl)\(\s*["']([a-z_]+)["']""")


def test_orchestrator_uses_only_existing_keys():
    keys = set(_CALL.findall(ORCHESTRATOR.read_text(encoding="utf-8")))
    assert keys, "expected the orchestrator to use localized messages"
    for lang in ("en", "vi"):
        missing = keys - set(_load(lang))
        assert not missing, f"{lang} catalog is missing {sorted(missing)}"


def test_confirmation_topic_patterns_match_catalog_prompts():
    from localization.locale import get_locale
    text_src = ORCHESTRATOR.read_text(encoding="utf-8")
    ns: dict = {}
    block = re.search(r"_CONFIRMATION_TOPIC_PATTERNS = \((.*?)\n\)", text_src, re.S).group(1)
    patterns = eval("(" + block + "\n)", ns)  # tuple of raw-string regexes
    for lang in ("en", "vi"):
        prompt = get_locale(lang).t("confirmation_prompt", topic="RSV")
        found = [m.group(1) for p in patterns if (m := re.search(p, prompt, re.I))]
        assert found == ["RSV"], (lang, found)
