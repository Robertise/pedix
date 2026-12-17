"""PedOnto as RDF: an OWL vocabulary plus the records as SKOS concepts.

    from ontology import load_ontology
    from ontology.rdf import to_graph
    g = to_graph(load_ontology())          # rdflib.Graph, deterministic

Model (why it looks like this):
  * The vocabulary is OWL: one class per record kind (po:Finding, po:DangerSign, po:Classification,
    po:TriageRule, ...) and object / datatype properties with domain and range.
  * Every record is an individual of its class AND a skos:Concept, so standard SKOS tools read the
    labels, synonyms, definitions and hierarchy (skos:broader = subClassOf between findings) and
    the HPO links (skos:exactMatch, skos:closeMatch).
  * Findings are individuals, not OWL classes: the rule engine does not need DL reasoning, and
    SPARQL property paths (skos:broader+) answer "is this a kind of fever?" without a reasoner.
  * Citations, thresholds and "at least n of" conditions are named nodes with deterministic IRIs
    (no blank nodes), so building twice gives the same graph and a diff is meaningful.
  * Two properties are derived, not stored in YAML: po:urgencyWithoutDangerSign and
    po:urgencyWithDangerSign of a Classification (the explicit hasUrgency or the colour mapping).

The namespace is a placeholder (example.org is reserved by IANA). Replace NS when PedOnto gets a
stable address; ids keep their local names, so only the prefix changes.
"""

from __future__ import annotations

from typing import Iterable

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

from . import schema
from .loader import Ontology

NS = Namespace("https://example.org/pedonto/")
HPO = Namespace("http://purl.obolibrary.org/obo/HP_")

RECORD_CLASSES = ("Finding", "DangerSign", "Classification", "TriageRule", "AssessmentGroup", "AgeGroup",
                  "UrgencyLevel", "CareSetting", "Action", "ColorMapping", "Medication", "EvidenceSource")
HELPER_CLASSES = ("Citation", "Threshold", "AtLeast")
# Records that carry labels and take part in the SKOS concept scheme
SKOS_TYPES = ("Finding", "DangerSign", "Classification", "AssessmentGroup", "AgeGroup", "UrgencyLevel",
              "CareSetting", "Action", "Medication")

# (property, kind, domain, range): the OWL vocabulary. Range None = datatype given in `kind`.
OBJECT_PROPERTIES = {
    "appliesToAge": (("Classification", "TriageRule", "AssessmentGroup"), "AgeGroup"),
    "entryAny": (("AssessmentGroup",), "Finding"),
    "group": (("Classification",), "AssessmentGroup"),
    "hasUrgency": (("Classification",), "UrgencyLevel"),
    "urgencyWithoutDangerSign": (("Classification",), "UrgencyLevel"),
    "urgencyWithDangerSign": (("Classification",), "UrgencyLevel"),
    "recommends": (("Classification",), ("CareSetting", "Action")),
    "concludes": (("TriageRule",), "Classification"),
    "requiresAll": (("TriageRule",), "Finding"),
    "requiresAny": (("TriageRule",), "Finding"),
    "excludes": (("TriageRule",), "Finding"),
    "requiresAtLeast": (("TriageRule",), "AtLeast"),
    "of": (("AtLeast",), "Finding"),
    "supportedBy": (("Finding", "Classification", "TriageRule", "Medication"), "Citation"),
    "source": (("Citation",), "EvidenceSource"),
    "threshold": (("Finding",), "Threshold"),
    "emergencyFor": (("DangerSign",), "AgeGroup"),
    "contraindicatedFor": (("Medication",), "AgeGroup"),
    "avoidWith": (("Medication",), "Finding"),
    "urgency": (("ColorMapping",), "UrgencyLevel"),
}
DATA_PROPERTIES = {
    "observability": XSD.string, "generalDangerSign": XSD.boolean, "legacyFlag": XSD.string,
    "color": XSD.string, "isDefault": XSD.boolean, "icd11Code": XSD.string,
    "n": XSD.integer, "page": XSD.string, "note": XSD.string,
    "measure": XSD.string, "unit": XSD.string, "gte": XSD.decimal, "gt": XSD.decimal, "lte": XSD.decimal, "lt": XSD.decimal,
    "scheme": XSD.string, "minDays": XSD.integer, "maxDays": XSD.integer, "pedixGroup": XSD.string,
    "value": XSD.string, "rank": XSD.integer, "requiresGeneralDangerSign": XSD.boolean,
    "minAgeDays": XSD.integer, "openfdaName": XSD.string,
    "usage": XSD.string, "ruleVersion": XSD.string,
}

