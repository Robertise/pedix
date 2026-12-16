"""Validate the PedOnto graph against `shapes.ttl` (SHACL).

    python -m ontology.shacl            # exit 0 when the graph conforms, 1 with a readable report

    from ontology.shacl import validate
    conforms, problems = validate(graph)    # problems: list of (focus node, message)
"""

from __future__ import annotations

import sys
from pathlib import Path

from rdflib import Graph, Namespace
from rdflib.namespace import RDF

SHAPES_FILE = Path(__file__).resolve().parent / "shapes.ttl"
SH = Namespace("http://www.w3.org/ns/shacl#")


def load_shapes() -> Graph:
    return Graph().parse(SHAPES_FILE, format="turtle")


def validate(data: Graph, shapes: Graph | None = None) -> tuple[bool, list[tuple[str, str]]]:
    from pyshacl import validate as shacl_validate

    conforms, report, _ = shacl_validate(data, shacl_graph=shapes or load_shapes(), inference="none",
                                         advanced=True, allow_warnings=False)
    problems = []
    for result in report.subjects(RDF.type, SH.ValidationResult):
        focus = next(report.objects(result, SH.focusNode), None)
        message = next(report.objects(result, SH.resultMessage), None)
        problems.append((str(focus), str(message)))
    return bool(conforms), sorted(problems)


def main() -> int:
    from . import load_ontology
    from .rdf import to_graph

    ok, problems = validate(to_graph(load_ontology()))
    if ok:
        print("PedOnto conforms to shapes.ttl")
        return 0
    for focus, message in problems:
        print(f"{focus}: {message}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
