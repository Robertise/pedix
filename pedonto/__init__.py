"""PedOnto runtime: what the agents and the rule engine call (the data lives in `ontology/`)."""

from .matcher import ABSENT, PRESENT, UNKNOWN, Matcher, MatchResult, Mention, match

__all__ = ["Matcher", "MatchResult", "Mention", "match", "PRESENT", "ABSENT", "UNKNOWN"]