# Every pydantic field of every record kind and where it goes; a test fails when the schema grows a
# field this module does not know, so the RDF can never silently drop information.
HANDLED_FIELDS = {
    "id", "type", "label", "alt", "hidden", "definition", "subClassOf", "observability", "thresholds", "exactMatch",
    "closeMatch", "supportedBy", "legacyFlags", "generalDangerSign", "emergencyFor", "appliesToAge", "entryAny",
    "color", "group", "isDefault", "hasUrgency", "recommends", "contraindicatedFor", "minAgeDays", "avoidWith",
    "openfdaName", "title", "publisher", "year", "url", "license", "usage", "description", "requiresAll",
    "requiresAny", "requiresAtLeast", "excludes", "concludes", "version", "scheme", "min_days", "max_days",
    "pedixGroup", "value", "rank", "requiresGeneralDangerSign", "urgency", "note",
    # helper models: Label / Alt (en, vi), Citation (source, page, note), Threshold, AtLeast
    "en", "vi", "source", "page", "measure", "unit", "gte", "gt", "lte", "lt", "n", "of",
}


def iri(po_id: str) -> URIRef:
    assert po_id.startswith("PO:"), po_id
    return NS[po_id[3:]]


def _lit(value, datatype=None) -> Literal:
    return Literal(value, datatype=datatype) if datatype is not None else Literal(value)


def to_graph(onto: Ontology) -> Graph:
    g = Graph()
    g.bind("po", NS)
    g.bind("skos", SKOS)
    g.bind("owl", OWL)
    g.bind("dcterms", DCTERMS)
    g.bind("hp", HPO)
    _vocabulary(g, onto)
    scheme = NS["PedOnto"]
    g.add((scheme, RDF.type, SKOS.ConceptScheme))
    g.add((scheme, DCTERMS.title, Literal("PedOnto: Pediatric Triage Ontology for Pedix", lang="en")))
    g.add((scheme, DCTERMS.hasVersion, Literal(onto.version)))
    g.add((scheme, NS["schemaVersion"], Literal(schema.SCHEMA_VERSION)))
    for rec in onto.records.values():
        _record(g, onto, rec, scheme)
    return g


def _vocabulary(g: Graph, onto: Ontology) -> None:
    ont = URIRef(str(NS).rstrip("/"))
    g.add((ont, RDF.type, OWL.Ontology))
    g.add((ont, DCTERMS.title, Literal("PedOnto vocabulary", lang="en")))
    for name in RECORD_CLASSES + HELPER_CLASSES:
        g.add((NS[name], RDF.type, OWL.Class))
        g.add((NS[name], RDFS.label, Literal(name)))
    g.add((NS["DangerSign"], RDFS.subClassOf, NS["Finding"]))
    for name, (domains, rng) in OBJECT_PROPERTIES.items():
        p = NS[name]
        g.add((p, RDF.type, OWL.ObjectProperty))
        g.add((p, RDFS.domain, _either(g, f"{name}__domain", domains)))
        g.add((p, RDFS.range, _either(g, f"{name}__range", rng) if isinstance(rng, tuple) else NS[rng]))
    for name, dt in DATA_PROPERTIES.items():
        p = NS[name]
        g.add((p, RDF.type, OWL.DatatypeProperty))
        g.add((p, RDFS.range, dt))


def _either(g: Graph, name: str, classes: tuple) -> URIRef:
    """One class, or a named union class of several (several rdfs:domain values would mean 'all of them')."""
    if len(classes) == 1:
        return NS[classes[0]]
    union = NS[name]
    g.add((union, RDF.type, OWL.Class))
    head = BNode()
    Collection(g, head, [NS[c] for c in classes])
    g.add((union, OWL.unionOf, head))
    return union


