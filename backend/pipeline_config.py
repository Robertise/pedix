"""
Which pipeline answers a triage request.

Selected by the PEDIX_PIPELINE environment variable. The default is `legacy`
(the current Stage 0-5 PedixAgent), so deploying this code changes nothing
until someone opts in.

  value            ablation label   what it is
  ---------------  ---------------  ----------------------------------------------
  legacy           A0               current single-agent Pedix (ESI v4 prompt chain)
  single_onto      A1               ONE LLM agent that receives ontology facts
  graph_no_onto    A2               multi-agent LangGraph, no ontology/rules
  graph            A3               multi-agent LangGraph + PedOnto rule engine
"""

from __future__ import annotations

import os
from typing import Mapping, Optional

PIPELINES: dict[str, str] = {
    "legacy": "A0",
    "single_onto": "A1",
    "graph_no_onto": "A2",
    "graph": "A3",
}
DEFAULT_PIPELINE = "legacy"
ENV_VAR = "PEDIX_PIPELINE"


def _from_settings(attr: str) -> str:
    try:
        from config import settings
        return (getattr(settings, attr, None) or "").strip()
    except Exception:
        return ""


def selected_pipeline(env: Optional[Mapping[str, str]] = None) -> str:
    """Return the configured pipeline name. An unknown value is an error, never a silent fallback:
    a typo in the deploy environment must not quietly benchmark the wrong system."""
    if env is not None:
        raw = env.get(ENV_VAR, "")
    else:
        raw = os.environ.get(ENV_VAR, "") or _from_settings("pedix_pipeline")
    value = raw.strip().lower() or DEFAULT_PIPELINE
    if value not in PIPELINES:
        raise ValueError(f"{ENV_VAR}={value!r} is not one of {sorted(PIPELINES)}")
    return value


def ablation_label(pipeline: str) -> str:
    return PIPELINES[pipeline]


# ── Stage 0 implementation (task T2.6) ───────────────────────────────────────
# ontology  PedOnto Matcher + Engine, deterministic, no LLM (the default since eval A0-s0onto, 2026-12-20:
#           36 flagged, 35 correct, 1 false alarm, against 52 flagged, 22 correct, 30 false alarms for legacy)
# legacy    keyword packs + a Haiku context check (the A0 behaviour, kept for the baseline)
STAGE0_IMPLEMENTATIONS = ("legacy", "ontology")
DEFAULT_STAGE0 = "ontology"
STAGE0_ENV_VAR = "PEDIX_STAGE0"


def selected_stage0(env: Optional[Mapping[str, str]] = None) -> str:
    """Return the configured Stage 0 implementation. An unknown value is an error, never a silent fallback."""
    if env is not None:
        raw = env.get(STAGE0_ENV_VAR, "")
    else:
        raw = os.environ.get(STAGE0_ENV_VAR, "") or _from_settings("pedix_stage0")
    value = raw.strip().lower() or DEFAULT_STAGE0
    if value not in STAGE0_IMPLEMENTATIONS:
        raise ValueError(f"{STAGE0_ENV_VAR}={value!r} is not one of {list(STAGE0_IMPLEMENTATIONS)}")
    return value
