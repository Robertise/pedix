"""
run_ingestion.py — CLI entry point for Pedix ingestion pipeline.

Usage::

    # List declared sources and whether the license gate lets them through
    python run_ingestion.py --list-sources

    # Full ingest of a source declared in sources.yaml
    python run_ingestion.py --source-id who-pocket-book-hospital-care-children

    # Dry run (parse + chunk + dedup only, no writes to Qdrant or DynamoDB)
    python run_ingestion.py --source-id <id> --dry-run

    # Skip contextual retrieval (faster, useful for quick testing)
    python run_ingestion.py --source-id <id> --skip-context

Every source MUST be declared in sources.yaml (license, language, URL). The license
gate refuses anything whose ai_use_permitted is not "yes". Re-running a source
replaces its chunks (deterministic doc_id) instead of duplicating them.

Pipeline stages (in order):
    1. Parse PDF (PyMuPDF) → ParsedDocument
    2. Semantic chunking → list[Chunk]
    3. Metadata tagging  → list[ChunkMetadata]
    4. Contextual Retrieval (Bedrock Haiku) → enriched text per chunk
    5. Embedding (common/embedder.py) → 384-dim vectors
    6. Upsert to Qdrant
       6b. Tag every chunk of the collection with PedOnto concepts (concept_tagger.py; skip with --skip-concepts)
    7. Update pedix_documents in DynamoDB

Exit codes:
    0 — success
    1 — argument / configuration error
    2 — runtime error (partial success possible; check logs)
"""

# ── Path setup (must be first) ────────────────────────────────────────────────
import os
import sys

# Add the `code/` directory to sys.path so `from common.embedder import ...` works
# regardless of where the script is invoked from.
_INGESTION_DIR = os.path.dirname(os.path.abspath(__file__))
_CODE_DIR = os.path.dirname(_INGESTION_DIR)
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

# ── Standard library ──────────────────────────────────────────────────────────
import argparse
import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ── Third-party ───────────────────────────────────────────────────────────────
import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from dotenv import load_dotenv
from tqdm import tqdm

# ── Qdrant ────────────────────────────────────────────────────────────────────
from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models
from qdrant_client.http.exceptions import UnexpectedResponse

# ── Local pipeline modules ────────────────────────────────────────────────────
from parser import PDFParser, ParsedDocument
from chunker import SemanticChunker, Chunk
from metadata_tagger import MetadataTagger, ChunkMetadata
from contextual_retrieval import ContextualRetrieval
from registry import Source, LicenseGateError, load_registry, get_source
from dedup import content_hash, dedup_texts

# ── Common embedder (via sys.path set above) ──────────────────────────────────
from common.embedder import embed_batch, EMBEDDING_DIM

# ── Logging setup ─────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("run_ingestion")

# ── Constants ─────────────────────────────────────────────────────────────────

REGISTRY_PATH = Path(_INGESTION_DIR) / "sources.yaml"
# Payload fields that get a keyword index so metadata filters stay fast.
INDEXED_PAYLOAD_FIELDS = ("age_group", "age_groups", "source_id", "language", "doc_id", "content_hash", "concepts")
DYNAMODB_DOCUMENTS_TABLE = "pedix_documents"
QDRANT_UPSERT_BATCH_SIZE = 64   # vectors per Qdrant upsert call
EMBED_BATCH_SIZE = 32           # texts per embedding forward pass


def retag_concepts(client: QdrantClient, collection_name: str, **tag_options) -> bool:
    """Re-tag the WHOLE collection with PedOnto concepts (IDF depends on every chunk, so a new
    source changes the scores of the old ones too). Never fatal: the chunks are already stored,
    and `python ingestion/concept_tagger.py --apply` can be run again at any time."""
    logger.info("[6b] Tagging the collection with PedOnto concepts...")
    try:
        from concept_tagger import tag_collection
        s = tag_collection(client, collection_name, apply=True, **tag_options)
    except Exception as exc:
        logger.warning("Concept tagging failed: %s (chunks are stored; run concept_tagger.py --apply later).", exc)
        return False
    logger.info("  → %d / %d chunks carry concepts; previous tags backed up to %s.",
                s["tagged"], s["chunks"], s["backup"] or "nothing (no earlier tags)")
    return True