def _label_triples(g: Graph, node: URIRef, rec) -> None:
    for lang in ("en", "vi"):
        g.add((node, SKOS.prefLabel, Literal(getattr(rec.label, lang), lang=lang)))
        for alt in getattr(rec.alt, lang):
            g.add((node, SKOS.altLabel, Literal(alt, lang=lang)))
        for term in getattr(getattr(rec, "hidden", None), lang, ()):
            g.add((node, SKOS.hiddenLabel, Literal(term, lang=lang)))     # search-only (T2.4a)
        if rec.definition is not None:
            g.add((node, SKOS.definition, Literal(getattr(rec.definition, lang), lang=lang)))


def _record(g: Graph, onto: Ontology, rec, scheme: URIRef) -> None:
    node = iri(rec.id)
    g.add((node, RDF.type, NS[rec.type]))
    if rec.type == "DangerSign":
        g.add((node, RDF.type, NS["Finding"]))
    if rec.type in SKOS_TYPES:
        g.add((node, RDF.type, SKOS.Concept))
        g.add((node, SKOS.inScheme, scheme))
        _label_triples(g, node, rec)
    if rec.type in ("Finding", "DangerSign"):
        _finding(g, node, rec)
    elif rec.type == "Classification":
        _classification(g, onto, node, rec)
    elif rec.type == "TriageRule":
        _rule(g, node, rec)
    elif rec.type == "AssessmentGroup":
        for a in rec.appliesToAge:
            g.add((node, NS["appliesToAge"], iri(a)))
        for f in rec.entryAny:
            g.add((node, NS["entryAny"], iri(f)))
    elif rec.type == "AgeGroup":
        g.add((node, NS["scheme"], _lit(rec.scheme)))
        g.add((node, NS["minDays"], _lit(rec.min_days, XSD.integer)))
        g.add((node, NS["maxDays"], _lit(rec.max_days, XSD.integer)))
        if rec.pedixGroup:
            g.add((node, NS["pedixGroup"], _lit(rec.pedixGroup)))
    elif rec.type == "UrgencyLevel":
        g.add((node, NS["value"], _lit(rec.value)))
        g.add((node, NS["rank"], _lit(rec.rank, XSD.integer)))
    elif rec.type == "ColorMapping":
        g.add((node, NS["color"], _lit(rec.color)))
        if rec.requiresGeneralDangerSign is not None:
            g.add((node, NS["requiresGeneralDangerSign"], _lit(rec.requiresGeneralDangerSign, XSD.boolean)))
        g.add((node, NS["urgency"], iri(rec.urgency)))
        if rec.note:
            for lang in ("en", "vi"):
                g.add((node, RDFS.comment, Literal(getattr(rec.note, lang), lang=lang)))
    elif rec.type == "Medication":
        for a in rec.contraindicatedFor:
            g.add((node, NS["contraindicatedFor"], iri(a)))
        if rec.minAgeDays is not None:
            g.add((node, NS["minAgeDays"], _lit(rec.minAgeDays, XSD.integer)))
        for f in rec.avoidWith:
            g.add((node, NS["avoidWith"], iri(f)))
        if rec.openfdaName:
            g.add((node, NS["openfdaName"], _lit(rec.openfdaName)))
        _citations(g, node, rec.supportedBy)
    elif rec.type == "EvidenceSource":
        g.add((node, DCTERMS.title, Literal(rec.title)))
        g.add((node, DCTERMS.publisher, Literal(rec.publisher)))
        if rec.year:
            g.add((node, DCTERMS.issued, Literal(str(rec.year), datatype=XSD.gYear)))
        if rec.url:
            g.add((node, RDFS.seeAlso, URIRef(rec.url)))
        g.add((node, DCTERMS.license, Literal(rec.license)))
        g.add((node, NS["usage"], _lit(rec.usage)))


