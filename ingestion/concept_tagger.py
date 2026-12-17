"""
concept_tagger.py: tag every knowledge-base chunk in Qdrant with PedOnto concepts (T2.4b).

Usage (from Pedix/code, with Qdrant running)::

    python ingestion/concept_tagger.py                    # dry run: read, score, write the report, change nothing
    python ingestion/concept_tagger.py --apply            # also write the tags into Qdrant (backup first)
    python ingestion/concept_tagger.py --rollback         # remove the tags from every point
    python ingestion/concept_tagger.py --restore FILE     # put back the tags saved in a backup file

What it writes (only with --apply), three payload keys per point and nothing else::

    concepts        ["PO:ds_convulsions", "PO:fd_fever"]            sorted by score, keyword index
    concept_scores  {"PO:ds_convulsions": 1.0, "PO:fd_fever": 0.43}  0..1, best concept of the chunk = 1
    concepts_meta   {"ontology": "0.9.0", "fingerprint": "...", "tagger": "1", ...}

Vectors and every other payload key stay as they are; nothing is embedded again and no LLM is called.

How a chunk is scored (TF-IDF over concepts instead of words)::

    score(c, d) = (1 + ln n) * (1 + 0.5 * [c named in the section title]) * ln((1 + N) / (1 + df(c)))

n = mentions of c in the chunk body (present, absent or unknown alike: "no fever" is still about fever;
the Haiku context paragraph on top is left out unless --with-context, see body_text),
N = chunks in the collection, df(c) = chunks that mention c. A concept is kept when its score is at
least KEEP_RATIO of the chunk's best score, at most TOP_K per chunk, and scores are divided by the best.

Which words count: `Matcher.for_documents()` (label, alt and the search-only `hidden` terms of every
finding, danger sign and medicine), plus the English label of every Classification ("pneumonia",
"some dehydration"), matched as whole words. A classification whose label is already a finding's
word ("fever") is left to the finding. Labels shared by two age bands tag both ids.

Outputs:
    ingestion/reports/concept_tagging.md   aggregate numbers only, no document text (safe to commit)
    ingestion/out/concept_tags.jsonl       one line per chunk with a short preview (gitignored)
    ingestion/out/concept_tags_backup_*.jsonl   old values of the three keys, written before --apply
"""

from __future__ import annotations

import os
import sys

_INGESTION_DIR = os.path.dirname(os.path.abspath(__file__))
_CODE_DIR = os.path.dirname(_INGESTION_DIR)
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

import argparse  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
import statistics  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from collections.abc import Iterable  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

from qdrant_client import QdrantClient  # noqa: E402
from qdrant_client.http import models as qm  # noqa: E402

from ontology import load_ontology  # noqa: E402
from ontology.loader import Ontology  # noqa: E402
from pedonto.matcher import CONCEPT_TYPES, Matcher  # noqa: E402

logger = logging.getLogger("concept_tagger")

TAGGER_VERSION = "1"
PAYLOAD_KEYS = ("concepts", "concept_scores", "concepts_meta")
INDEX_FIELD = "concepts"
TAGGED_TYPES = CONCEPT_TYPES + ("Classification",)
KEEP_RATIO = 0.4
TOP_K = 8
TITLE_BOOST = 0.5
SCROLL_PAGE = 256
WRITE_BATCH = 64
PREVIEW_CHARS = 160

REPORT_PATH = Path(_INGESTION_DIR) / "reports" / "concept_tagging.md"
OUT_DIR = Path(_INGESTION_DIR) / "out"


# ═════════════════════════════════════════════════════════════════════════════
# Counting and scoring (pure, no Qdrant)
# ═════════════════════════════════════════════════════════════════════════════

CONTEXT_OPENINGS = ("This section", "This chunk", "This is", "This introductory", "This passage", "This excerpt")
CONTEXT_MAX_CHARS = 1200


