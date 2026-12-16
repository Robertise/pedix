"""Build the distributable forms of PedOnto and the competency-question report.

    python -m ontology.build            # write ontology/dist/* and reports/competency_questions.md
    python -m ontology.build --check    # exit 1 when the files in dist/ are out of date (used by a test and CI)

Outputs (all deterministic: building twice gives identical bytes):
    dist/pedonto.ttl          RDF, Turtle (OWL vocabulary + SKOS concepts), the reference form
    dist/pedonto.jsonld       the same graph as JSON-LD with a context (for web tools)
    dist/pedonto.graph.json   NetworkX node-link data for the ontology explorer (F-tasks)
    reports/competency_questions.md   each SPARQL question, its answer and whether it met its expectation
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rdflib import Graph
from rdflib.compare import isomorphic

from . import load_ontology
from .graph import node_link, to_networkx
from .rdf import NS, to_graph

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
REPORT = ROOT / "reports" / "competency_questions.md"

CONTEXT = {
    "po": str(NS),
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "dcterms": "http://purl.org/dc/terms/",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "hp": "http://purl.obolibrary.org/obo/HP_",
}


def turtle(g: Graph) -> str:
    return g.serialize(format="turtle")


def jsonld(g: Graph) -> str:
    """Compact JSON-LD with a stable order: rdflib's own order depends on set iteration."""
    data = json.loads(g.serialize(format="json-ld", context=CONTEXT, indent=None))
    graph = data["@graph"] if isinstance(data, dict) and "@graph" in data else [data]
    graph.sort(key=lambda node: str(node.get("@id", "")))
    for node in graph:
        _sort_lists(node)
    out = {"@context": CONTEXT, "@graph": graph}
    return json.dumps(out, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def _sort_lists(node):
    """Value lists in JSON-LD are unordered sets; sort them so the file is stable."""
    for key, value in list(node.items()):
        if isinstance(value, list):
            node[key] = sorted(value, key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False))


def graph_json(onto) -> str:
    return json.dumps(node_link(to_networkx(onto)), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"


def build_all() -> dict[Path, str]:
    from .competency import report_markdown

    onto = load_ontology()
    g = to_graph(onto)
    return {
        DIST / "pedonto.ttl": turtle(g),
        DIST / "pedonto.jsonld": jsonld(g),
        DIST / "pedonto.graph.json": graph_json(onto),
        REPORT: report_markdown(g, onto),
    }


def stale_files() -> list[Path]:
    """Files whose content differs from a fresh build. Turtle is compared as a graph (isomorphism),
    so a change of rdflib's serialisation order alone does not count as stale."""
    stale = []
    for path, text in build_all().items():
        if not path.exists():
            stale.append(path)
        elif path.suffix == ".ttl":
            old = Graph().parse(path, format="turtle")
            if not isomorphic(old, Graph().parse(data=text, format="turtle")):
                stale.append(path)
        elif path.read_text(encoding="utf-8") != text:
            stale.append(path)
    return stale


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="fail when dist/ and the report are out of date")
    args = ap.parse_args(argv)
    if args.check:
        stale = stale_files()
        for p in stale:
            print("out of date:", p.relative_to(ROOT.parent), file=sys.stderr)
        if stale:
            print("run: python -m ontology.build", file=sys.stderr)
        return 1 if stale else 0
    for path, text in build_all().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT.parent)} ({len(text.encode('utf-8')) / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
