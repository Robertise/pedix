#!/usr/bin/env python3
"""Show WHAT is retrieved for each test case: with the age filter and without it.

Usage (from code/):
  python scripts/debug_retrieval.py                       # gap cases
  python scripts/debug_retrieval.py --only gap_006 gap_010
Prints source_id / authority / age labels / first words of each top chunk, so you can see
whether the new CDC chunks exist, whether the age filter hides them, or whether the
ranker simply prefers other text.
"""
import argparse
import asyncio
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
for d in (os.path.abspath(os.path.join(SCRIPT_DIR, "..")), os.path.abspath(os.path.join(SCRIPT_DIR, "../backend"))):
    if d not in sys.path:
        sys.path.insert(0, d)

from common.age_utils import AgeGroup  # noqa: E402
from common.embedder import embed  # noqa: E402
from rag.qdrant_client import get_qdrant_manager  # noqa: E402
from rag.reranker import get_reranker  # noqa: E402
from rag.retriever import Retriever  # noqa: E402


def show(label, chunks):
    print(f"  {label}")
    if not chunks:
        print("    (nothing)")
    for c in chunks[:3]:
        text = c.get("text", "").replace("\n", " ")
        print(f"    - src={c.get('source_id') or '(legacy)'} auth={c.get('source_authority')} "
              f"age={c.get('age_group')} rerank={c.get('rerank_score', c.get('score', 0)):.4f}")
        print(f"      {text[:110]}")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--testcases", default=os.path.join(SCRIPT_DIR, "eval_data", "rag_testcases_gap.json"))
    ap.add_argument("--only", nargs="*", default=[])
    args = ap.parse_args()
    cases = json.load(open(args.testcases, encoding="utf-8"))
    qdrant = get_qdrant_manager()
    retriever = Retriever(qdrant, get_reranker())
    for tc in cases:
        if args.only and tc["id"] not in args.only:
            continue
        print(f"\n{tc['id']} [{tc['age_group']}] expected={tc.get('expected_source_ids')}\n  Q: {tc['query']}")
        vec = embed(tc["query"])
        filtered = await retriever.retrieve(vec, AgeGroup(tc["age_group"]), tc["query"])
        unfiltered = await retriever.retrieve_general(vec, tc["query"])
        show("WITH age filter:", filtered)
        show("WITHOUT age filter:", unfiltered)


if __name__ == "__main__":
    asyncio.run(main())
