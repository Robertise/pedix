"""
The tools of the Pedix MCP server, as plain Python so they can be tested without MCP.

Every tool is read-only and deterministic: the same input gives the same output, nothing is stored,
no model is called, and nothing leaves the machine. They expose PedOnto (the pediatric triage ontology
built on WHO IMCI) to any MCP client such as Claude Desktop or Claude Code.

The urgency is a FLOOR from the rules, not a diagnosis: "None / needs_more_information" means the message
does not give the rules enough to decide, which is not the same as "safe".
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

from ontology.loader import Ontology
from pedonto import PRESENT, Engine, Matcher

DISCLAIMER = (
    "Pedix is an informational triage aid based on WHO IMCI rules. It is not medical advice or a diagnosis. "
    "If you are worried about a child, or the child seems very unwell, contact a doctor or emergency services now."
)

MAX_AGE_DAYS = 365 * 18
MAX_TEXT = 4000
LANGS = ("en", "vi")
KINDS = {"Finding", "DangerSign", "Medication", "Classification", "TriageRule", "EvidenceSource"}


def _fold(text: str) -> str:
    """Lower-case and drop Vietnamese tone marks, for forgiving search."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _age_days(age_days: Optional[int], age_months: Optional[float], age_years: Optional[float]) -> Optional[int]:
    """The most precise age given. Months count as 30 days and years as 365, as everywhere else in Pedix."""
    if age_days is not None:
        value = age_days
    elif age_months is not None:
        value = round(age_months * 30)
    elif age_years is not None:
        value = round(age_years * 365)
    else:
        return None
    if value < 0 or value > MAX_AGE_DAYS:
        raise ValueError(f"age must be between 0 and {MAX_AGE_DAYS} days (18 years)")
    return int(value)


