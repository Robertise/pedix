"""PedOnto as a NetworkX graph: the in-memory structure the rule engine, the evidence agent and the
ontology explorer walk.

    from ontology import load_ontology
    from ontology.graph import to_networkx, node_link
    G = to_networkx(load_ontology())
    G.nodes["PO:fd_fever"]["label_en"]                  # "fever"
    [(u, v, d["rel"]) for u, v, d in G.out_edges("PO:rule_c_b10_fever_with_stiff_neck", data=True)]

Nodes are the record ids ("PO:fd_fever"); the attributes are `type`, `label_en`, `label_vi` and a
few type-specific ones (`color`, `urgency`, `observability`). Edges carry `rel`:

    subClassOf      Finding -> parent Finding
    requiresAll / requiresAny / excludes / requiresAtLeast
                    TriageRule -> Finding   (`n` on requiresAtLeast edges)
    concludes       TriageRule -> Classification
    inGroup         Classification -> AssessmentGroup
    entryAny        AssessmentGroup -> Finding
    appliesToAge    rule / classification / group / threshold owner -> AgeGroup
    emergencyFor    DangerSign -> AgeGroup
    recommends      Classification -> Action or CareSetting
    hasUrgency      Classification -> UrgencyLevel  (derived: the urgency without a danger sign)
    supportedBy     rule / classification / finding / medication -> EvidenceSource (`page`, `note`)
    avoidWith, contraindicatedFor    Medication -> Finding / AgeGroup

A MultiDiGraph: the same pair can be linked by several relations.
"""

from __future__ import annotations

from typing import Iterable

import networkx as nx

from .loader import Ontology


def to_networkx(onto: Ontology) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph(name="PedOnto", version=onto.version)
    for r in onto.records.values():
        attrs = {"type": r.type}
        label = getattr(r, "label", None)
        if label is not None:
            attrs.update(label_en=label.en, label_vi=label.vi)
        elif r.type == "TriageRule" and r.description:
            attrs.update(label_en=r.description.en, label_vi=r.description.vi)
        elif r.type == "EvidenceSource":
            attrs.update(label_en=r.title, label_vi=r.title)
        for key in ("color", "observability", "isDefault", "generalDangerSign", "scheme", "min_days", "max_days", "value", "rank"):
            if hasattr(r, key):
                attrs[key] = getattr(r, key)
        G.add_node(r.id, **attrs)

    def edge(u: str, v: str, rel: str, **kw) -> None:
        G.add_edge(u, v, rel=rel, **kw)

    for r in onto.records.values():
        if r.type in ("Finding", "DangerSign"):
            for p in r.subClassOf:
                edge(r.id, p, "subClassOf")
            for a in getattr(r, "emergencyFor", []):
                edge(r.id, a, "emergencyFor")
            for t in r.thresholds:
                for a in t.appliesToAge:
                    edge(r.id, a, "thresholdAge", measure=t.measure)
            _support(edge, r)
        elif r.type == "Classification":
            if r.group:
                edge(r.id, r.group, "inGroup")
            for a in r.appliesToAge:
                edge(r.id, a, "appliesToAge")
            for x in r.recommends:
                edge(r.id, x, "recommends")
            edge(r.id, onto.urgency_of(r.id, False).id, "hasUrgency")
            _support(edge, r)
        elif r.type == "TriageRule":
            for a in r.appliesToAge:
                edge(r.id, a, "appliesToAge")
            for rel in ("requiresAll", "requiresAny", "excludes"):
                for f in getattr(r, rel):
                    edge(r.id, f, rel)
            if r.requiresAtLeast:
                for f in r.requiresAtLeast.of:
                    edge(r.id, f, "requiresAtLeast", n=r.requiresAtLeast.n)
            edge(r.id, r.concludes, "concludes")
            _support(edge, r)
        elif r.type == "AssessmentGroup":
            for a in r.appliesToAge:
                edge(r.id, a, "appliesToAge")
            for f in r.entryAny:
                edge(r.id, f, "entryAny")
        elif r.type == "Medication":
            for a in r.contraindicatedFor:
                edge(r.id, a, "contraindicatedFor")
            for f in r.avoidWith:
                edge(r.id, f, "avoidWith")
            _support(edge, r)
    return G


def _support(edge, r) -> None:
    for c in r.supportedBy:
        edge(r.id, c.source, "supportedBy", page=c.page, note=c.note)


def node_link(G: nx.MultiDiGraph) -> dict:
    """JSON-ready node-link form for the ontology explorer (sorted, so the file is stable)."""
    nodes = [{"id": n, **{k: v for k, v in sorted(d.items())}} for n, d in sorted(G.nodes(data=True))]
    links = [{"source": u, "target": v, **{k: val for k, val in sorted(d.items()) if val is not None}}
             for u, v, d in sorted(G.edges(data=True), key=lambda e: (e[0], e[1], e[2]["rel"], str(e[2].get("page")), str(e[2].get("note"))))]
    return {"directed": True, "multigraph": True, "graph": {"name": G.graph["name"], "version": G.graph["version"]},
            "nodes": nodes, "links": links}


# --- small queries the product uses (kept here so the explorer and the engine agree) --------------

def descendants(G: nx.MultiDiGraph, finding_id: str) -> set[str]:
    """Findings that are a kind of `finding_id` (reverse subClassOf, transitive)."""
    sub = _view(G, "subClassOf")
    return nx.ancestors(sub, finding_id)


def rules_using(G: nx.MultiDiGraph, finding_id: str, rels: Iterable[str] = ("requiresAll", "requiresAny", "requiresAtLeast")) -> list[str]:
    """Rules that name this finding, or one of its parents (a parent in a rule is met by this child)."""
    names = {finding_id} | nx.descendants(_view(G, "subClassOf"), finding_id)
    return sorted({u for u, v, d in G.in_edges(list(names), data=True) if d["rel"] in set(rels)})


def conclusion_path(G: nx.MultiDiGraph, rule_id: str) -> list[str]:
    """rule -> classification -> group, the chain the reasoning trace shows."""
    out = [rule_id]
    for _, cls, d in G.out_edges(rule_id, data=True):
        if d["rel"] == "concludes":
            out.append(cls)
            out += [g for _, g, e in G.out_edges(cls, data=True) if e["rel"] == "inGroup"]
    return out


def _view(G: nx.MultiDiGraph, rel: str) -> nx.DiGraph:
    D = nx.DiGraph()
    D.add_nodes_from(G.nodes)
    D.add_edges_from((u, v) for u, v, d in G.edges(data=True) if d["rel"] == rel)
    return D