def body_text(text: str) -> str:
    """The chunk without the context paragraph that contextual_retrieval.py puts on top.

    Stored text is `context + "\n\n" + chunk` (contextual_retrieval.enrich). The context is written by
    an LLM, so a tag counted from it is not evidence from the guideline itself, and it puts clinical
    words on non-clinical chunks ("methodology ... common childhood conditions" -> fever). Measured
    on the real collection (T2.4c): body-only tags match the with-context tags in 248 of 401 chunks
    (mean Jaccard 0.90) and only 6 chunks lose all tags.

    A first paragraph is treated as context only when it looks like one: one paragraph, at most
    CONTEXT_MAX_CHARS, opening like Haiku's contexts do. Otherwise (enrichment failed or was
    skipped) the whole text is the chunk and nothing is removed."""
    head, sep, rest = (text or "").partition("\n\n")
    if sep and rest.strip() and len(head) <= CONTEXT_MAX_CHARS and head.lstrip().startswith(CONTEXT_OPENINGS):
        return rest
    return text or ""


@dataclass(frozen=True)
class TaggerConfig:
    keep_ratio: float = KEEP_RATIO
    top_k: int = TOP_K
    title_boost: float = TITLE_BOOST
    with_context: bool = False      # also count the Haiku context paragraph (see body_text)

    def __post_init__(self) -> None:
        if not 0 < self.keep_ratio <= 1:
            raise ValueError("keep_ratio must be in (0, 1]")
        if self.top_k < 1:
            raise ValueError("top_k must be at least 1")


@dataclass
class ChunkInput:
    point_id: str
    text: str
    title: str = ""
    source_id: str = ""
    chunk_index: int | None = None
    old: dict = field(default_factory=dict)       # current values of PAYLOAD_KEYS on the point


@dataclass
class ChunkTags:
    point_id: str
    counts: dict[str, int]                        # every concept mentioned, with its mention count
    scores: dict[str, float]                      # kept concepts only, 0..1, best = 1.0

    @property
    def concepts(self) -> list[str]:
        return list(self.scores)


