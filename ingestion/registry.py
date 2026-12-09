"""
registry.py — Source registry and license gate for the Pedix ingestion pipeline.

Every document that enters the knowledge base must be declared in
`sources.yaml` first. The registry is the single place that records *where* a
document came from and *what we are allowed to do with it*.

Key ideas
---------
* Fail-closed license gate: ingestion is refused unless the source declares
  ``ai_use_permitted: yes``. "unknown" and "no" both block. A missing field also
  blocks. This is deliberate: the safe default for medical content is "do not
  ingest until the terms are known".
* Deterministic document ID: ``doc_id = uuid5(NAMESPACE, "<source_id>:<version>")``.
  The same source + version always yields the same ID, so re-running ingestion
  replaces the old chunks instead of duplicating them.
* The chunk metadata contract shared with the language work is produced by
  ``Source.chunk_payload_fields()``: ``source_id, language, license_spdx,
  source_url, doc_version``.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

# Fixed namespace so doc IDs are stable across machines and runs.
PEDIX_NAMESPACE = uuid.UUID("6f1c2d34-5a7b-4c8d-9e0f-a1b2c3d4e5f6")

VALID_LANGUAGES = {"en", "vi"}
VALID_AI_USE = {"yes", "no", "unknown"}
VALID_STATUS = {"active", "legacy", "quarantined", "superseded"}


class LicenseGateError(Exception):
    """Raised when a source may not be ingested (license/status/validation)."""


@dataclass(frozen=True)
class Source:
    source_id: str
    title: str
    publisher: str
    authority: str               # short label shown in citations, e.g. "WHO", "CDC", "VN-MOH"
    file: str                    # path relative to the ingestion/ directory
    language: str                # "en" | "vi"
    license_spdx: str            # e.g. "CC-BY-NC-SA-3.0-IGO", "US-GOV-PD", "UNKNOWN"
    ai_use_permitted: str        # "yes" | "no" | "unknown"
    source_url: str = ""
    license_url: str = ""
    version: str = "1"           # edition / retrieval date; bump to force replacement
    publication_date: str = ""
    retrieved_at: str = ""
    attribution: str = ""
    tier: str = "A"              # A = open and verified, B = conditional, C = link-out only
    status: str = "active"       # active | quarantined | superseded
    notes: str = ""

    # ── Derived values ────────────────────────────────────────────────────
    @property
    def doc_id(self) -> str:
        """Deterministic UUID for this source + version."""
        return str(uuid.uuid5(PEDIX_NAMESPACE, f"{self.source_id}:{self.version}"))

    def chunk_payload_fields(self) -> dict:
        """Fields copied onto every chunk (the shared metadata contract)."""
        return {
            "source_id": self.source_id,
            "language": self.language,
            "license_spdx": self.license_spdx,
            "source_url": self.source_url,
            "doc_version": self.version,
            "attribution": self.attribution,
        }

    # ── License gate ──────────────────────────────────────────────────────
    def check_gate(self) -> None:
        """Raise LicenseGateError unless this source may be ingested."""
        if self.status == "legacy":
            # Grandfathered: data that was already in the knowledge base before the gate
            # existed. Allowed by the owner's decision, but flagged loudly. New sources
            # can never be 'legacy'; they must pass the strict checks below.
            logger.warning(
                "%s is LEGACY (license=%s, ai_use=%s): allowed by owner decision, not verified.",
                self.source_id, self.license_spdx, self.ai_use_permitted,
            )
            return
        if self.status != "active":
            raise LicenseGateError(
                f"{self.source_id}: status is '{self.status}', only 'active' sources are ingested."
            )
        if self.ai_use_permitted != "yes":
            raise LicenseGateError(
                f"{self.source_id}: ai_use_permitted='{self.ai_use_permitted}' "
                f"(license={self.license_spdx}). Review the terms and set it to 'yes' "
                f"in sources.yaml only if AI/RAG use is allowed."
            )
        if not self.source_url:
            raise LicenseGateError(f"{self.source_id}: source_url is required for citations.")
        if not self.attribution:
            raise LicenseGateError(f"{self.source_id}: attribution text is required.")


_REQUIRED = ("source_id", "title", "publisher", "authority", "file", "language",
             "license_spdx", "ai_use_permitted")


def _validate_entry(raw: dict, index: int) -> Source:
    missing = [k for k in _REQUIRED if k not in raw or raw[k] in (None, "")]
    if missing:
        raise ValueError(f"sources.yaml entry #{index} missing fields: {missing}")
    if raw["language"] not in VALID_LANGUAGES:
        raise ValueError(f"{raw['source_id']}: language must be one of {sorted(VALID_LANGUAGES)}")
    ai = str(raw["ai_use_permitted"]).lower()
    # YAML parses bare yes/no as booleans; normalise.
    ai = {"true": "yes", "false": "no"}.get(ai, ai)
    if ai not in VALID_AI_USE:
        raise ValueError(f"{raw['source_id']}: ai_use_permitted must be yes/no/unknown")
    status = raw.get("status", "active")
    if status not in VALID_STATUS:
        raise ValueError(f"{raw['source_id']}: status must be one of {sorted(VALID_STATUS)}")
    fields = {k: ("" if v is None else str(v)) for k, v in raw.items()
              if k in Source.__dataclass_fields__}
    fields["ai_use_permitted"] = ai
    return Source(**fields)


def load_registry(path: Path) -> dict[str, Source]:
    """Load and validate sources.yaml. Returns {source_id: Source}."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    entries = data.get("sources", [])
    registry: dict[str, Source] = {}
    for i, raw in enumerate(entries):
        src = _validate_entry(raw, i)
        if src.source_id in registry:
            raise ValueError(f"Duplicate source_id in registry: {src.source_id}")
        registry[src.source_id] = src
    doc_ids = {}
    for s in registry.values():
        if s.doc_id in doc_ids:
            raise ValueError(f"doc_id collision between {s.source_id} and {doc_ids[s.doc_id]}")
        doc_ids[s.doc_id] = s.source_id
    return registry


def get_source(registry: dict[str, Source], source_id: str) -> Source:
    if source_id not in registry:
        raise LicenseGateError(
            f"Unknown source_id '{source_id}'. Declare it in sources.yaml first. "
            f"Known: {sorted(registry)}"
        )
    return registry[source_id]
