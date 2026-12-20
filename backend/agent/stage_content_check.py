"""
Stage Content Check — Pure rule-based module to filter vague, short, or greeting messages.
Runs immediately after Stage 0 (Safety Screen) and before LLM calls.

Bilingual (EN + VN): terms come from the per-language YAML packs in
agent/safety_rules/ and ALL languages are checked on every message. Matching is
whole-word and accent-insensitive.

Order of checks (first message of a conversation only):
  1. Medical keyword present  -> pass   ("hi, my baby has a fever" is NOT a greeting)
  2. Greeting phrase present  -> greeting reply (short messages only)
  3. Vague phrase present     -> ask for more detail (short messages only)
  4. No content-bearing words -> insufficient content
"""

import re
from dataclasses import dataclass

from agent.safety_rules import content_terms
from common.text_normalize import contains_keyword, fold

_TOKEN = re.compile(r"[a-z0-9]+")

# A greeting or a vague plea is a SHORT message. Longer text that merely contains such a word ("his" matches
# "hi" because keywords allow s/es/ed/ing endings) is a description and goes on to the safety checks.
MAX_GREETING_TOKENS = 6


@dataclass
class ContentCheckResult:
    should_pass: bool
    reason: str


def _any_term(folded_text: str, section: str) -> bool:
    return any(contains_keyword(folded_text, term) for term in content_terms(section))


class ContentCheck:
    @staticmethod
    def check(message: str, history: list[dict]) -> ContentCheckResult:
        """
        Check if the first message has sufficient content to proceed.
        Bypassed if history is not empty (multi-turn conversation).
        """
        if len(history) > 0:
            return ContentCheckResult(should_pass=True, reason="multi_turn_bypass")

        text = fold(message)

        # Medical keywords bypass (checked BEFORE greetings and vague patterns).
        if _any_term(text, "passlist"):
            return ContentCheckResult(should_pass=True, reason="medical_keyword_detected")

        short = len(_TOKEN.findall(text)) <= MAX_GREETING_TOKENS

        if short and _any_term(text, "greetings"):
            return ContentCheckResult(should_pass=False, reason="greeting")

        if short and _any_term(text, "vague"):
            return ContentCheckResult(should_pass=False, reason="vague")

        # Word count after removing stop words.
        # Block only if there are zero content-bearing words after stop-word removal.
        # Threshold of < 1 avoids false positives on short-but-meaningful queries
        # like "my baby is sick" (2 words) or "what is AWS" (1 word "aws").
        # Out-of-scope filtering is handled downstream by Intent Detection + RAG grounding.
        stop_words = set(content_terms("stop_words"))
        content_words = [w for w in _TOKEN.findall(text) if w not in stop_words]
        if len(content_words) < 1:
            return ContentCheckResult(should_pass=False, reason="insufficient_content")

        return ContentCheckResult(should_pass=True, reason="sufficient_content")
