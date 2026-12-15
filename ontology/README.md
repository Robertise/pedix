# PedOnto: Pediatric Triage Ontology

Clinical knowledge for Pedix 2.0, written as reviewable YAML in `src/` and loaded by `ontology.load_ontology()`.

```python
from ontology import load_ontology
onto = load_ontology()                 # validates schema + cross references, raises OntologyError with ALL problems
onto.urgency_for("pink", general_danger_sign=True).value   # "emergency"
onto.age_groups_for(45)                # Pedix group and IMCI band containing day 45
onto.version, onto.fingerprint()       # recorded with every answer
```

## Files
| File | Content |
|---|---|
| `schema.py` | Pydantic models: one class per record type (AgeGroup, UrgencyLevel, Finding, DangerSign, Classification, TriageRule, ...) |
| `loader.py` | Reads `src/*.yaml`, checks references, subClassOf cycles and the core vocabulary |
| `src/meta.yaml` | Name, semver `version`, `schema_version` |
| `src/core.yaml` | Age windows, urgency levels, care settings, actions, IMCI colour to urgency mapping |
| `src/sources.yaml` | Evidence sources cited by records (WHO 2019 young infant, IMCI 2014, Pocket Book 2013, Pedix decisions) |
| `src/danger_signs.yaml` | Danger signs (emergency set of decision D1) and the findings that take over every Stage 0 keyword |
| `coverage.py` | `python -m ontology.coverage --write`: maps each Stage 0 keyword to its concept and flags behaviour changes |
| `reports/stage0_coverage.md` | Generated coverage report (a test fails when it is out of date) |

Every record needs `id` (`PO:snake_case`) and `type`. Findings carry `observability`:
`reported` (a parent can say it), `guided` (a parent can check it with instructions) or `clinician`
(never asked). A `DangerSign` lists in `emergencyFor` the IMCI bands where it alone means emergency.
Labels need both `en` and `vi`; Vietnamese
aliases should include no-diacritics variants ("sot" for "sốt").

## YAML pitfall
In a one-line `{en: ..., vi: ...}` mapping a comma ends the value. Quote any label that contains one:
`label: {en: "Offer fluids often, in small amounts", vi: "..."}`. The loader reports the mistake, but quoting avoids it.

## Licensing of clinical sources
WHO IMCI charts are "All rights reserved": we encode the clinical logic and cite pages, we never copy text.
See `NOTICE.md` (added with the HPO/ICD-11 mappings) for attributions.