# ═════════════════════════════════════════════════════════════════════════════
# CLI argument parsing
# ═════════════════════════════════════════════════════════════════════════════

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_ingestion",
        description="Ingest a pediatric guideline PDF into the Pedix vector database.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
        Examples:
        python run_ingestion.py --list-sources
        python run_ingestion.py --source-id who-pocket-book-hospital-care-children --dry-run
        """,
    )
    parser.add_argument(
        "--source-id", "-s",
        default=None,
        help="source_id of an entry in sources.yaml (file, license and language come from there).",
    )
    parser.add_argument(
        "--list-sources",
        action="store_true",
        default=False,
        help="Print every registry entry and whether the license gate allows it, then exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Parse and chunk the PDF but do NOT write to Qdrant or DynamoDB. "
            "Prints chunk statistics to stdout."
        ),
    )
    parser.add_argument(
        "--skip-context",
        action="store_true",
        default=False,
        help=(
            "Skip the Bedrock Contextual Retrieval step. "
            "Useful for rapid testing or when Bedrock credentials are unavailable."
        ),
    )
    parser.add_argument(
        "--skip-concepts",
        action="store_true",
        default=False,
        help=(
            "Do not re-tag the collection with PedOnto concepts after the upsert "
            "(run python ingestion/concept_tagger.py --apply later instead)."
        ),
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to a .env file. Defaults to code/.env relative to this script.",
    )
    parser.add_argument(
        "--qdrant-host",
        default=None,
        help="Qdrant host (overrides QDRANT_HOST env var). Default: localhost",
    )
    parser.add_argument(
        "--qdrant-port",
        type=int,
        default=None,
        help="Qdrant port (overrides QDRANT_PORT env var). Default: 6333",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Qdrant collection name (overrides QDRANT_COLLECTION env var).",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        default=False,
        help="Enable DEBUG-level logging.",
    )
    return parser


# ═════════════════════════════════════════════════════════════════════════════
# Qdrant helpers
# ═════════════════════════════════════════════════════════════════════════════

def get_or_create_qdrant_collection(
    client: QdrantClient,
    collection_name: str,
    vector_size: int = EMBEDDING_DIM,
) -> None:
    """
    Ensure the Qdrant collection exists with the correct configuration.

    Creates the collection if it doesn't exist. If it already exists,
    validates the vector dimension. Also enables payload indexing on
    `age_group` for fast filtering.
    """
    try:
        info = client.get_collection(collection_name)
        existing_dim = info.config.params.vectors.size
        if existing_dim != vector_size:
            raise RuntimeError(
                f"Collection '{collection_name}' already exists with vector size "
                f"{existing_dim}, but embedder produces {vector_size}-dim vectors. "
                f"Drop the collection manually and re-run if this is intentional."
            )
        logger.info(
            "Collection '%s' already exists (%d dims) — reusing.",
            collection_name, existing_dim,
        )
    except UnexpectedResponse as exc:
        if exc.status_code == 404:
            logger.info("Creating Qdrant collection '%s' (%d dims)...", collection_name, vector_size)
            client.create_collection(
                collection_name=collection_name,
                vectors_config=qdrant_models.VectorParams(
                    size=vector_size,
                    distance=qdrant_models.Distance.COSINE,
                ),
            )
            logger.info("Collection created.")
        else:
            raise

    # Payload indexes (idempotent): also applied to pre-existing collections so the
    # new metadata fields can be filtered without a rebuild.
    for field_name in INDEXED_PAYLOAD_FIELDS:
        try:
            client.create_payload_index(
                collection_name=collection_name,
                field_name=field_name,
                field_schema=qdrant_models.PayloadSchemaType.KEYWORD,
            )
        except Exception as exc:  # already exists or server refuses: not fatal
            logger.debug("Payload index %s: %s", field_name, exc)


def fetch_known_hashes(client: QdrantClient, collection_name: str, exclude_doc_id: str) -> set:
    """Return content hashes already stored for OTHER documents (cross-doc exact dedup)."""
    hashes: set = set()
    try:
        flt = qdrant_models.Filter(must_not=[qdrant_models.FieldCondition(
            key="doc_id", match=qdrant_models.MatchValue(value=exclude_doc_id))])
        offset = None
        while True:
            points, offset = client.scroll(
                collection_name=collection_name, scroll_filter=flt, limit=256,
                with_payload=["content_hash"], with_vectors=False, offset=offset,
            )
            hashes.update(p.payload.get("content_hash") for p in points
                          if p.payload and p.payload.get("content_hash"))
            if offset is None:
                break
    except Exception as exc:
        logger.warning("Could not read existing hashes for cross-document dedup: %s", exc)
    return hashes


def delete_document_points(client: QdrantClient, collection_name: str, doc_id: str) -> None:
    """Remove every stored chunk of this document so a re-run REPLACES it."""
    client.delete(
        collection_name=collection_name,
        points_selector=qdrant_models.FilterSelector(filter=qdrant_models.Filter(must=[
            qdrant_models.FieldCondition(key="doc_id", match=qdrant_models.MatchValue(value=doc_id))
        ])),
        wait=True,
    )


def upsert_chunks_to_qdrant(
    client: QdrantClient,
    collection_name: str,
    doc_id: str,
    chunks: list[Chunk],
    enriched_texts: list[str],
    metadatas: list[ChunkMetadata],
    vectors: list[list[float]],
    source: Source,
    hashes: list[str],
) -> list[str]:
    """
    Upsert all chunks into Qdrant in batches.

    Args:
        client:          Qdrant client.
        collection_name: Target collection.
        doc_id:          UUID for this document (used in point ID generation).
        chunks:          Original chunk objects (for index / page info).
        enriched_texts:  Contextually enriched text strings (what gets stored).
        metadatas:       Metadata objects, one per chunk.
        vectors:         Embedding vectors, one per chunk.

    Returns:
        List of Qdrant point IDs (UUID strings) for all successfully upserted chunks.
    """
    assert len(chunks) == len(enriched_texts) == len(metadatas) == len(vectors) == len(hashes), (
        "Mismatched list lengths in upsert_chunks_to_qdrant"
    )

    point_ids: list[str] = []
    failed_indices: list[int] = []

    # Build all points first
    points: list[qdrant_models.PointStruct] = []
    for i, (chunk, text, meta, vec, chash) in enumerate(zip(chunks, enriched_texts, metadatas, vectors, hashes)):
        # Deterministic point ID from doc_id + chunk_index
        point_id = str(uuid.uuid5(uuid.UUID(doc_id), f"chunk_{chunk.chunk_index}"))
        payload = {
            "text": text,
            "age_group": meta.age_group,
            "urgency_relevance": meta.urgency_relevance,
            "age_groups": list(meta.age_groups) or [meta.age_group],
            "source_authority": meta.source_authority,
            "content_type": meta.content_type,
            "content_hash": chash,
            **source.chunk_payload_fields(),   # source_id, language, license_spdx, source_url, doc_version, attribution
            "publication_date": meta.publication_date,
            "source_doc": meta.source_doc,
            "chunk_index": chunk.chunk_index,
            "page_start": chunk.page_start,
            "page_end": chunk.page_end,
            "section_title": chunk.section_title,
            "doc_id": doc_id,
        }
        points.append(qdrant_models.PointStruct(
            id=point_id,
            vector=vec,
            payload=payload,
        ))
        point_ids.append(point_id)

    # Upsert in batches
    total_batches = (len(points) + QDRANT_UPSERT_BATCH_SIZE - 1) // QDRANT_UPSERT_BATCH_SIZE
    with tqdm(total=len(points), desc="Upserting to Qdrant", unit="chunk") as pbar:
        for batch_start in range(0, len(points), QDRANT_UPSERT_BATCH_SIZE):
            batch = points[batch_start: batch_start + QDRANT_UPSERT_BATCH_SIZE]
            batch_indices = list(range(batch_start, batch_start + len(batch)))
            try:
                client.upsert(
                    collection_name=collection_name,
                    points=batch,
                    wait=True,
                )
                pbar.update(len(batch))
            except Exception as exc:
                logger.warning(
                    "Failed to upsert batch [%d:%d]: %s — skipping these chunks.",
                    batch_start, batch_start + len(batch), exc,
                )
                for idx in batch_indices:
                    failed_indices.append(idx)
                pbar.update(len(batch))

    if failed_indices:
        logger.warning(
            "%d chunk(s) failed to upsert: indices %s",
            len(failed_indices), failed_indices,
        )
        # Remove failed point IDs from the return list
        successful_ids = [pid for i, pid in enumerate(point_ids) if i not in set(failed_indices)]
        return successful_ids

    logger.info("Successfully upserted %d chunks to Qdrant.", len(point_ids))
    return point_ids


# ═════════════════════════════════════════════════════════════════════════════
# DynamoDB helpers
# ═════════════════════════════════════════════════════════════════════════════

def register_document_in_dynamodb(
    dynamodb_resource,
    table_name: str,
    doc_id: str,
    filename: str,
    source_authority: str,
    chunk_count: int,
    qdrant_ids: list[str],
    status: str = "complete",
    extra: Optional[dict] = None,
) -> None:
    """
    Create or update the document registry entry in DynamoDB.

    Table: pedix_documents
    PK:    doc_id (UUID string)
    """
    table = dynamodb_resource.Table(table_name)
    now_iso = datetime.now(timezone.utc).isoformat()

    item = {
        "doc_id": doc_id,
        "filename": filename,
        "source_authority": source_authority,
        "upload_date": now_iso,
        "chunk_count": chunk_count,
        "status": status,
        "qdrant_ids": qdrant_ids,
    }
    if extra:
        item.update({k: v for k, v in extra.items() if v not in (None, "")})

    try:
        table.put_item(Item=item)
        logger.info(
            "DynamoDB: registered doc_id=%s status=%s chunks=%d",
            doc_id, status, chunk_count,
        )
    except ClientError as exc:
        error_code = exc.response["Error"]["Code"]
        logger.error(
            "DynamoDB put_item failed [%s]: %s — document registry NOT updated.",
            error_code, exc,
        )
        raise


def update_document_status(
    dynamodb_resource,
    table_name: str,
    doc_id: str,
    status: str,
    error_message: Optional[str] = None,
) -> None:
    """Update only the status field of an existing document registry entry."""
    table = dynamodb_resource.Table(table_name)
    update_expr = "SET #s = :status, updated_at = :ts"
    expr_names = {"#s": "status"}
    expr_values: dict = {
        ":status": status,
        ":ts": datetime.now(timezone.utc).isoformat(),
    }
    if error_message:
        update_expr += ", error_message = :err"
        expr_values[":err"] = error_message

    try:
        table.update_item(
            Key={"doc_id": doc_id},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
        )
    except ClientError as exc:
        logger.error("Failed to update document status: %s", exc)


# ═════════════════════════════════════════════════════════════════════════════
# Embedding helpers
# ═════════════════════════════════════════════════════════════════════════════

def embed_with_progress(texts: list[str], batch_size: int = EMBED_BATCH_SIZE) -> list[list[float]]:
    """
    Embed texts in batches with a tqdm progress bar.

    Falls back gracefully per-batch: if a batch fails, logs a warning and
    inserts zero vectors for that batch (so downstream can detect failures).
    """
    all_vectors: list[list[float]] = []
    zero_vec = [0.0] * EMBEDDING_DIM

    total_batches = (len(texts) + batch_size - 1) // batch_size

    with tqdm(total=len(texts), desc="Embedding chunks", unit="chunk") as pbar:
        for batch_start in range(0, len(texts), batch_size):
            batch_texts = texts[batch_start: batch_start + batch_size]
            try:
                batch_vectors = embed_batch(batch_texts, batch_size=batch_size)
                all_vectors.extend(batch_vectors)
            except Exception as exc:
                logger.warning(
                    "Embedding failed for batch [%d:%d]: %s — inserting zero vectors.",
                    batch_start, batch_start + len(batch_texts), exc,
                )
                all_vectors.extend([zero_vec] * len(batch_texts))
            pbar.update(len(batch_texts))

    return all_vectors


# ═════════════════════════════════════════════════════════════════════════════
# Main pipeline
# ═════════════════════════════════════════════════════════════════════════════

def run_pipeline(
    pdf_path: Path,
    src: Source,
    dry_run: bool,
    skip_context: bool,
    qdrant_host: str,
    qdrant_port: int,
    collection_name: str,
    aws_region: str,
    skip_concepts: bool = False,
) -> int:
    """
    Execute the full ingestion pipeline.

    Returns:
        0 on success, 2 on partial failure.
    """
    start_time = time.time()
    source = src.authority
    # Deterministic: same source_id + version => same doc_id => re-run replaces, never duplicates.
    doc_id = src.doc_id
    logger.info("=" * 60)
    logger.info("Pedix Ingestion Pipeline")
    logger.info("  File   : %s", pdf_path)
    logger.info("  Source : %s (%s, %s, license=%s)", src.source_id, source, src.language, src.license_spdx)
    logger.info("  Doc ID : %s", doc_id)
    logger.info("  Dry run: %s", dry_run)
    logger.info("=" * 60)

    # ── Stage 1: Parse ────────────────────────────────────────────────────
    logger.info("[1/7] Parsing PDF...")
    parser = PDFParser()
    try:
        doc: ParsedDocument = parser.parse(pdf_path)
    except FileNotFoundError as exc:
        logger.error("File not found: %s", exc)
        return 1
    except Exception as exc:
        logger.error("PDF parsing failed: %s", exc)
        return 2

    logger.info(
        "  → Parsed %d sections from %d pages. Title: '%s'",
        len(doc.sections), doc.total_pages, doc.title,
    )

    # ── Stage 2: Chunk ────────────────────────────────────────────────────
    logger.info("[2/7] Chunking sections...")
    chunker = SemanticChunker()
    with tqdm(total=len(doc.sections), desc="Chunking sections", unit="section") as pbar:
        chunks: list[Chunk] = chunker.chunk(doc)
        pbar.update(len(doc.sections))

    if not chunks:
        logger.error("No chunks produced from the document. Aborting.")
        return 2

    logger.info("  → Produced %d chunks.", len(chunks))
    chunk_texts = [c.text for c in chunks]

    # ── Stage 3: Tag metadata ─────────────────────────────────────────────
    logger.info("[3/7] Tagging metadata...")
    tagger = MetadataTagger(pdf_path=str(pdf_path))
    with tqdm(total=len(chunks), desc="Tagging metadata", unit="chunk") as pbar:
        metadatas: list[ChunkMetadata] = []
        for text in chunk_texts:
            metadatas.append(tagger.tag(text, source_override=source))
            pbar.update(1)

    # Print metadata distribution summary
    age_dist: dict = {}
    urgency_dist: dict = {}
    type_dist: dict = {}
    for m in metadatas:
        age_dist[m.age_group] = age_dist.get(m.age_group, 0) + 1
        urgency_dist[m.urgency_relevance] = urgency_dist.get(m.urgency_relevance, 0) + 1
        type_dist[m.content_type] = type_dist.get(m.content_type, 0) + 1

    logger.info("  → Age groups: %s", age_dist)
    logger.info("  → Urgency: %s", urgency_dist)
    logger.info("  → Content types: %s", type_dist)

    # ── Stage 3b: Dedup (before the expensive enrichment/embedding steps) ──
    hashes = [content_hash(t) for t in chunk_texts]
    known_hashes: set = set()
    try:
        _qc = QdrantClient(host=qdrant_host, port=qdrant_port)
        known_hashes = fetch_known_hashes(_qc, collection_name, doc_id)
    except Exception as exc:
        logger.warning("Cross-document dedup skipped (Qdrant unreachable): %s", exc)
    dd = dedup_texts(chunk_texts, known_hashes=known_hashes)
    logger.info(
        "  → Dedup: kept %d, exact duplicates %d, near duplicates %d.",
        len(dd.keep), len(dd.exact_dupes), len(dd.near_dupes),
    )
    keep = dd.keep
    chunks = [chunks[i] for i in keep]          # chunk_index is preserved => stable point IDs
    chunk_texts = [chunk_texts[i] for i in keep]
    metadatas = [metadatas[i] for i in keep]
    hashes = [hashes[i] for i in keep]
    if not chunks:
        logger.info("Nothing new to ingest after dedup.")
        return 0

    # ── Stage 4: Contextual Retrieval ─────────────────────────────────────
    enriched_texts: list[str]
    if skip_context:
        logger.info("[4/7] Skipping Contextual Retrieval (--skip-context).")
        enriched_texts = chunk_texts
    else:
        logger.info("[4/7] Contextual Retrieval via Bedrock Claude Haiku...")
        # Build document summary from title + first non-table section
        first_text = ""
        for s in doc.sections:
            if not s.is_table and s.text.strip():
                first_text = s.text
                break

        doc_summary = ContextualRetrieval.build_doc_summary(
            title=doc.title,
            first_section_text=first_text,
            source_authority=source,
        )

        try:
            cr = ContextualRetrieval(
                doc_summary=doc_summary,
                aws_region=aws_region,
            )
            enriched_texts = cr.enrich_batch(chunk_texts, show_progress=True)
        except ValueError as exc:
            logger.warning(
                "Contextual Retrieval disabled: %s\n"
                "  → Continuing without enrichment (use --skip-context to suppress this warning).",
                exc,
            )
            enriched_texts = chunk_texts
        except Exception as exc:
            logger.warning(
                "Contextual Retrieval failed: %s — falling back to original chunks.",
                exc,
            )
            enriched_texts = chunk_texts

    logger.info("  → %d chunks enriched/prepared.", len(enriched_texts))

    # ── Dry run: print statistics and exit ───────────────────────────────
    if dry_run:
        logger.info("[DRY RUN] Skipping embed, Qdrant upsert, and DynamoDB update.")
        print("\n" + "=" * 60)
        print("DRY RUN RESULTS")
        print("=" * 60)
        print(f"  PDF             : {pdf_path}")
        print(f"  Source          : {source}")
        print(f"  Pages           : {doc.total_pages}")
        print(f"  Sections parsed : {len(doc.sections)}")
        print(f"  Chunks produced : {len(chunks)}")
        print(f"  Age groups      : {json.dumps(age_dist)}")
        print(f"  Urgency dist.   : {json.dumps(urgency_dist)}")
        print(f"  Content types   : {json.dumps(type_dist)}")
        print("\n  Sample chunks (first 3):")
        for ch in chunks[:3]:
            preview = ch.text[:200].replace("\n", " ")
            print(f"  [{ch.chunk_index}] ({ch.token_estimate} toks) {preview}...")
        print("=" * 60)
        elapsed = time.time() - start_time
        logger.info("Dry run complete in %.1f seconds.", elapsed)
        return 0

    # ── Stage 5: Embed ────────────────────────────────────────────────────
    logger.info("[5/7] Embedding %d chunks...", len(enriched_texts))
    vectors = embed_with_progress(enriched_texts, batch_size=EMBED_BATCH_SIZE)
    logger.info("  → Embedded %d vectors (%d dims).", len(vectors), EMBEDDING_DIM)

    # ── Stage 6: Upsert to Qdrant ─────────────────────────────────────────
    logger.info("[6/7] Upserting to Qdrant at %s:%d...", qdrant_host, qdrant_port)
    try:
        qdrant = QdrantClient(host=qdrant_host, port=qdrant_port)
        get_or_create_qdrant_collection(qdrant, collection_name)
        delete_document_points(qdrant, collection_name, doc_id)   # replace, don't append
        qdrant_ids = upsert_chunks_to_qdrant(
            client=qdrant,
            collection_name=collection_name,
            doc_id=doc_id,
            chunks=chunks,
            enriched_texts=enriched_texts,
            metadatas=metadatas,
            vectors=vectors,
            source=src,
            hashes=hashes,
        )
    except Exception as exc:
        logger.error("Qdrant upsert failed fatally: %s", exc)
        return 2

    logger.info("  → %d / %d points stored in Qdrant.", len(qdrant_ids), len(chunks))

    # ── Stage 6b: Concept tags ────────────────────────────────────────────
    if skip_concepts:
        logger.info("[6b] Skipping concept tagging (--skip-concepts).")
    else:
        retag_concepts(qdrant, collection_name)

    # ── Stage 7: Update DynamoDB ──────────────────────────────────────────
    logger.info("[7/7] Updating DynamoDB document registry...")
    dynamodb_table_prefix = os.environ.get("DYNAMODB_TABLE_PREFIX", "pedix_")
    table_name = f"{dynamodb_table_prefix}documents"

    try:
        dynamo = boto3.resource("dynamodb", region_name=aws_region)
        register_document_in_dynamodb(
            dynamodb_resource=dynamo,
            table_name=table_name,
            doc_id=doc_id,
            filename=pdf_path.name,
            source_authority=source,
            chunk_count=len(qdrant_ids),
            qdrant_ids=qdrant_ids,
            status="complete",
            extra={
                "source_id": src.source_id,
                "language": src.language,
                "license_spdx": src.license_spdx,
                "source_url": src.source_url,
                "doc_version": src.version,
            },
        )
    except NoCredentialsError:
        logger.error(
            "AWS credentials not found. Configure ~/.aws/credentials or set "
            "AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY env vars."
        )
        return 2
    except Exception as exc:
        logger.error("DynamoDB update failed: %s", exc)
        return 2

    # ── Summary ───────────────────────────────────────────────────────────
    elapsed = time.time() - start_time
    logger.info("=" * 60)
    logger.info("Ingestion complete in %.1f seconds.", elapsed)
    logger.info("  Doc ID      : %s", doc_id)
    logger.info("  Chunks total: %d", len(chunks))
    logger.info("  Qdrant pts  : %d", len(qdrant_ids))
    logger.info("  Collection  : %s", collection_name)
    logger.info("  DynamoDB    : %s", table_name)
    logger.info("=" * 60)
    return 0


# ═════════════════════════════════════════════════════════════════════════════
# Entry point
# ═════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser_cli = build_arg_parser()
    args = parser_cli.parse_args()

    # Configure log level
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # ── Load environment variables ─────────────────────────────────────────
    env_file = args.env_file
    if env_file is None:
        # Default: code/.env (one level up from this script)
        env_file = Path(_CODE_DIR) / ".env"

    if env_file.exists():
        load_dotenv(env_file)
        logger.debug("Loaded .env from %s", env_file)
    else:
        logger.debug("No .env file at %s — relying on environment variables.", env_file)

    # ── Load the source registry ──────────────────────────────────────────
    try:
        registry = load_registry(REGISTRY_PATH)
    except Exception as exc:
        logger.error("Could not load %s: %s", REGISTRY_PATH, exc)
        sys.exit(1)

    if args.list_sources:
        print(f"{'source_id':48} {'lang':4} {'ai_use':8} {'status':12} gate")
        for sid, sc in registry.items():
            try:
                sc.check_gate()
                gate = "PASS"
            except LicenseGateError as exc:
                gate = f"BLOCKED - {exc}"
            print(f"{sid:48} {sc.language:4} {sc.ai_use_permitted:8} {sc.status:12} {gate[:90]}")
        sys.exit(0)

    if not args.source_id:
        logger.error("--source-id is required (see --list-sources). Ingestion without a registry entry is not allowed.")
        sys.exit(1)

    # ── License gate (fail-closed) ─────────────────────────────────────────
    try:
        src = get_source(registry, args.source_id)
        src.check_gate()
    except LicenseGateError as exc:
        logger.error("LICENSE GATE: %s", exc)
        sys.exit(1)

    # ── Resolve config values (CLI args override env vars) ────────────────
    qdrant_host = args.qdrant_host or os.environ.get("QDRANT_HOST", "localhost")
    qdrant_port = args.qdrant_port or int(os.environ.get("QDRANT_PORT", "6333"))
    collection_name = args.collection or os.environ.get("QDRANT_COLLECTION", "pedix_kb")
    aws_region = os.environ.get("AWS_REGION", "ap-southeast-1")

    # ── Resolve the file declared in the registry ──────────────────────────
    pdf_path: Path = Path(_INGESTION_DIR) / src.file
    if not pdf_path.exists():
        logger.error("File not found: %s", pdf_path)
        sys.exit(1)

    if pdf_path.suffix.lower() not in [".pdf", ".md"]:
        logger.error("File does not have a .pdf or .md extension: %s", pdf_path)
        sys.exit(1)

    # ── Run pipeline ───────────────────────────────────────────────────────
    exit_code = run_pipeline(
        pdf_path=pdf_path,
        src=src,
        dry_run=args.dry_run,
        skip_context=args.skip_context,
        qdrant_host=qdrant_host,
        qdrant_port=qdrant_port,
        collection_name=collection_name,
        aws_region=aws_region,
        skip_concepts=args.skip_concepts,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
