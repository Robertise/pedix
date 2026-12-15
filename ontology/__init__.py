"""PedOnto: the Pediatric Triage Ontology behind Pedix 2.0 (source of truth: ontology/src/*.yaml)."""

from .loader import Ontology, OntologyError, load_ontology
from .schema import SCHEMA_VERSION

__all__ = ["Ontology", "OntologyError", "load_ontology", "SCHEMA_VERSION"]
