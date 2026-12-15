# PedOnto: Pediatric Triage Ontology

Clinical knowledge for Pedix 2.0, written as reviewable YAML in `src/` and loaded by `ontology.load_ontology()`.

```python
from ontology import load_ontology
onto = load_ontology()                 # validates schema + cross references, raises OntologyError with ALL problems
onto.urgency_for("pink", general_danger_sign=True).value   # "emergency"
onto.age_groups_for(45)                # Pedix group and IMCI band containing day 45
onto.threshold_for("PO:fd_fast_breathing", 240).met(54)   # True: 54/min at 8 months (cut-off 50)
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
| `src/findings_fever.yaml` | Fever cut-off companions: hypothermia, fever duration, measles signs, dengue warning signs and bleeding |
| `src/findings_respiratory.yaml` | Cough, cough duration, barking cough, fast breathing (cut-off by age), severe chest indrawing, wheeze, nose, SpO2 |
| `src/findings_gi.yaml` | Diarrhoea and its duration, blood in stool, vomiting, abdominal pain, the dehydration signs IMCI counts |
| `coverage.py` | `python -m ontology.coverage --write`: maps each Stage 0 keyword to its concept and flags behaviour changes |
| `reports/stage0_coverage.md` | Generated coverage report (a test fails when it is out of date) |

Every record needs `id` (`PO:snake_case`) and `type`. Findings carry `observability`:
`reported` (a parent can say it), `guided` (a parent can check it with instructions) or `clinician`
(never asked). A `DangerSign` lists in `emergencyFor` the IMCI bands where it alone means emergency.
Labels need both `en` and `vi`. Accent-free spellings ("sot" for "sốt") are not listed: the
matcher compares folded text (see below).

## Cut-offs by age
A measurement finding lists `thresholds`, one per age window (`appliesToAge`, empty = every age).
Measures and their units are fixed in `schema.MEASURES` (temperature in C, respiratory rate per
minute, durations in days...). The loader rejects overlapping windows, so exactly one cut-off
applies to a child: fever is 38.0 C up to 90 days and 37.5 C after (decision Q4); fast breathing
is 60 / 50 / 40 per minute under 2 months / 2-11 months / 12 months-5 years. Sub-bands used only
for cut-offs have `scheme: imci_sub` and must sit inside one IMCI band.

## Synonyms and the matcher
Every synonym (folded: no tone marks, lower case) belongs to exactly one concept (a test checks
it). Everyday words that would fire on healthy children are left out on purpose: "cold", "fussy",
"quấy", "trớ". Short Vietnamese words become other words once tone marks are removed ("nôn" and
"non" as in "sinh non", "ói" and "ơi", "ho" and "họ"), so the matcher (T2.1) must compare with tone
marks when the message has them and fall back to folded text only for messages typed without them.

## YAML pitfall
In a one-line `{en: ..., vi: ...}` mapping a comma ends the value. Quote any label that contains one:
`label: {en: "Offer fluids often, in small amounts", vi: "..."}`. The loader reports the mistake, but quoting avoids it.

## Licensing of clinical sources
WHO IMCI charts are "All rights reserved": we encode the clinical logic and cite pages, we never copy text.
See `NOTICE.md` (added with the HPO/ICD-11 mappings) for attributions.
