"""
Qdrant vector database manager.

Responsibilities:
  - Connect to the local Qdrant instance (localhost:6333 by default).
  - Auto-create the knowledge-base collection (384 dims, cosine distance)
    if it does not already exist.
  - Enable payload index on `age_group` for fast metadata filtering.
  - Expose search() and upsert() methods used by the retriever and
    ingestion pipeline.
"""

import logging
from functools import lru_cache
from typing import Optional

from common.embedder import EMBEDDING_DIM
from config import settings
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models

logger = logging.getLogger(__name__)


def _age_filter(age_group_filter: Optional[list[str]]) -> Optional[qdrant_models.Filter]:
    """Match the multi-label list (`age_groups`, new ingestion) OR the legacy single label
    (`age_group`), so old and new points both stay reachable during migration."""
    if not age_group_filter:
        return None
    return qdrant_models.Filter(
        should=[
            qdrant_models.FieldCondition(key="age_groups", match=qdrant_models.MatchAny(any=age_group_filter)),
            qdrant_models.FieldCondition(key="age_group", match=qdrant_models.MatchAny(any=age_group_filter)),
        ]
    )


def _to_chunk(point_id, score: float, payload: dict) -> dict:
    """One Qdrant point as the chunk dict the retriever, reranker and agents use."""
    return {
        "chunk_id": str(point_id),
        "score": score,
        "text": payload.get("text", ""),
        "source_authority": payload.get("source_authority", "Unknown"),
        "age_group": payload.get("age_group", "all"),
        "age_groups": payload.get("age_groups") or [payload.get("age_group", "all")],
        "content_type": payload.get("content_type", ""),
        "doc_id": payload.get("doc_id", ""),
        "source_id": payload.get("source_id", ""),
        "language": payload.get("language", ""),
        "license_spdx": payload.get("license_spdx", ""),
        "source_url": payload.get("source_url", ""),
        "attribution": payload.get("attribution", ""),
        # PedOnto tags written by ingestion/concept_tagger.py (empty before T2.4 was applied)
        "concepts": list(payload.get("concepts") or []),
        "concept_scores": dict(payload.get("concept_scores") or {}),
    }


class QdrantManager:
    """
    Thin wrapper around QdrantClient with auto-collection-creation and
    payload indexing.
    """

    def __init__(self, host: str, port: int, collection_name: str,
                 client: Optional[QdrantClient] = None) -> None:
        """`client` lets tests pass `QdrantClient(":memory:")`; production leaves it out."""
        self.collection_name = collection_name
        self.client = client if client is not None else QdrantClient(host=host, port=port)
        logger.info("QdrantManager connected to %s:%d", host, port)

    def ensure_collection(self) -> None:
        """
        Create the Qdrant collection if it does not already exist.

        Configuration:
          - Vector size: 384 (all-MiniLM-L6-v2)
          - Distance metric: Cosine
          - Payload index: keyword index on `age_group` for O(1) filtering
        """
        existing = [c.name for c in self.client.get_collections().collections]
        if self.collection_name in existing:
            logger.info("Qdrant collection '%s' already exists.", self.collection_name)
            return

        logger.info("Creating Qdrant collection '%s'…", self.collection_name)
        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=qdrant_models.VectorParams(
                size=EMBEDDING_DIM,
                distance=qdrant_models.Distance.COSINE,
            ),
        )

        # Payload index on age_group enables fast metadata pre-filtering
        for field_name in ("age_group", "age_groups", "source_id", "language"):
            self.client.create_payload_index(
                collection_name=self.collection_name,
                field_name=field_name,
                field_schema=qdrant_models.PayloadSchemaType.KEYWORD,
            )
        logger.info("Collection '%s' created with payload indexes.", self.collection_name)

    def search(
        self,
        query_vector: list[float],
        age_group_filter: Optional[list[str]] = None,
        top_k: int = 10,
    ) -> list[dict]:
        """
        Search for relevant chunks with optional metadata filter.

        Args:
            query_vector: Embedding of the query (384-dim float list).
            age_group_filter: List of age_group values to include
                              (e.g. ["infant", "all"]). None means no filter.
            top_k: Number of candidates to retrieve before reranking.

        Returns:
            List of chunk dicts with id, score, and payload fields.
        """
        query_filter = _age_filter(age_group_filter)

        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=top_k,
            with_payload=True,
        )

        return [_to_chunk(hit.id, hit.score, hit.payload or {}) for hit in results.points]

    def search_by_concepts(
        self,
        weights: dict[str, float],
        age_group_filter: Optional[list[str]] = None,
        top_k: int = 10,
    ) -> list[dict]:
        """
        Chunks tagged with any of the concepts, best first (T2.5).

        The score of a chunk is the sum over its tags of `weights[concept] * concept_scores[concept]`:
        how much of the chunk is about the concepts asked for, weighted by how close each concept
        is to what the parent said. Ties are broken by chunk id so the order never changes between runs.
        Uses the keyword index on `concepts` written by the tagger; chunks without tags never match.
        """
        if not weights:
            return []
        must: list = [qdrant_models.FieldCondition(
            key="concepts", match=qdrant_models.MatchAny(any=sorted(weights)))]
        age = _age_filter(age_group_filter)
        if age is not None:
            must.append(age)
        scored: list[dict] = []
        offset = None
        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=qdrant_models.Filter(must=must),
                limit=256,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                tag_scores = payload.get("concept_scores") or {}
                total = sum(weights[c] * float(tag_scores.get(c, 0.0)) for c in payload.get("concepts") or [] if c in weights)
                if total > 0:
                    scored.append(_to_chunk(point.id, total, payload))
            if offset is None:
                break
        scored.sort(key=lambda c: (-c["score"], c["chunk_id"]))
        return scored[:top_k]

    def search_no_filter(
        self,
        query_vector: list[float],
        top_k: int = 10,
    ) -> list[dict]:
        """
        Search the entire collection without any age_group filter.
        Used for GENERAL intent queries where age-stratification is irrelevant.
        """
        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=top_k,
            with_payload=True,
        )

        return [_to_chunk(hit.id, hit.score, hit.payload or {}) for hit in results.points]

    def upsert(self, points: list[dict]) -> None:
        """
        Upsert vectors and payloads into the collection.

        Each point dict must have: id, vector (list[float]), payload (dict).
        """
        qdrant_points = [
            qdrant_models.PointStruct(
                id=p["id"],
                vector=p["vector"],
                payload=p["payload"],
            )
            for p in points
        ]
        self.client.upsert(
            collection_name=self.collection_name,
            points=qdrant_points,
        )
        logger.info("Upserted %d points into '%s'.", len(points), self.collection_name)

    def delete_by_doc_id(self, doc_id: str) -> None:
        """Delete all chunks belonging to a document (by doc_id payload)."""
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=qdrant_models.FilterSelector(
                filter=qdrant_models.Filter(
                    must=[
                        qdrant_models.FieldCondition(
                            key="doc_id",
                            match=qdrant_models.MatchValue(value=doc_id),
                        )
                    ]
                )
            ),
        )
        logger.info("Deleted chunks for doc_id=%s from Qdrant.", doc_id)


@lru_cache(maxsize=1)
def get_qdrant_manager() -> QdrantManager:
    """Singleton QdrantManager — instantiated once per process."""
    return QdrantManager(
        host=settings.qdrant_host,
        port=settings.qdrant_port,
        collection_name=settings.qdrant_collection,
    )
