"""
dedup.py — Duplicate detection for the Pedix ingestion pipeline.

Three levels, cheapest first:

1. Document level  - handled by the deterministic doc_id (see registry.py):
                     re-ingesting the same source+version replaces its chunks.
2. Exact chunk     - SHA-256 of normalised text (``content_hash``). Catches the same
                     passage appearing twice in one document or in two documents.
3. Near duplicate  - Jaccard similarity of word 5-gram "shingles". Catches passages
                     that differ only by punctuation, a page header or a few words.

Deliberately NOT done: deduplicating statements that *conflict* across sources
(e.g. two guidelines giving different fever thresholds). Those are different
text, so they survive, and the reasoning stage should see both.

All functions are pure Python (no third-party packages) so they are easy to test.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

NEAR_DUP_THRESHOLD = 0.90   # Jaccard similarity at/above which two chunks are near-duplicates
SHINGLE_SIZE = 5            # words per shingle

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    """Lower-case, strip punctuation and collapse whitespace."""
    return _WS.sub(" ", _PUNCT.sub(" ", text.lower())).strip()


def content_hash(text: str) -> str:
    """Stable fingerprint of a chunk's meaning-bearing text."""
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def shingles(text: str, size: int = SHINGLE_SIZE) -> set[str]:
    words = normalize(text).split()
    if len(words) <= size:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i:i + size]) for i in range(len(words) - size + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


@dataclass
class DedupResult:
    keep: list[int]                       # indices of chunks to keep
    exact_dupes: list[tuple[int, str]]    # (dropped index, reason)
    near_dupes: list[tuple[int, int, float]]  # (dropped index, kept index, similarity)


def dedup_texts(
    texts: list[str],
    known_hashes: set[str] | None = None,
    threshold: float = NEAR_DUP_THRESHOLD,
) -> DedupResult:
    """
    Decide which chunk texts to keep.

    Args:
        texts:         raw chunk texts of ONE document, in order.
        known_hashes:  content hashes already stored from OTHER documents
                       (exact cross-document dedup).
        threshold:     near-duplicate Jaccard threshold.

    The first occurrence is kept; later ones are dropped.
    """
    known = known_hashes or set()
    seen_hashes: set[str] = set()
    kept_shingles: list[tuple[int, set[str]]] = []
    result = DedupResult(keep=[], exact_dupes=[], near_dupes=[])

    for i, text in enumerate(texts):
        h = content_hash(text)
        if h in known:
            result.exact_dupes.append((i, "already in knowledge base (other document)"))
            continue
        if h in seen_hashes:
            result.exact_dupes.append((i, "identical to earlier chunk in this document"))
            continue
        sh = shingles(text)
        dup_of = None
        for j, other in kept_shingles:
            sim = jaccard(sh, other)
            if sim >= threshold:
                dup_of = (j, sim)
                break
        if dup_of:
            result.near_dupes.append((i, dup_of[0], dup_of[1]))
            continue
        seen_hashes.add(h)
        kept_shingles.append((i, sh))
        result.keep.append(i)
    return result
