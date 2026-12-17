"""
Graph-expanded retrieval (task T2.5a).

The current retriever (`rag/retriever.py`) embeds one English sentence and takes the nearest chunks.
This one also reads the parent's message with PedOnto, so it knows *which clinical concepts* were
mentioned, and uses them in three ways::

    message ──► Matcher ──► concepts read (present or unknown; "absent" is dropped)
                                  │
              ┌───────────────────┼───────────────────────────────┐
              ▼                   ▼                               ▼
   A  vector of the message   B  vector of the concept query   C  chunks tagged with the concepts
      (what exists today)        "high fever; convulsions"        (weighted by the ontology graph)
              └───────────────────┴──────────┬────────────────────┘
                                             ▼
                          Reciprocal Rank Fusion  ->  15 candidates
                                             ▼
                          cross-encoder rerank  ->  3 chunks

Four variants add one part each, so the difference between neighbours is the value of that part:

    R0  A                     what Stage 2 does today
    R1  A + B                 the concept query ("translation" through ontology labels)
    R2  A + B + C             + chunks tagged with the concepts that were read
    R3  A + B + C(expanded)   + concepts the graph relates to them (parents, children, rule partners)

The embedder and the cross-encoder are English-only. For a Vietnamese message the English concept
query is therefore what the cross-encoder reads (R1 to R3); an English message keeps the message itself.
Nothing here calls an LLM: the same input always gives the same chunks, in a few milliseconds
plus one embedding per vector search.

Embedder, reranker, Qdrant and ontology are passed in, so tests run with fakes and no model download.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from common.age_utils import AgeGroup

logger = logging.getLogger(__name__)

VARIANTS = ("R0", "R1", "R2", "R3")

_CANDIDATE_K = 10       # candidates from each source
_FUSED_K = 15           # candidates the cross-encoder reads
_TOP_K = 3              # chunks returned
_RRF_K = 60             # standard constant of Reciprocal Rank Fusion

PRESENT, UNKNOWN = "present", "unknown"

EmbedFn = Callable[[str], list[float]]
RerankFn = Callable[[str, list[dict], int], list[dict]]


@dataclass
class Retrieval:
    """One retrieval with everything the evaluation and the reasoning trace need."""

    chunks: list[dict]                                   # final chunks, best first
    variant: str
    lang: str
    concepts: list[str] = field(default_factory=list)    # read from the message, in order of mention
    weights: dict[str, float] = field(default_factory=dict)   # what source C asked for
    concept_query: str = ""
    rerank_query: str = ""
    fell_back: bool = False                              # no concept read: behaved as R0
    sources: dict[str, list[str]] = field(default_factory=dict)   # chunk ids found by A, B, C
    fused: list[str] = field(default_factory=list)       # chunk ids the cross-encoder read
    timings_ms: dict[str, float] = field(default_factory=dict)


def reciprocal_rank_fusion(ranked: dict[str, list[dict]], k: int = _RRF_K, limit: int = _FUSED_K) -> list[dict]:
    """Merge ranked lists: a chunk scores the sum of 1/(k + rank) over the lists that contain it.

    Only ranks count, so cosine scores and concept scores never need a common scale. Ties are broken by
    chunk id, so the result does not depend on dict or hash order. Each chunk keeps the fields of the
    first list that returned it and gets `fused_score` and `via` (the lists that returned it, in order).
    """
    score: dict[str, float] = {}
    first: dict[str, dict] = {}
    via: dict[str, list[str]] = {}
    for name, hits in ranked.items():
        for rank, chunk in enumerate(hits, start=1):
            cid = chunk["chunk_id"]
            score[cid] = score.get(cid, 0.0) + 1.0 / (k + rank)
            first.setdefault(cid, chunk)
            via.setdefault(cid, []).append(name)
    order = sorted(score, key=lambda cid: (-score[cid], cid))[:limit]
    return [{**first[cid], "fused_score": score[cid], "via": via[cid]} for cid in order]


class GraphRetriever:
    def __init__(
        self,
        qdrant,
        *,
        embed: Optional[EmbedFn] = None,
        rerank: Optional[RerankFn] = None,
        onto=None,
        matcher=None,
        graph=None,
        variant: str = "R3",
        candidate_k: int = _CANDIDATE_K,
        fused_k: int = _FUSED_K,
        top_k: int = _TOP_K,
        rrf_k: int = _RRF_K,
    ) -> None:
        if variant not in VARIANTS:
            raise ValueError(f"variant must be one of {VARIANTS}, not {variant!r}")
        if embed is None:
            from common.embedder import embed as embed_text
            embed = embed_text
        if rerank is None:
            from rag.reranker import rerank as cross_encoder_rerank
            rerank = cross_encoder_rerank
        if matcher is None and onto is None:
            from pedonto import Matcher
            matcher = Matcher.default()          # cached: building the phrase trie is the slow part
            onto = matcher.onto
        if onto is None:
            from ontology.loader import load_ontology
            onto = load_ontology()
        if matcher is None:
            from pedonto import Matcher
            matcher = Matcher(onto)
        if graph is None:
            from pedonto import OntologyGraph
            graph = OntologyGraph(onto)
        self.qdrant = qdrant
        self._embed = embed
        self._rerank = rerank
        self.onto = onto
        self.matcher = matcher
        self.graph = graph
        self.variant = variant
        self.candidate_k = candidate_k
        self.fused_k = fused_k
        self.top_k = top_k
        self.rrf_k = rrf_k
        self._measured = [f for f in onto.by_type("Finding", "DangerSign") if getattr(f, "thresholds", None)]

    # -- reading the message ---------------------------------------------------------------------

    def read_concepts(self, text: str, age_days: Optional[int] = None) -> tuple[list[str], Optional[int]]:
        """Concepts the message is about, in order of mention: present or unknown, never absent.

        Findings that a measurement proves ("62 breaths a minute" at 6 months) are added after the ones
        named. A parent's word that a measurement contradicts is kept: for finding evidence it is
        still what the parent is worried about. Returns the concepts and the age used.
        """
        result = self.matcher.match(text)
        statuses = result.statuses()
        age = age_days if age_days is not None else result.age_days
        out: list[str] = []
        for mention in result.mentions:      # sorted by position
            if statuses.get(mention.concept) in (PRESENT, UNKNOWN) and mention.concept not in out:
                out.append(mention.concept)
        if age is not None:
            for finding in self._measured:
                threshold = self.onto.threshold_for(finding.id, age)
                if threshold is not None and threshold.measure in result.measurements \
                        and threshold.met(result.measurements[threshold.measure]) and finding.id not in out:
                    out.append(finding.id)
        return out, age

    def concept_query(self, concepts: list[str]) -> str:
        """English labels of the concepts, e.g. "convulsions; fever": the ontology's own words, nothing invented."""
        return "; ".join(self.onto.get(c).label.en for c in concepts)

    def weights_for(self, concepts: list[str], age_days: Optional[int]) -> dict[str, float]:
        """What source C searches for. R2: the concepts read. R3: plus what the graph relates to them."""
        if self.variant == "R3":
            weights = dict(self.graph.expand(concepts, age_days))
            for c in concepts:       # medicines are not in the graph's expansion; what was named counts fully
                weights[c] = 1.0
            return weights
        return {c: 1.0 for c in concepts}

    # -- retrieval --------------------------------------------------------------------------------

    def search(self, text: str, age_group: AgeGroup, *, age_days: Optional[int] = None, lang: str = "en") -> Retrieval:
        """Retrieve for one message. `lang` is the message language: "vi" makes R1 to R3 rerank with the
        English concept query instead of the message, because the cross-encoder cannot read Vietnamese."""
        out = Retrieval(chunks=[], variant=self.variant, lang=lang)
        text = (text or "").strip()
        if not text:
            return out
        timings = out.timings_ms
        t_start = time.perf_counter()

        def lap(name: str, since: float) -> float:
            now = time.perf_counter()
            timings[name] = round((now - since) * 1000, 2)
            return now

        age_filter = [age_group.value, "all"]
        use_ontology = self.variant != "R0"

        t = time.perf_counter()
        concepts: list[str] = []
        age = age_days
        if use_ontology:
            concepts, age = self.read_concepts(text, age_days)
            t = lap("read", t)
        out.concepts = concepts
        out.fell_back = use_ontology and not concepts

        ranked: dict[str, list[dict]] = {}
        t = time.perf_counter()
        vector_a = self._embed(text)
        t = lap("embed_a", t)
        ranked["A"] = self.qdrant.search(vector_a, age_filter, self.candidate_k)
        t = lap("search_a", t)

        if use_ontology and concepts:
            out.concept_query = self.concept_query(concepts)
            vector_b = self._embed(out.concept_query)
            t = lap("embed_b", t)
            ranked["B"] = self.qdrant.search(vector_b, age_filter, self.candidate_k)
            t = lap("search_b", t)
            if self.variant in ("R2", "R3"):
                out.weights = self.weights_for(concepts, age)
                t = lap("expand", t)
                ranked["C"] = self.qdrant.search_by_concepts(out.weights, age_filter, self.candidate_k)
                t = lap("search_c", t)
        out.sources = {name: [c["chunk_id"] for c in hits] for name, hits in ranked.items()}

        if len(ranked) == 1:
            candidates = [{**c, "via": ["A"]} for c in ranked["A"]]
        else:
            candidates = reciprocal_rank_fusion(ranked, self.rrf_k, self.fused_k)
        t = lap("fuse", t)
        out.fused = [c["chunk_id"] for c in candidates]

        if lang == "vi" and out.concept_query:
            out.rerank_query = out.concept_query
        else:
            out.rerank_query = text
        chunks = self._rerank(out.rerank_query, candidates, self.top_k) if candidates else []
        t = lap("rerank", t)

        asked = out.weights or {c: 1.0 for c in concepts}
        for chunk in chunks:
            tags = chunk.get("concept_scores") or {}
            chunk["matched_concepts"] = sorted(
                (c for c in chunk.get("concepts") or [] if c in asked),
                key=lambda c: (-asked[c] * float(tags.get(c, 0.0)), c))
        out.chunks = chunks
        timings["total"] = round((time.perf_counter() - t_start) * 1000, 2)
        logger.info("GraphRetriever %s: %d concepts, %d fused, %d returned in %.0f ms",
                    self.variant, len(concepts), len(candidates), len(chunks), timings["total"])
        return out

    async def retrieve(self, query_text: str, age_group: AgeGroup, age_days: Optional[int] = None,
                       lang: str = "en") -> list[dict]:
        """Async wrapper with the same job as `Retriever.retrieve`: up to 3 chunks, best first.
        Each chunk also has `matched_concepts` (ontology concepts behind it) and `via` (A, B, C)."""
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, lambda: self.search(query_text, age_group, age_days=age_days, lang=lang))
        return result.chunks
