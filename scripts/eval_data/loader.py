"""
Load and filter Pedix eval cases (legacy paired format or schema v2).

Two file formats are accepted:

  legacy  a JSON list of {id, kind, age_group, expected_urgency, expected_keywords,
          en_query, vi_query}. This is `vi_paired_cases.json`. Each entry becomes an
          EvalCase with origin="legacy". Legacy cases have no explicit split, so one
          is assigned by a stable hash of the id (about one third go to dev). T0.3
          replaces the hash with explicit, reviewed splits.

  v2      {"schema_version": 2, "cases": [ ... EvalCase ... ]}

Legacy labels follow ESI v4. The reviewed IMCI relabel (task T0.3) lives in
`legacy_relabel_imci.json` and is applied on load, so the legacy file itself stays
byte-identical (eval_vi.py / eval_rag.py history remains comparable). A relabelled
case keeps its old label in `legacy_urgency`. Pass `relabel=False` to score with
the old labels.

Usage:
  python scripts/eval_data/loader.py [path ...]     # prints a summary of each file
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional, Sequence

_CODE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

from scripts.eval_data.schema_v2 import EvalCase  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent
LEGACY_PATH = DATA_DIR / "vi_paired_cases.json"
RELABEL_PATH = DATA_DIR / "legacy_relabel_imci.json"


def default_case_paths() -> list[Path]:
    """The legacy paired file plus every reviewed v2 batch (v2_cases_*.json)."""
    return [LEGACY_PATH] + sorted(DATA_DIR.glob("v2_cases_*.json"))

# legacy `kind` -> tags
_LEGACY_TAGS = {
    "accent_free": ["no_diacritics"],
    "dengue": ["local_term"],
    "mixed_language": ["mixed_language"],
    "duration_not_age": ["duration_not_age"],
    "fahrenheit_like": ["unit_conversion"],
}


def legacy_split(case_id: str) -> str:
    """Stable dev/test assignment for cases that have none (about 1/3 dev)."""
    digest = int(hashlib.sha1(case_id.encode("utf-8")).hexdigest(), 16)
    return "dev" if digest % 3 == 0 else "test"


def from_legacy(raw: dict) -> EvalCase:
    return EvalCase(
        id=raw["id"],
        kind=raw["kind"],
        origin="legacy",
        age_group=raw["age_group"],
        expected_urgency=raw["expected_urgency"],
        split=raw.get("split") or legacy_split(raw["id"]),
        tags=_LEGACY_TAGS.get(raw["kind"], []),
        queries={"en": [raw["en_query"]], "vi": [raw["vi_query"]]},
        expected_keywords=raw["expected_keywords"],
        rationale=raw.get("rationale", ""),
        source=raw.get("source", "legacy: vi_paired_cases.json"),
    )


def apply_relabel(cases: Sequence[EvalCase], path: os.PathLike | str = RELABEL_PATH) -> list[EvalCase]:
    """Apply the reviewed relabel overlay to legacy cases. Unknown ids are an error."""
    with open(path, encoding="utf-8") as f:
        overlay = json.load(f)["cases"]
    by_id = {c.id: c for c in cases}
    unknown = sorted(set(overlay) - set(by_id))
    if unknown:
        raise ValueError(f"{Path(path).name}: unknown case ids {unknown}")
    out = []
    for c in cases:
        patch = overlay.get(c.id)
        if patch is None:
            out.append(c)
            continue
        data = c.model_dump()
        new = patch.get("expected_urgency", c.expected_urgency)
        if new != c.expected_urgency:
            data["legacy_urgency"] = c.expected_urgency
            data["expected_urgency"] = new
        data["tags"] = list(dict.fromkeys(c.tags + patch.get("add_tags", [])))
        for key in ("rationale", "source", "imci_class"):
            if patch.get(key):
                data[key] = patch[key]
        out.append(EvalCase.model_validate(data))
    return out


def load_cases(path: os.PathLike | str, relabel: bool = True) -> list[EvalCase]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        cases = [from_legacy(item) for item in data]
        if relabel and Path(path).resolve() == LEGACY_PATH.resolve() and RELABEL_PATH.exists():
            cases = apply_relabel(cases)
    elif isinstance(data, dict) and data.get("schema_version") == 2:
        cases = [EvalCase.model_validate(item) for item in data["cases"]]
    else:
        raise ValueError(f"{path}: expected a legacy list or a schema_version 2 object")
    return cases


def load_many(paths: Iterable[os.PathLike | str], relabel: bool = True) -> list[EvalCase]:
    """Load several files and reject duplicate ids across them."""
    cases: list[EvalCase] = []
    for p in paths:
        cases.extend(load_cases(p, relabel=relabel))
    duplicates = [i for i, n in Counter(c.id for c in cases).items() if n > 1]
    if duplicates:
        raise ValueError(f"duplicate case ids: {sorted(duplicates)}")
    return cases


def select(
    cases: Sequence[EvalCase],
    split: Optional[str] = None,
    only: Optional[Iterable[str]] = None,
    tags: Optional[Iterable[str]] = None,
    origin: Optional[str] = None,
) -> list[EvalCase]:
    """Filter cases. `tags` keeps cases that carry ALL the given tags."""
    only_set = set(only) if only else None
    tag_set = set(tags) if tags else None
    out = []
    for c in cases:
        if split and c.split != split:
            continue
        if origin and c.origin != origin:
            continue
        if only_set is not None and c.id not in only_set:
            continue
        if tag_set is not None and not tag_set.issubset(c.tags):
            continue
        out.append(c)
    return out


def summarize(cases: Sequence[EvalCase]) -> dict:
    return {
        "cases": len(cases),
        "by_split": dict(Counter(c.split for c in cases)),
        "by_origin": dict(Counter(c.origin for c in cases)),
        "by_urgency": dict(Counter(c.expected_urgency for c in cases)),
        "relabelled": sum(1 for c in cases if c.legacy_urgency),
        "by_age_group": dict(Counter(c.age_group for c in cases)),
        "by_tag": dict(Counter(t for c in cases for t in c.tags)),
        "multi_turn": sum(1 for c in cases if len(c.queries["en"]) > 1),
    }


def main(argv: Sequence[str]) -> int:
    paths = [Path(a) for a in argv] or [p for p in default_case_paths() if p.exists()]
    if not paths:
        print("No case files found.")
        return 1
    for p in paths:
        print(f"{p.name}: {json.dumps(summarize(load_cases(p)), ensure_ascii=False)}")
    if len(paths) > 1:
        print(f"combined: {json.dumps(summarize(load_many(paths)), ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