class ConceptTagger:
    """Counts concept mentions in guideline text and turns them into per-chunk scores."""

    def __init__(self, onto: Ontology | None = None, config: TaggerConfig = TaggerConfig(),
                 matcher: Matcher | None = None) -> None:
        self.onto = onto or load_ontology()
        self.config = config
        self.matcher = matcher or (Matcher.for_documents() if onto is None else
                                   Matcher(self.onto, fields=("label", "alt", "hidden")))
        self._cls_pattern, self._cls_ids = self._classification_index()

    # ---- what can be tagged ----------------------------------------------------------------------

    def taggable(self) -> dict[str, str]:
        """Concept id -> type, for every concept this tagger can put on a chunk."""
        out = {r.id: r.type for r in self.onto.records.values() if r.type in CONCEPT_TYPES}
        out.update({cid: "Classification" for ids in self._cls_ids.values() for cid in ids})
        return out

    def _classification_index(self):
        """Exact English labels of classifications, longest first. Left out: a label that is already
        a finding's word ("fever": the finding counts it), and an AMBIGUOUS label, one that sits inside
        a longer classification label for another age band ("pneumonia" is the young-infant row, but
        the child rows are "pneumonia (fast breathing)" and "pneumonia with chest indrawing"): tagging
        it would pin a general text to one age band at random. Findings still cover those chunks."""
        classes = [r for r in self.onto.records.values() if r.type == "Classification" and r.label.en.strip()]
        ids: dict[str, list[str]] = defaultdict(list)
        ages: dict[str, set] = defaultdict(set)
        for rec in classes:
            label = rec.label.en.lower().strip()
            ids[label].append(rec.id)
            ages[label].add(tuple(sorted(rec.appliesToAge)))
        self.ambiguous_labels: list[str] = []
        self.finding_labels: list[str] = []
        keep = {}
        for label in sorted(ids):
            if any(m.start == 0 and m.end == len(label) for m in self.matcher.match(label).mentions):
                self.finding_labels.append(label)
                continue
            inside = re.compile(r"(?<![\w-])" + re.escape(label) + r"(?![\w-])")
            if any(other != label and inside.search(other) and ages[other] != ages[label] for other in ids):
                self.ambiguous_labels.append(label)
                continue
            keep[label] = sorted(ids[label])
        labels = sorted(keep, key=lambda s: (-len(s), s))       # longest first: "severe anaemia" before "anaemia"
        pattern = (re.compile(r"(?<![\w-])(" + "|".join(re.escape(s) for s in labels) + r")(?![\w-])")
                   if labels else None)
        return pattern, keep

    # ---- one text --------------------------------------------------------------------------------

    def count(self, text: str) -> Counter:
        """Mentions per concept, whatever their status."""
        counts: Counter = Counter(m.concept for m in self.matcher.match(text or "").mentions)
        if self._cls_pattern is not None:
            for m in self._cls_pattern.finditer((text or "").lower()):
                for cid in self._cls_ids[m.group(1)]:
                    counts[cid] += 1
        return counts

    # ---- a whole collection ----------------------------------------------------------------------

    def tag(self, chunks: list[ChunkInput]) -> list[ChunkTags]:
        """Score every chunk. IDF needs the whole collection, so tag all chunks together."""
        counts = [self.count(c.text if self.config.with_context else body_text(c.text)) for c in chunks]
        titles = [set(self.count(c.title)) if c.title else set() for c in chunks]
        df: Counter = Counter()
        for cnt in counts:
            df.update(cnt.keys())
        n_docs = len(chunks)
        out = []
        for chunk, cnt, title in zip(chunks, counts, titles, strict=True):
            out.append(ChunkTags(chunk.point_id, dict(sorted(cnt.items())),
                                 self.score(cnt, title, df, n_docs)))
        return out

    def score(self, counts: Counter, title_concepts: set, df: Counter, n_docs: int) -> dict[str, float]:
        raw = {}
        for cid, n in counts.items():
            idf = math.log((1 + n_docs) / (1 + df[cid]))
            boost = 1 + self.config.title_boost * (cid in title_concepts)
            raw[cid] = (1 + math.log(n)) * boost * idf
        best = max(raw.values(), default=0.0)
        if best <= 0:
            return {}
        kept = sorted(((cid, s) for cid, s in raw.items() if s >= self.config.keep_ratio * best),
                      key=lambda kv: (-kv[1], kv[0]))[: self.config.top_k]
        return {cid: round(s / best, 4) for cid, s in kept}

    def meta(self) -> dict:
        return {
            "ontology": self.onto.version,
            "fingerprint": self.onto.fingerprint(),
            "tagger": TAGGER_VERSION,
            "keep_ratio": self.config.keep_ratio,
            "top_k": self.config.top_k,
            "context": self.config.with_context,
        }

    def payload_for(self, tags: ChunkTags) -> dict:
        return {"concepts": tags.concepts, "concept_scores": tags.scores, "concepts_meta": self.meta()}


# ═════════════════════════════════════════════════════════════════════════════
# Qdrant
# ═════════════════════════════════════════════════════════════════════════════

def read_chunks(client: QdrantClient, collection: str) -> list[ChunkInput]:
    """Every point of the collection, in a stable order (by source, then chunk index, then id)."""
    fields = ["text", "section_title", "source_id", "source_doc", "chunk_index", *PAYLOAD_KEYS]
    chunks: list[ChunkInput] = []
    offset = None
    while True:
        points, offset = client.scroll(collection_name=collection, limit=SCROLL_PAGE, offset=offset,
                                       with_payload=fields, with_vectors=False)
        for p in points:
            pl = p.payload or {}
            chunks.append(ChunkInput(
                point_id=str(p.id), text=pl.get("text") or "", title=pl.get("section_title") or "",
                source_id=pl.get("source_id") or pl.get("source_doc") or "", chunk_index=pl.get("chunk_index"),
                old={k: pl[k] for k in PAYLOAD_KEYS if k in pl},
            ))
        if offset is None:
            break
    chunks.sort(key=lambda c: (c.source_id, c.chunk_index if c.chunk_index is not None else -1, c.point_id))
    return chunks


