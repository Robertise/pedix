#!/usr/bin/env python3
"""Print knowledge-base statistics from Qdrant: total chunks and breakdowns.

Usage (from code/):  python scripts/kb_stats.py
Reads QDRANT_HOST / QDRANT_PORT / QDRANT_COLLECTION from code/.env or the environment.
"""
import os
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
host = os.environ.get("QDRANT_HOST", "localhost")
port = int(os.environ.get("QDRANT_PORT", "6333"))
coll = os.environ.get("QDRANT_COLLECTION", "pedix_kb")

client = QdrantClient(host=host, port=port)
print(f"Collection '{coll}' at {host}:{port}")
print("Total points (chunks):", client.count(coll, exact=True).count)

by_doc, by_src, by_lang, by_auth = Counter(), Counter(), Counter(), Counter()
hashes, missing_hash = Counter(), 0
offset = None
while True:
    pts, offset = client.scroll(coll, limit=256, with_payload=True, with_vectors=False, offset=offset)
    for p in pts:
        pl = p.payload or {}
        by_doc[(pl.get("source_doc", "?"), (pl.get("doc_id") or "?")[:8])] += 1
        by_src[pl.get("source_id") or "(legacy, no source_id)"] += 1
        by_lang[pl.get("language") or "(legacy, none)"] += 1
        by_auth[pl.get("source_authority", "?")] += 1
        h = pl.get("content_hash")
        if h:
            hashes[h] += 1
        else:
            missing_hash += 1
    if offset is None:
        break

def show(title, counter):
    print(f"\n{title}")
    for k, v in sorted(counter.items(), key=lambda kv: -kv[1]):
        print(f"  {v:6d}  {k}")

show("By source_id", by_src)
show("By source_doc + doc_id prefix (several doc_ids for one file = old duplicate ingests)", by_doc)
show("By authority label", by_auth)
show("By language", by_lang)
dups = sum(1 for v in hashes.values() if v > 1)
print(f"\nChunks without content_hash (legacy): {missing_hash}")
print(f"Duplicate content_hash groups among new chunks: {dups}")
