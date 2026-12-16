"""Graph queries over PedOnto for retrieval and for the reasoning trace (task T2.3).

    from ontology import load_ontology
    from pedonto import Engine, OntologyGraph

    onto = load_ontology()
    og = OntologyGraph(onto)
    og.expand(["PO:fd_fast_breathing"])            # {"PO:fd_fast_breathing": 1.0, "PO:fd_cough_or_difficult_breathing": 0.6, ...}
    og.trace(Engine(onto).assess(400, {"PO:fd_fever": "present"}))   # nodes + links the UI draws

The graph itself is built by `ontology/graph.py`; this class adds the queries the agents call.
It is read-only and deterministic: the same input gives the same output, in a stable order.
"""

from __future__ import annotations

from typing import Iterable, Optional

import networkx as nx

from ontology.graph import conclusion_path, descendants, node_link, rules_using, to_networkx
from ontology.loader import Ontology

from .engine import Assessment

# how strongly a related concept counts when retrieving evidence for a finding
WEIGHTS = {"self": 1.0, "parent": 0.6, "child": 0.6, "rule_partner": 0.4, "classification": 0.5}


class OntologyGraph:
    def __init__(self, onto: Ontology) -> None:
        self.onto = onto
        self.G = to_networkx(onto)

    # -- lookups --------------------------------------------------------------------------------

    def label(self, node: str, lang: str = "en") -> str:
        return self.G.nodes[node].get(f"label_{lang}") or node

    def rules_for(self, finding: str, age_days: Optional[int] = None) -> list[str]:
        """Rules that name the finding (or a parent of it); with `age_days`, only those that apply at that age."""
        rules = rules_using(self.G, finding)
        if age_days is None:
            return rules
        return [r for r in rules if self._in_age(r, age_days)]

    def _in_age(self, node: str, age_days: int) -> bool:
        ages = [v for _u, v, d in self.G.out_edges(node, data=True) if d["rel"] == "appliesToAge"]
        return not ages or any(self.onto.get(a).contains(age_days) for a in ages)

    def sources_for(self, node: str) -> list[tuple[str, Optional[str]]]:
        return sorted({(v, d.get("page")) for _u, v, d in self.G.out_edges(node, data=True) if d["rel"] == "supportedBy"},
                      key=lambda s: (s[0], s[1] or ""))

    def path(self, source: str, target: str) -> list[str]:
        """Shortest chain of concepts joining two nodes, ignoring edge direction and hubs; [] when none."""
        hubs = {n for n, d in self.G.nodes(data=True) if d["type"] in ("AgeGroup", "UrgencyLevel", "EvidenceSource")}
        keep = [n for n in self.G.nodes if n not in hubs or n in (source, target)]
        try:        # age groups, urgency levels and sources join everything, so they would hide the real chain
            return nx.shortest_path(self.G.subgraph(keep).to_undirected(as_view=True), source, target)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    # -- retrieval ------------------------------------------------------------------------------

    def expand(self, concepts: Iterable[str], age_days: Optional[int] = None) -> dict[str, float]:
        """Concepts to retrieve evidence for: the ones found, their parents and children, the findings
        that sit in the same rules, and the classifications those rules conclude. Weights in WEIGHTS;
        the largest weight wins when a concept is reached several ways."""
        out: dict[str, float] = {}

        def add(node: str, kind: str) -> None:
            if node in self.G and WEIGHTS[kind] > out.get(node, 0.0):
                out[node] = WEIGHTS[kind]

        for c in sorted(set(concepts)):
            if c not in self.G or self.G.nodes[c]["type"] not in ("Finding", "DangerSign"):
                continue
            add(c, "self")
            for p in self.onto.ancestors(c):
                add(p, "parent")
            for d in descendants(self.G, c):
                add(d, "child")
            for rule in self.rules_for(c, age_days):
                for _u, f, e in self.G.out_edges(rule, data=True):
                    if e["rel"] in ("requiresAll", "requiresAny", "requiresAtLeast") and f != c:
                        add(f, "rule_partner")
                for _u, cls, e in self.G.out_edges(rule, data=True):
                    if e["rel"] == "concludes":
                        add(cls, "classification")
        return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))

    # -- reasoning trace ------------------------------------------------------------------------

    def trace(self, a: Assessment) -> dict:
        """The part of the graph behind one answer, as node-link JSON for the explorer.

        Findings that matched, the rules that fired, the classifications and groups they reach, the sources,
        and a dashed `would_raise` link from each question's finding to the rules that would fire if it were
        present. Node `role` is one of: finding, rule, classification, group, source, question, sign.
        """
        keep: dict[str, str] = {}
        links: list[dict] = []

        def add_link(u: str, v: str, rel: str, **kw) -> None:
            link = {"source": u, "target": v, "rel": rel, **kw}
            if link not in links:
                links.append(link)

        for fr in a.fired_rules:
            keep[fr.rule] = "rule"
            for f in fr.matched:
                keep.setdefault(f, "finding")
                add_link(f, fr.rule, "matched")
            for node in conclusion_path(self.G, fr.rule)[1:]:
                keep.setdefault(node, "classification" if self.G.nodes[node]["type"] == "Classification" else "group")
            path = conclusion_path(self.G, fr.rule)
            for u, v in zip(path, path[1:]):
                add_link(u, v, "concludes" if self.G.nodes[v]["type"] == "Classification" else "inGroup")
            for src, _page in fr.sources:
                keep.setdefault(src, "source")
                add_link(fr.rule, src, "supportedBy")
        for f in a.emergency_signs:
            keep[f] = "sign"
        for q in a.questions:
            keep.setdefault(q.finding, "question")
            for reason in q.because:
                if reason in self.G and self.G.nodes[reason]["type"] == "TriageRule":
                    keep.setdefault(reason, "rule")
                    add_link(q.finding, reason, "would_raise", raises_to=q.raises_to)
        full = node_link(self.G)
        nodes = [{**n, "role": keep[n["id"]]} for n in full["nodes"] if n["id"] in keep]
        links.sort(key=lambda l: (l["source"], l["target"], l["rel"]))
        return {"urgency": a.urgency, "ontology_version": a.ontology_version, "nodes": nodes, "links": links}

    def explain(self, a: Assessment, lang: str = "en") -> list[str]:
        """One readable line per fired rule: what matched, what it concludes, where it comes from."""
        lines = []
        for fr in a.fired_rules:
            matched = ", ".join(self.label(f, lang) for f in fr.matched) or "-"
            src = ", ".join(f"{s}{' p.' + p if p else ''}" for s, p in fr.sources)
            lines.append(f"{self.label(fr.classification, lang)} -> {fr.urgency} (because: {matched}; source: {src})")
        for f in a.emergency_signs:
            lines.append(f"{self.label(f, lang)} -> emergency (danger sign)")
        return lines