def _batched(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def write_backup(chunks: list[ChunkInput], out_dir: Path) -> Path | None:
    """Save the current values of the three keys (only points that have any). None if nothing to save."""
    rows = [{"id": c.point_id, "payload": c.old} for c in chunks if c.old]
    if not rows:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"concept_tags_backup_{stamp}.jsonl"
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return path


def ensure_index(client: QdrantClient, collection: str) -> None:
    try:
        client.create_payload_index(collection_name=collection, field_name=INDEX_FIELD,
                                    field_schema=qm.PayloadSchemaType.KEYWORD)
    except Exception as exc:     # already there, or the server refuses: tags still work without it
        logger.debug("Payload index %s: %s", INDEX_FIELD, exc)


def apply_tags(client: QdrantClient, collection: str, tagger: ConceptTagger, tags: list[ChunkTags]) -> int:
    """Write the three keys on every point. Overwrites only those keys."""
    ops = [qm.SetPayloadOperation(set_payload=qm.SetPayload(payload=tagger.payload_for(t), points=[t.point_id]))
           for t in tags]
    for batch in _batched(ops, WRITE_BATCH):
        client.batch_update_points(collection_name=collection, update_operations=batch, wait=True)
    ensure_index(client, collection)
    return len(ops)


def rollback(client: QdrantClient, collection: str) -> int:
    """Remove the three keys from every point and drop the index: the collection as before T2.4."""
    ids = [c.point_id for c in read_chunks(client, collection) if c.old]
    for batch in _batched(ids, WRITE_BATCH):
        client.delete_payload(collection_name=collection, keys=list(PAYLOAD_KEYS), points=batch, wait=True)
    try:
        client.delete_payload_index(collection_name=collection, field_name=INDEX_FIELD)
    except Exception as exc:
        logger.debug("Drop index %s: %s", INDEX_FIELD, exc)
    return len(ids)


def restore(client: QdrantClient, collection: str, backup: Path) -> int:
    """Put back the values saved by write_backup (points absent from the file are left alone)."""
    rows = [json.loads(line) for line in backup.read_text(encoding="utf-8").splitlines() if line.strip()]
    for batch in _batched(rows, WRITE_BATCH):
        ids = [r["id"] for r in batch]
        client.delete_payload(collection_name=collection, keys=list(PAYLOAD_KEYS), points=ids, wait=True)
        ops = [qm.SetPayloadOperation(set_payload=qm.SetPayload(payload=r["payload"], points=[r["id"]]))
               for r in batch if r["payload"]]
        if ops:
            client.batch_update_points(collection_name=collection, update_operations=ops, wait=True)
    return len(rows)


def tag_collection(client: QdrantClient, collection: str, tagger: ConceptTagger | None = None,
                   apply: bool = False, out_dir: Path = OUT_DIR,
                   report_path: Path | None = REPORT_PATH) -> dict:
    """Read, score, report; with apply=True also back up and write. Returns a summary dict."""
    tagger = tagger or ConceptTagger()
    chunks = read_chunks(client, collection)
    tags = tagger.tag(chunks)
    summary = summarize(tagger, chunks, tags)
    summary["collection"] = collection
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_report(summary), encoding="utf-8")
    if out_dir is not None:
        write_jsonl(chunks, tags, out_dir / "concept_tags.jsonl")
    summary["backup"] = None
    summary["written"] = 0
    if apply:
        backup = write_backup(chunks, out_dir) if out_dir is not None else None
        summary["backup"] = str(backup) if backup else None
        summary["written"] = apply_tags(client, collection, tagger, tags)
    return summary


