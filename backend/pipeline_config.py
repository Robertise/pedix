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


def selected_pipeline(env: Optional[Mapping[str, str]] = None) -> str:
    """Return the configured pipeline name. An unknown value is an error, never a silent fallback:
    a typo in the deploy environment must not quietly benchmark the wrong system."""
    value = (env if env is not None else os.environ).get(ENV_VAR, "").strip().lower() or DEFAULT_PIPELINE
    if value not in PIPELINES:
        raise ValueError(f"{ENV_VAR}={value!r} is not one of {sorted(PIPELINES)}")
    return value


def ablation_label(pipeline: str) -> str:
    return PIPELINES[pipeline]
