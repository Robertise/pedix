"""
Everything a graph node needs from the outside, in one object, so tests can hand in fakes.

Nothing here talks to Bedrock or Qdrant by itself: `llm`, `retrieve`, `safety` and `stage5` are
whatever the caller passes (the real clients in production, scripted fakes in tests).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional

from . import routing
from .interview import LIMITS, Limits

# Seconds each node may take before it is given up on (the graph then uses the node's safe fallback).
DEFAULT_TIMEOUTS: dict[str, float] = {
    "intake": 25.0,
    "triage_rules": 5.0,
    "evidence": 10.0,
    "med_safety": 5.0,
    "reasoner": 30.0,
    "critic": 20.0,
    "communicator": 30.0,
}

Retrieve = Callable[[str, str, Optional[int]], Awaitable[list[dict]]]    # (query_en, lang, age_days) -> chunks


@dataclass
class Deps:
    variant: str = routing.FULL
    question_limits: Limits = LIMITS  # how much the interview may ask (interview.py)
    onto: Any = None                  # ontology.loader.Ontology (None in the no-ontology variant)
    matcher: Any = None               # pedonto.Matcher
    engine: Any = None                # pedonto.Engine
    safety: Any = None                # object with `async screen(message, dob, locale) -> (RedFlag | None, age)`
    llm: Any = None                   # BedrockClient-like: ainvoke_with_tools / ainvoke_text
    retrieve: Optional[Retrieve] = None
    stage5: Any = None                # Stage5OutputGenerator-like: async generate(pathway, chunks, trace, locale)
    validator: Any = None             # OutputValidator-like: validate(text) -> .safe
    timeouts: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_TIMEOUTS))

    @property
    def has_ontology(self) -> bool:
        return self.variant != routing.NO_ONTO