class PedOntoTools:
    def __init__(self, onto: Optional[Ontology] = None) -> None:
        self.matcher = Matcher.default() if onto is None else Matcher(onto)
        self.onto = self.matcher.onto
        self.engine = Engine(self.onto)
        self._index: list[tuple[str, str]] = []
        for rec in self.onto.records.values():
            if rec.type not in KINDS:
                continue
            names = []
            if hasattr(rec, "label"):
                names += [rec.label.en, rec.label.vi]
                alt = getattr(rec, "alt", None)
                if alt:
                    names += list(alt.en) + list(alt.vi)
            else:
                names.append(getattr(rec, "title", rec.id))
            self._index.append((rec.id, " | ".join(_fold(n) for n in names if n)))

    # ---- helpers ---------------------------------------------------------------------------------------------

    def _label(self, id_: str, lang: str) -> str:
        """Readable name of any record: concepts have a label, rules a description, sources a title."""
        rec = self.onto.records.get(id_)
        if rec is None:
            return id_
        for attr in ("label", "description"):
            text = getattr(rec, attr, None)
            if text is not None:
                return getattr(text, lang, None) or text.en
        return getattr(rec, "title", id_)

    def _source(self, source: str, page: Optional[str]) -> dict[str, Any]:
        rec = self.onto.records.get(source)
        return {"id": source, "title": getattr(rec, "title", source), "publisher": getattr(rec, "publisher", None),
                "license": getattr(rec, "license", None), "page": page}

    def _lang(self, lang: str) -> str:
        return lang if lang in LANGS else "en"

    # ---- tools -----------------------------------------------------------------------------------------------

    def triage_assess(self, message: str, age_days: Optional[int] = None, age_months: Optional[float] = None,
                      age_years: Optional[float] = None, lang: str = "en") -> dict[str, Any]:
        """Read a parent's message (English or Vietnamese) and return the WHO IMCI-based urgency floor with the
        rules and sources behind it, plus the questions whose answer could raise it."""
        lang = self._lang(lang)
        text = (message or "").strip()
        if not text:
            return {"status": "needs_message", "disclaimer": DISCLAIMER}
        if len(text) > MAX_TEXT:
            raise ValueError(f"message is longer than {MAX_TEXT} characters")
        found = self.matcher.match(text)
        age = _age_days(age_days, age_months, age_years)
        age = age if age is not None else found.age_days
        statuses = found.statuses()
        findings = [{"id": c, "label": self._label(c, lang), "status": s}
                    for c, s in sorted(statuses.items()) if c in self.onto and self.onto.get(c).type in ("Finding", "DangerSign")]
        if age is None:
            return {"status": "needs_age", "detail": "Give the child's age (age_days, age_months or age_years), "
                    "because the rules and cut-offs depend on it.", "findings": findings, "disclaimer": DISCLAIMER}
        a = self.engine.assess(age, statuses, found.measurements)
        return {
            "status": "ok" if a.urgency else "needs_more_information",
            "urgency": a.urgency,
            "urgency_if_unmentioned_findings_were_absent": a.urgency_if_unmentioned_absent,
            "age_days": a.age_days,
            "findings": findings,
            "measurements": found.measurements,
            "classifications": [{"id": c, "label": self._label(c, lang)} for c in a.classifications],
            "emergency_signs": [{"id": c, "label": self._label(c, lang)} for c in a.emergency_signs],
            "rules": [{"id": f.rule, "label": self._label(f.rule, lang), "urgency": f.urgency,
                       "matched": [self._label(m, lang) for m in f.matched],
                       "sources": [self._source(s, p) for s, p in f.sources]} for f in a.fired_rules],
            "next_questions": [{"finding": q.finding, "ask": self._label(q.finding, lang), "could_raise_to": q.raises_to,
                                "needs_other_answers": q.needs_others} for q in a.questions[:5]],
            "conflicts": [{"finding": self._label(c.finding, lang), "message_said": c.said, "measured": c.value,
                           "measure": c.measure} for c in a.conflicts],
            "sources": [self._source(s, p) for s, p in a.sources],
            "ontology": {"version": a.ontology_version, "fingerprint": a.ontology_fingerprint},
            "disclaimer": DISCLAIMER,
        }

    def search_concepts(self, query: str, kind: Optional[str] = None, lang: str = "en", limit: int = 10) -> dict[str, Any]:
        """Find PedOnto concepts (findings, danger signs, medicines, classifications, rules, sources) by name."""
        lang = self._lang(lang)
        if kind is not None and kind not in KINDS:
            raise ValueError(f"kind must be one of {sorted(KINDS)}")
        needle = _fold((query or "").strip())
        if not needle:
            return {"results": []}
        limit = max(1, min(int(limit), 50))
        scored = []
        for id_, haystack in self._index:
            rec = self.onto.get(id_)
            if kind and rec.type != kind:
                continue
            if needle in haystack:
                first = haystack.split(" | ")[0]
                scored.append((0 if first.startswith(needle) else 1, len(haystack), id_))
        scored.sort()
        return {"results": [{"id": i, "type": self.onto.get(i).type, "label": self._label(i, lang)}
                            for _, _, i in scored[:limit]], "total": len(scored)}

    def explain_concept(self, concept_id: str, lang: str = "en") -> dict[str, Any]:
        """What the ontology says about one concept: label, parents, rules that use it and the sources behind it."""
        lang = self._lang(lang)
        cid = concept_id if concept_id.startswith("PO:") else f"PO:{concept_id}"
        if cid not in self.onto:
            raise ValueError(f"unknown concept {concept_id!r}; use search_concepts to find an id")
        rec = self.onto.get(cid)
        out: dict[str, Any] = {"id": cid, "type": rec.type, "label": self._label(cid, lang)}
        definition = getattr(rec, "definition", None)
        if definition:
            out["definition"] = getattr(definition, lang, None) or definition.en
        if rec.type in ("Finding", "DangerSign"):
            out["parents"] = [{"id": p, "label": self._label(p, lang)} for p in sorted(self.onto.ancestors(cid))]
            out["used_by_rules"] = []
            for r in self.onto.by_type("TriageRule"):
                used = set(r.requiresAll) | set(r.requiresAny) | (set(r.requiresAtLeast.of) if r.requiresAtLeast else set())
                if cid in used:
                    out["used_by_rules"].append({"id": r.id, "label": self._label(r.id, lang)})
            out["observability"] = getattr(rec, "observability", None)
            out["hpo"] = [m for m in getattr(rec, "exactMatch", []) + getattr(rec, "closeMatch", [])] or None
        if rec.type == "Classification":
            out["urgency"] = self.onto.urgency_of(cid).value
        if rec.type == "TriageRule":
            out["concludes"] = {"id": rec.concludes, "label": self._label(rec.concludes, lang)}
            out["requires_all"] = [self._label(f, lang) for f in rec.requiresAll]
            out["requires_any"] = [self._label(f, lang) for f in rec.requiresAny]
            if rec.requiresAtLeast:
                out["requires_at_least"] = {"n": rec.requiresAtLeast.n, "of": [self._label(f, lang) for f in rec.requiresAtLeast.of]}
            out["excludes"] = [self._label(f, lang) for f in rec.excludes]
        citations = getattr(rec, "supportedBy", [])
        if citations:
            out["sources"] = [self._source(c.source, c.page) for c in citations]
        return out

    def medicine_cautions(self, medication: str, age_days: Optional[int] = None, age_months: Optional[float] = None,
                          age_years: Optional[float] = None, findings: Optional[list[str]] = None,
                          lang: str = "en") -> dict[str, Any]:
        """Why a medicine should NOT be given at home to this child (age limits, conditions to avoid).
        PedOnto records cautions only. It never gives doses."""
        lang = self._lang(lang)
        age = _age_days(age_days, age_months, age_years)
        if age is None:
            return {"status": "needs_age", "disclaimer": DISCLAIMER}
        match = self.matcher.match(medication or "")
        meds = sorted(c for c in match.statuses() if c in self.onto and self.onto.get(c).type == "Medication")
        if not meds:
            return {"status": "unknown_medication", "detail": "PedOnto has no caution record for this name. "
                    "That does not mean it is safe: ask a pharmacist or doctor.", "disclaimer": DISCLAIMER}
        present: list[str] = []
        for text in findings or []:
            present += sorted(self.matcher.match(text).concepts(PRESENT))
        results = []
        for med in meds:
            reasons = self.onto.medication_cautions(med, age, present)
            results.append({"medication": {"id": med, "label": self._label(med, lang)}, "do_not_give_at_home": bool(reasons),
                            "reasons": [self._reason(r, lang) for r in reasons],
                            "sources": [self._source(c.source, c.page) for c in getattr(self.onto.get(med), "supportedBy", [])]})
        return {"status": "ok", "age_days": age, "results": results, "disclaimer": DISCLAIMER}

    def _reason(self, reason: str, lang: str) -> str:
        m = re.match(r"avoid with: (PO:\w+)", reason)
        if m:
            return f"avoid with: {self._label(m.group(1), lang)}"
        m = re.match(r"age group: (PO:\w+)", reason)
        if m:
            return f"age group: {self._label(m.group(1), lang)}"
        return reason

    def ontology_info(self) -> dict[str, Any]:
        """Version, fingerprint, size and licence notes of the loaded ontology."""
        return {"name": "PedOnto", "version": self.onto.version, "fingerprint": self.onto.fingerprint(),
                "counts": self.onto.stats(), "languages": list(LANGS),
                "basis": "WHO IMCI (2014 chart booklet logic, 2019 young infant guideline, Pocket Book of Hospital Care for Children)",
                "data_licence": "CC BY-NC-SA 3.0 IGO (non-commercial, share-alike)", "disclaimer": DISCLAIMER}


def load_default() -> PedOntoTools:
    return PedOntoTools()