def write_jsonl(chunks: list[ChunkInput], tags: list[ChunkTags], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for c, t in zip(chunks, tags, strict=True):
            preview = " ".join(c.text.split())[:PREVIEW_CHARS]
            fh.write(json.dumps({"id": c.point_id, "source_id": c.source_id, "chunk_index": c.chunk_index,
                                 "title": c.title, "concepts": t.concepts, "scores": t.scores,
                                 "counts": t.counts, "preview": preview}, ensure_ascii=False) + "\n")


# ═════════════════════════════════════════════════════════════════════════════
# Report (aggregate numbers only)
# ═════════════════════════════════════════════════════════════════════════════

def summarize(tagger: ConceptTagger, chunks: list[ChunkInput], tags: list[ChunkTags]) -> dict:
    taggable = tagger.taggable()
    meta = tagger.meta()
    n = len(chunks)
    per_chunk = [len(t.scores) for t in tags]
    df_kept: Counter = Counter(cid for t in tags for cid in t.scores)
    df_any: Counter = Counter(cid for t in tags for cid in t.counts)
    by_source: dict[str, list[int]] = defaultdict(list)
    for c, k in zip(chunks, per_chunk, strict=True):
        by_source[c.source_id or "(none)"].append(k)
    already = [c for c in chunks if c.old]
    stale = [c for c in already if (c.old.get("concepts_meta") or {}).get("fingerprint") != meta["fingerprint"]
             or (c.old.get("concepts_meta") or {}).get("tagger") != TAGGER_VERSION]
    changed = sum(1 for c, t in zip(chunks, tags, strict=True) if c.old and
                  (c.old.get("concepts") != t.concepts or c.old.get("concept_scores") != t.scores))
    never = defaultdict(list)
    for cid, typ in sorted(taggable.items()):
        if df_kept[cid] == 0:
            never[typ].append(cid)
    return {
        "meta": meta,
        "chunks": n,
        "tagged": sum(1 for k in per_chunk if k),
        "mean_concepts": round(statistics.mean(per_chunk), 2) if per_chunk else 0.0,
        "median_concepts": statistics.median(per_chunk) if per_chunk else 0,
        "max_concepts": max(per_chunk, default=0),
        "mentions": sum(sum(t.counts.values()) for t in tags),
        "taggable": len(taggable),
        "taggable_by_type": dict(sorted(Counter(taggable.values()).items())),
        "reached": len(df_kept),
        "reached_by_type": dict(sorted(Counter(taggable[c] for c in df_kept if c in taggable).items())),
        "by_source": {s: {"chunks": len(v), "untagged": sum(1 for k in v if not k),
                          "mean": round(statistics.mean(v), 2)} for s, v in sorted(by_source.items())},
        "top": sorted(df_kept.items(), key=lambda kv: (-kv[1], kv[0]))[:25],
        "mentioned_not_kept": sorted(c for c in df_any if df_kept[c] == 0),
        "never": {k: v for k, v in sorted(never.items())},
        "already_tagged": len(already),
        "stale": len(stale),
        "would_change": changed,
        "ambiguous_labels": list(tagger.ambiguous_labels),
        "finding_labels": list(tagger.finding_labels),
    }


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "-"


def render_report(s: dict) -> str:
    m = s["meta"]
    lines = [
        "# Concept tagging report",
        "",
        "Generated by `python ingestion/concept_tagger.py` (T2.4b). Aggregate numbers only: no document text.",
        "",
        f"- Collection: `{s.get('collection', '?')}`, {s['chunks']} chunks",
        f"- PedOnto {m['ontology']} (fingerprint `{m['fingerprint']}`), tagger {m['tagger']}, "
        f"keep_ratio {m['keep_ratio']}, top_k {m['top_k']}",
        "",
        "## Summary",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Chunks with at least one concept | {s['tagged']} / {s['chunks']} ({_pct(s['tagged'], s['chunks'])}) |",
        f"| Concepts kept per chunk (mean / median / max) | {s['mean_concepts']} / {s['median_concepts']} / {s['max_concepts']} |",
        f"| Mentions counted (all statuses) | {s['mentions']} |",
        f"| Concepts with at least one chunk | {s['reached']} / {s['taggable']} |",
        f"| Points already tagged / stale (other fingerprint or tagger) | {s['already_tagged']} / {s['stale']} |",
        f"| Already-tagged points whose tags would change | {s['would_change']} |",
        "",
        "## Concepts reached, by type",
        "",
        "| Type | Reached | Taggable |",
        "|---|---|---|",
    ]
    for typ, total in s["taggable_by_type"].items():
        lines.append(f"| {typ} | {s['reached_by_type'].get(typ, 0)} | {total} |")
    lines += ["", "## By source", "", "| Source | Chunks | Untagged | Mean concepts |", "|---|---|---|---|"]
    for src, v in s["by_source"].items():
        lines.append(f"| {src} | {v['chunks']} | {v['untagged']} ({_pct(v['untagged'], v['chunks'])}) | {v['mean']} |")
    lines += ["", "## Most frequent concepts (chunks where kept)", "", "| Concept | Chunks |", "|---|---|"]
    for cid, k in s["top"]:
        lines.append(f"| `{cid}` | {k} |")
    lines += ["", "## Gap map: concepts with no chunk",
              "",
              "These concepts have no evidence chunk in the knowledge base. They show which sources to add next.",
              ""]
    for typ, ids in s["never"].items():
        lines.append(f"- **{typ}** ({len(ids)}): " + ", ".join(f"`{c}`" for c in ids))
    lines += ["", "## Classification labels not used", "",
              "- Already a finding's word (the finding is tagged instead): "
              + (", ".join(f"\"{x}\"" for x in s["finding_labels"]) or "none"),
              "- Ambiguous across age bands (findings cover these chunks): "
              + (", ".join(f"\"{x}\"" for x in s["ambiguous_labels"]) or "none")]
    if s["mentioned_not_kept"]:
        lines += ["", "Mentioned somewhere but never above the keep threshold: "
                  + ", ".join(f"`{c}`" for c in s["mentioned_not_kept"])]
    lines.append("")
    return "\n".join(lines)


# ═════════════════════════════════════════════════════════════════════════════
# CLI
# ═════════════════════════════════════════════════════════════════════════════

def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="concept_tagger", description=__doc__.split("\n\n")[0].strip(),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="write the tags (default: dry run, nothing written to Qdrant)")
    mode.add_argument("--rollback", action="store_true", help="remove concepts, concept_scores, concepts_meta from every point")
    mode.add_argument("--restore", type=Path, metavar="FILE", help="put back the tags saved in a backup file")
    ap.add_argument("--qdrant-host", default=None)
    ap.add_argument("--qdrant-port", type=int, default=None)
    ap.add_argument("--collection", default=None)
    ap.add_argument("--keep-ratio", type=float, default=KEEP_RATIO)
    ap.add_argument("--top-k", type=int, default=TOP_K)
    ap.add_argument("--with-context", action="store_true",
                    help="also count the Haiku context paragraph at the top of each chunk (default: body only)")
    ap.add_argument("--report", type=Path, default=REPORT_PATH)
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    return ap


