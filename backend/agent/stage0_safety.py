"""
Stage 0 — Deterministic Safety Screen with Hybrid Context Check.

Runs fast keyword matching for unambiguous red flags (<10ms).
For ambiguous red flags (e.g. "difficulty breathing"), triggers a fast
LLM context check (Haiku) to eliminate false positives from negated symptoms.

Bilingual (EN + VN) by design:
  * Keywords live in per-language YAML packs (agent/safety_rules/<lang>.yaml).
  * ALL packs are applied to EVERY message, regardless of the selected or
    detected language, so a wrong language guess (or a mixed-language message)
    can never skip a red flag.
  * Matching is whole-word and accent-insensitive ("co giat" == "co giật").
  * The red-flag reason and action shown to the parent are localized with the
    response Locale (including the emergency number: 911 en / 115 vi).

Returns (Optional[RedFlag], Optional[int]) — the red flag (if any) and the
resolved age in days.
"""

import asyncio
import json
import logging
import re
from typing import Optional

# common/ is on sys.path (patched by main.py at startup)
from common.age_utils import resolve_age_days
from common.text_normalize import contains_keyword, fold
from config import settings
from agent.models import RedFlag
from agent.safety_rules import flag_keywords
from localization import Locale, get_locale

logger = logging.getLogger(__name__)

# ── Flag definitions ──────────────────────────────────────────────────────────
# Keywords come from the YAML packs; reason/action text comes from the message
# catalogs (keys flag_<name>_reason / flag_<name>_action) so it is localized.
#
#   kind "unambiguous": any keyword match => emergency, no LLM check.
#   kind "context":     keyword match => ask the LLM whether the symptom is really
#                       being reported (not negated / hypothetical).
#   kind "age":         only applies when the child is younger than max_age_days;
#                       then also passes the LLM context check.

UNAMBIGUOUS_FLAGS = ["cyanosis", "bulging_fontanelle", "febrile_seizure", "petechiae_purpura"]

CONTEXT_SENSITIVE_FLAGS = [
    "breathing_difficulty",
    "unresponsive",
    "severe_dehydration",
    "inconsolable_cry",
    "dengue",  # added for Vietnam (sốt xuất huyết); also matches "dengue" in English
]

AGE_DEPENDENT_FLAGS: list[dict] = [
    {"name": "fever_young_infant", "max_age_days": 90},      # fever in infant under 3 months
    {"name": "not_feeding_newborn", "max_age_days": 28},     # feeding refusal under 28 days
]

# ── Temperature patterns (language-neutral) ───────────────────────────────────
# Applied to folded text. Accept 38-42 °C and 100.4-109 °F with a unit, with
# either "." or "," as the decimal mark (Vietnamese writes "38,5"). Units:
# °, º, "degrees", "deg", "celsius", "c", "độ" (folded to "do"), "fahrenheit", "f".
_TEMP_C = (
    r"(?<![\d.,])(?:3[89]|4[0-2])(?:[.,]\d)?\s*"
    r"(?:°\s*c?|º\s*c?|degrees?(?:\s*c(?:elsius)?)?|deg\b|celsius|c\b|do\b)"
)
_TEMP_F = (
    r"(?<![\d.,])(?:100[.,][4-9]|10[1-9](?:[.,]\d)?)\s*"
    r"(?:°\s*f?|º\s*f?|degrees?(?:\s*f(?:ahrenheit)?)?|deg\b|fahrenheit|f\b)"
)
TEMPERATURE_PATTERNS = [re.compile(_TEMP_C), re.compile(_TEMP_F)]

HAIKU_TIMEOUT_S = 4.0   # per attempt
HAIKU_ATTEMPTS = 2      # first try + one retry

HAIKU_PROMPT = """You are a pediatric emergency screening assistant.
A keyword related to a possible emergency was detected in a parent's message.
The message may be in English or Vietnamese (or a mix of both).
Determine ONLY if the parent is REPORTING this symptom as currently present
(not denying it, not asking about it, not ruling it out).
Vietnamese negation example: "không khó thở" means "no difficulty breathing" (not present).

Respond ONLY with valid JSON: {"is_emergency_present": true, "reason": "..."} or {"is_emergency_present": false, "reason": "..."}

Be very conservative: if ambiguous, return true."""

