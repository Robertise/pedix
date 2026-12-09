"""
Stage General RAG — Handles GENERAL intent queries by searching the entire KB
without age stratification and generating a prose response.
"""

from dataclasses import dataclass
import asyncio
import logging
from typing import Optional

from common.embedder import embed
from rag.retriever import Retriever
from llm.bedrock_client import BedrockClient
from llm.prompts.general_rag_prompt import GENERAL_RAG_SYSTEM_PROMPT
from guardrails.prompt_constraints import SAFETY_SYSTEM_PROMPT_SNIPPET
from localization import Locale, detect_language, get_locale
from localization.catalog import get_message

logger = logging.getLogger(__name__)


@dataclass
class GeneralRAGResult:
    text: str
    cited_sources: list[dict]


# Minimum sigmoid-normalized reranker score to consider a chunk as relevant.
# ms-marco-MiniLM-L-6-v2 raw logit → sigmoid. Threshold 0.25 ≈ raw logit ~-1.1,
# which reliably separates topic-adjacent noise from actual relevant content.
# Calibrate by observing logged raw/normalized scores in production.
MIN_RELEVANCE_SCORE = 0.25

# Canned texts live in the localization catalogs (oos_response, soft_nudge).
# English copies are kept as module constants for backwards compatibility.
OUT_OF_SCOPE_RESPONSE = get_message("en", "oos_response")
SOFT_NUDGE = get_message("en", "soft_nudge")


class GeneralRAGHandler:
    def __init__(self, retriever: Retriever, bedrock_client: BedrockClient) -> None:
        self.retriever = retriever
        self.llm = bedrock_client

    async def _english_query(
        self, topic_summary: str, retrieval_query: Optional[str], locale: Optional[Locale] = None
    ) -> str:
        """
        The knowledge base and its embedding/reranker models are English.
        Use the English summary from intent detection when we have one; otherwise,
        if the topic is Vietnamese (for example it was recovered from chat history),
        translate it with one small LLM call. Any failure falls back to the original text.
        """
        if retrieval_query:
            return retrieval_query
        is_vi = (locale is not None and locale.lang == "vi") or detect_language(topic_summary) == "vi"
        if not is_vi:
            return topic_summary
        try:
            translated = await self.llm.ainvoke_text(
                system=(
                    "Translate the user's text into English. "
                    "Output only the English translation, nothing else."
                ),
                messages=[{"role": "user", "content": topic_summary}],
                max_tokens=100,
            )
            return translated.strip() or topic_summary
        except Exception as exc:  # retrieval quality degrades, but the request must not fail
            logger.warning("GeneralRAG: topic translation failed (%s) — using original text", exc)
            return topic_summary

    async def handle(
        self,
        topic_summary: str,
        context: list[dict],
        locale: Optional[Locale] = None,
        retrieval_query: Optional[str] = None,
    ) -> GeneralRAGResult:
        locale = locale or get_locale("en")
        oos_response = locale.t("oos_response")

        # 1. Embed the topic summary (English version for search)
        search_query = await self._english_query(topic_summary, retrieval_query, locale)
        loop = asyncio.get_running_loop()
        query_vector = await loop.run_in_executor(None, embed, search_query)

        # 2. Retrieve from Qdrant — NO age_group filter
        chunks = await self.retriever.retrieve_general(
            query_vector=query_vector,
            query_text=search_query,
        )

        # 3. Grounding check — log scores and short-circuit if not relevant enough
        if not chunks:
            logger.info(
                "GeneralRAG: no chunks retrieved for topic=%r — returning out-of-scope",
                topic_summary,
            )
            return GeneralRAGResult(text=oos_response, cited_sources=[])

        best_chunk = chunks[0]
        best_normalized = best_chunk.get("rerank_score", 0.0)
        best_raw = best_chunk.get("rerank_score_raw", None)
        logger.info(
            "GeneralRAG: topic=%r | best_score_normalized=%.4f | best_score_raw=%s | threshold=%.2f",
            topic_summary,
            best_normalized,
            f"{best_raw:.4f}" if best_raw is not None else "n/a (vector-score-only)",
            MIN_RELEVANCE_SCORE,
        )

        if best_normalized < MIN_RELEVANCE_SCORE:
            logger.info(
                "GeneralRAG: score %.4f below threshold %.2f — returning out-of-scope",
                best_normalized,
                MIN_RELEVANCE_SCORE,
            )
            return GeneralRAGResult(text=oos_response, cited_sources=[])

        # 4. Build system + user message
        system = (
            GENERAL_RAG_SYSTEM_PROMPT + "\n\n" + SAFETY_SYSTEM_PROMPT_SNIPPET
            + "\n\n" + locale.directive("prose")
        )
        user_msg = self._build_user_message(topic_summary, chunks)

        # 5. Generate prose
        text = await self.llm.ainvoke_text(
            system=system,
            messages=[{"role": "user", "content": user_msg}],
            max_tokens=locale.scale_tokens(400),
        )

        # 6. If LLM returned the sentinel grounding phrase, map to canonical OOS response
        stripped = text.strip()
        if "isn't covered in my pediatric knowledge base" in stripped:
            logger.info("GeneralRAG: LLM returned out-of-scope sentinel — using OOS response")
            return GeneralRAGResult(text=oos_response, cited_sources=[])

        # 7. Append soft nudge and return
        full_text = stripped + "\n\n" + locale.t("soft_nudge")
        cited_sources = self._build_citations(chunks)
        return GeneralRAGResult(text=full_text, cited_sources=cited_sources)

    def _build_user_message(self, topic_summary: str, chunks: list[dict]) -> str:
        prompt = f"The parent is asking about: {topic_summary}\n\n"
        prompt += "Relevant pediatric guidelines (use these to answer if helpful):\n"
        for i, chunk in enumerate(chunks, 1):
            prompt += f"\n--- Source [{i}] ---\n"
            prompt += f"Authority: {chunk.get('source_authority', 'Unknown')}\n"
            prompt += f"Content:\n{chunk.get('text', '')}\n"
        prompt += "\nPlease write your response now."
        return prompt

    def _build_citations(self, chunks: list[dict]) -> list[dict]:
        citations = []
        for chunk in chunks:
            citations.append({
                "source_authority": chunk.get("source_authority", "Unknown"),
                "doc_id": chunk.get("doc_id", "Unknown"),
            })
        # Deduplicate by doc_id while preserving order
        seen = set()
        deduped = []
        for c in citations:
            if c["doc_id"] not in seen:
                seen.add(c["doc_id"])
                deduped.append(c)
        return deduped