def _load_env() -> None:
    """Read code/.env like run_ingestion.py does, so QDRANT_HOST / QDRANT_PORT / QDRANT_COLLECTION match."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    env_file = Path(_CODE_DIR) / ".env"
    if env_file.exists():
        load_dotenv(env_file)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)
    _load_env()
    host = args.qdrant_host or os.environ.get("QDRANT_HOST", "localhost")
    port = args.qdrant_port or int(os.environ.get("QDRANT_PORT", "6333"))
    collection = args.collection or os.environ.get("QDRANT_COLLECTION", "pedix_kb")
    client = QdrantClient(host=host, port=port)
    if not client.collection_exists(collection):
        logger.error("Collection %s not found at %s:%d (is Qdrant running? docker compose up -d qdrant)",
                     collection, host, port)
        return 1

    if args.rollback:
        n = rollback(client, collection)
        logger.info("Removed the concept tags from %d point(s) of %s.", n, collection)
        return 0
    if args.restore:
        n = restore(client, collection, args.restore)
        logger.info("Restored the concept tags of %d point(s) from %s.", n, args.restore)
        return 0

    tagger = ConceptTagger(config=TaggerConfig(keep_ratio=args.keep_ratio, top_k=args.top_k,
                                               with_context=args.with_context))
    s = tag_collection(client, collection, tagger, apply=args.apply, out_dir=args.out_dir, report_path=args.report)
    logger.info("%d chunks, %d with concepts (%s), %d/%d concepts reached. Report: %s",
                s["chunks"], s["tagged"], _pct(s["tagged"], s["chunks"]), s["reached"], s["taggable"], args.report)
    if args.apply:
        logger.info("Wrote tags on %d point(s). Backup of the previous tags: %s", s["written"], s["backup"] or "none (no point had tags)")
    else:
        logger.info("Dry run: nothing written to Qdrant. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