def _finding(g: Graph, node: URIRef, rec) -> None:
    g.add((node, NS["observability"], _lit(rec.observability)))
    for parent in rec.subClassOf:
        g.add((node, SKOS.broader, iri(parent)))
    for hp in rec.exactMatch:
        g.add((node, SKOS.exactMatch, HPO[hp.split(":")[1]]))
    for hp in rec.closeMatch:
        g.add((node, SKOS.closeMatch, HPO[hp.split(":")[1]]))
    for flag in rec.legacyFlags:
        g.add((node, NS["legacyFlag"], _lit(flag)))
    if rec.type == "DangerSign":
        g.add((node, NS["generalDangerSign"], _lit(rec.generalDangerSign, XSD.boolean)))
        for a in rec.emergencyFor:
            g.add((node, NS["emergencyFor"], iri(a)))
    for i, t in enumerate(rec.thresholds, 1):
        tn = NS[f"{rec.id[3:]}__threshold{i}"]
        g.add((node, NS["threshold"], tn))
        g.add((tn, RDF.type, NS["Threshold"]))
        g.add((tn, NS["measure"], _lit(t.measure)))
        g.add((tn, NS["unit"], _lit(t.unit)))
        for bound in ("gte", "gt", "lte", "lt"):
            if getattr(t, bound) is not None:
                g.add((tn, NS[bound], Literal(str(getattr(t, bound)), datatype=XSD.decimal)))
        for a in t.appliesToAge:
            g.add((tn, NS["appliesToAge"], iri(a)))
        if t.note:
            g.add((tn, NS["note"], _lit(t.note)))
    _citations(g, node, rec.supportedBy)


def _classification(g: Graph, onto: Ontology, node: URIRef, rec) -> None:
    g.add((node, NS["color"], _lit(rec.color)))
    for a in rec.appliesToAge:
        g.add((node, NS["appliesToAge"], iri(a)))
    if rec.group:
        g.add((node, NS["group"], iri(rec.group)))
    g.add((node, NS["isDefault"], _lit(rec.isDefault, XSD.boolean)))
    if rec.hasUrgency:
        g.add((node, NS["hasUrgency"], iri(rec.hasUrgency)))
    g.add((node, NS["urgencyWithoutDangerSign"], iri(onto.urgency_of(rec.id, False).id)))
    g.add((node, NS["urgencyWithDangerSign"], iri(onto.urgency_of(rec.id, True).id)))
    for r in rec.recommends:
        g.add((node, NS["recommends"], iri(r)))
    for code in rec.closeMatch:
        g.add((node, NS["icd11Code"], _lit(code)))
    _citations(g, node, rec.supportedBy)


def _rule(g: Graph, node: URIRef, rec) -> None:
    if rec.description:
        for lang in ("en", "vi"):
            g.add((node, RDFS.comment, Literal(getattr(rec.description, lang), lang=lang)))
    for a in rec.appliesToAge:
        g.add((node, NS["appliesToAge"], iri(a)))
    for prop, ids in (("requiresAll", rec.requiresAll), ("requiresAny", rec.requiresAny), ("excludes", rec.excludes)):
        for f in ids:
            g.add((node, NS[prop], iri(f)))
    if rec.requiresAtLeast:
        an = NS[f"{rec.id[3:]}__atleast"]
        g.add((node, NS["requiresAtLeast"], an))
        g.add((an, RDF.type, NS["AtLeast"]))
        g.add((an, NS["n"], _lit(rec.requiresAtLeast.n, XSD.integer)))
        for f in rec.requiresAtLeast.of:
            g.add((an, NS["of"], iri(f)))
    g.add((node, NS["concludes"], iri(rec.concludes)))
    g.add((node, NS["ruleVersion"], _lit(rec.version)))
    _citations(g, node, rec.supportedBy)


def _citations(g: Graph, node: URIRef, citations: Iterable) -> None:
    for i, c in enumerate(citations, 1):
        cn = URIRef(f"{node}__cite{i}")
        g.add((node, NS["supportedBy"], cn))
        g.add((cn, RDF.type, NS["Citation"]))
        g.add((cn, NS["source"], iri(c.source)))
        if c.page:
            g.add((cn, NS["page"], _lit(c.page)))
        if c.note:
            g.add((cn, NS["note"], _lit(c.note)))


def local_name(uri) -> str:
    """PO id of an IRI in the PedOnto namespace ("PO:fd_fever"), else the IRI as text."""
    s = str(uri)
    return "PO:" + s[len(str(NS)):] if s.startswith(str(NS)) else s