class PediatricEmergencyScreen:
    """
    Layer 1 safety screen — Hybrid approach.
    
    1. Deterministic keyword matching (fast, no LLM).
    2. If an ambiguous keyword matches, calls Haiku (fast LLM) to check context
       and eliminate false positives (e.g. "no difficulty breathing").
    """

    def __init__(self, bedrock_client=None) -> None:
        self.llm = bedrock_client

    async def _haiku_context_check(self, keyword_or_pattern: str, message: str) -> bool:
        """
        Ask Haiku if the keyword actually implies an emergency in context.
        Returns True if emergency is confirmed, False if denied/benign.
        """
        if not self.llm:
            logger.warning("No bedrock_client provided to Stage 0. Defaulting to emergency.")
            return True

        if not settings.bedrock_haiku_model_id:
            logger.warning("bedrock_haiku_model_id not configured. Defaulting to emergency.")
            return True

        user_text = f"Keyword detected: '{keyword_or_pattern}'\nFull parent message: '{message}'"
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "system": HAIKU_PROMPT,
            "messages": [{"role": "user", "content": user_text}],
            "max_tokens": 150,
        }
        loop = asyncio.get_running_loop()

        def _call_haiku():
            response = self.llm._client.invoke_model(
                modelId=settings.bedrock_haiku_model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json",
            )
            return json.loads(response["body"].read())

        # One retry: a transient timeout/throttle must not turn a benign message
        # ("no fainting") into an emergency. After the retry we still fail safe.
        for attempt in range(1, HAIKU_ATTEMPTS + 1):
            try:
                response_body = await asyncio.wait_for(
                    loop.run_in_executor(None, _call_haiku), timeout=HAIKU_TIMEOUT_S
                )

                text = ""
                for block in response_body.get("content", []):
                    if block.get("type") == "text":
                        text += block.get("text", "")

                match = re.search(r'\{.*\}', text, re.DOTALL)
                if not match:
                    logger.warning("Could not parse JSON from Haiku: %s", text)
                    return True
                parsed = json.loads(match.group(0))
                is_emergency = parsed.get("is_emergency_present", True)
                logger.info("Haiku context check result: %s. Reason: %s", is_emergency, parsed.get("reason"))
                return is_emergency

            except (asyncio.TimeoutError, Exception) as exc:
                if attempt < HAIKU_ATTEMPTS:
                    logger.warning("Haiku context check failed (%r), retrying (%d/%d)",
                                   exc, attempt, HAIKU_ATTEMPTS)
                    continue
                logger.warning("Haiku context check failed (%r) — defaulting to emergency", exc)
                return True
        return True

    @staticmethod
    def _find_keyword(folded_text: str, flag_name: str) -> Optional[str]:
        """Return the first keyword of `flag_name` (any language) found in the folded text."""
        for kw in flag_keywords(flag_name):
            if contains_keyword(folded_text, kw):
                return kw
        return None

    @staticmethod
    def _find_temperature(folded_text: str) -> Optional[str]:
        for pattern in TEMPERATURE_PATTERNS:
            match = pattern.search(folded_text)
            if match:
                return match.group(0)
        return None

    async def screen(
        self,
        message: str,
        profile_dob: Optional[str] = None,
        locale: Optional[Locale] = None,
    ) -> tuple[Optional[RedFlag], Optional[int]]:
        """
        Screen the message for emergency red flags.

        Args:
            message: Raw parent message (any language).
            profile_dob: Child profile date of birth (ISO) if attached.
            locale: Response locale for the reason/action text (default English).
                    It never affects WHICH flags fire — all language packs always run.
        """
        locale = locale or get_locale("en")
        age_days = resolve_age_days(message, profile_dob)
        text = fold(message)

        # 1. Age-independent Unambiguous checks
        for name in UNAMBIGUOUS_FLAGS:
            if self._find_keyword(text, name):
                return self._create_red_flag(name, locale), age_days

        # 2. Age-independent Context-Sensitive checks
        for name in CONTEXT_SENSITIVE_FLAGS:
            kw = self._find_keyword(text, name)
            if kw:
                is_real = await self._haiku_context_check(kw, message)
                if is_real:
                    return self._create_red_flag(name, locale), age_days
                # false positive (e.g. negated): skip this flag and continue

        # 3. Age-dependent checks
        if age_days is not None:
            for flag in AGE_DEPENDENT_FLAGS:
                if age_days >= flag["max_age_days"]:
                    continue
                matched = self._find_keyword(text, flag["name"])
                if not matched and flag["name"] == "fever_young_infant":
                    matched = self._find_temperature(text)
                if not matched:
                    continue
                # Both age flags are context-sensitive ("no fever" must not trigger).
                is_real = await self._haiku_context_check(matched, message)
                if not is_real:
                    continue
                return self._create_red_flag(flag["name"], locale), age_days

        return None, age_days

    @staticmethod
    def _create_red_flag(name: str, locale: Locale) -> RedFlag:
        return RedFlag(
            detected=True,
            reason=locale.t(f"flag_{name}_reason"),
            immediate_action=locale.t(f"flag_{name}_action"),
            triggered_pattern=name,
        )
