"""Choose the answering pipeline from PEDIX_PIPELINE and wire its dependencies (used by `create_agent`)."""

from __future__ import annotations

from pipeline_config import selected_pipeline

from common.age_utils import map_age_to_group

from . import routing
from .agent import GraphAgent
from .deps import Deps


def wrap_for_pipeline(legacy, *, qdrant, bedrock, env=None):
    """Return `legacy` unchanged for PEDIX_PIPELINE=legacy, else the GraphAgent for the chosen variant.
    The legacy agent is still needed: it answers the button flows and every non-triage question."""
    variant = selected_pipeline(env)
    if variant == "legacy":
        return legacy
    deps = build_deps(variant, legacy=legacy, qdrant=qdrant, bedrock=bedrock)
    return GraphAgent(legacy=legacy, deps=deps)


def build_deps(variant: str, *, legacy, qdrant, bedrock) -> Deps:
    deps = Deps(variant=variant, llm=bedrock, stage5=legacy.stage5, validator=legacy.output_validator)
    if variant == routing.NO_ONTO:
        from agent.stage0_safety import PediatricEmergencyScreen

        deps.safety = PediatricEmergencyScreen(bedrock_client=bedrock)

        async def retrieve(query: str, lang: str, age_days):
            return await legacy.stage2.retrieve(query, map_age_to_group(age_days))

        deps.retrieve = retrieve
        return deps

    from agent.stage0_ontology import OntologyScreen
    from rag.graph_retriever import GraphRetriever

    from pedonto import Engine, Matcher, OntologyGraph

    matcher = Matcher.default()
    deps.onto, deps.matcher = matcher.onto, matcher
    deps.engine = Engine(matcher.onto)
    deps.safety = OntologyScreen(engine=deps.engine, matcher=matcher)
    retriever = GraphRetriever(qdrant, onto=matcher.onto, matcher=matcher, graph=OntologyGraph(matcher.onto), variant="R1")

    async def retrieve(query: str, lang: str, age_days):
        return await retriever.retrieve(query, map_age_to_group(age_days), age_days=age_days, lang=lang)

    deps.retrieve = retrieve
    return deps
