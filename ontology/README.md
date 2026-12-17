# PedOnto: Pediatric Triage Ontology

Clinical knowledge for Pedix 2.0, written as reviewable YAML in `src/` and loaded by `ontology.load_ontology()`.

```python
from ontology import load_ontology
onto = load_ontology()                 # validates schema + cross references, raises OntologyError with ALL problems
onto.urgency_for("pink", general_danger_sign=True).value   # "emergency"
onto.age_groups_for(45)                # Pedix group and IMCI band containing day 45
onto.threshold_for("PO:fd_fast_breathing", 240).met(54)   # True: 54/min at 8 months (cut-off 50)
onto.medication_cautions("PO:med_ibuprofen", 1200, ["PO:fd_black_stool"])  # ["avoid with: PO:fd_bleeding"]
onto.version, onto.fingerprint()       # recorded with every answer
```

## Files
| File | Content |
|---|---|
| `schema.py` | Pydantic models: one class per record type (AgeGroup, UrgencyLevel, Finding, DangerSign, AssessmentGroup, Classification, TriageRule, ...) |
| `loader.py` | Reads `src/*.yaml`, checks references, subClassOf cycles and the core vocabulary |
| `src/meta.yaml` | Name, semver `version`, `schema_version` |
| `src/core.yaml` | Age windows, urgency levels, care settings, actions, IMCI colour to urgency mapping |
| `src/sources.yaml` | Evidence sources cited by records (WHO 2019 young infant, IMCI 2014, Pocket Book 2013, Pedix decisions) |
| `src/danger_signs.yaml` | Danger signs (emergency set of decision D1) and the findings that take over every Stage 0 keyword |
| `src/findings_fever.yaml` | Fever cut-off companions: hypothermia, fever duration, measles signs, dengue warning signs and bleeding |
| `src/findings_respiratory.yaml` | Cough, cough duration, barking cough, fast breathing (cut-off by age), severe chest indrawing, wheeze, nose, SpO2 |
| `src/findings_gi.yaml` | Diarrhoea and its duration, blood in stool, vomiting, abdominal pain, the dehydration signs IMCI counts |
| `src/findings_ent.yaml` | Ear pain and discharge (duration), swelling behind the ear, sore throat, swallowing, voice, neck swelling, choking |
| `src/findings_skin.yaml` | Skin pustules, pallor (palms), and outside IMCI: hives, lip or tongue swelling, chickenpox |
| `src/findings_feeding.yaml` | Young infant feeding problems, spit-up (not vomiting), wasting, oedema of both feet, MUAC |
| `src/findings_newborn.yaml` | Jaundice (first day, palms and soles, prolonged), umbilical infection, weight under 2 kg, preterm |
| `src/findings_injury.yaml` | Injuries, head injury, fractures, burns (major, special areas), poisoning, snake bite, severe pain |
| `src/rules_young_infant.yaml` | WHO 2019 sick young infant rows A1-A14 as groups, classifications and rules, plus the Pedix rules for fever up to 90 days (D2c) and the newborn floor (Q3) |
| `src/rules_child.yaml` | WHO IMCI 2014 sick child rows B1-B24 (logic only), dengue rows C9-C11 from the Pocket Book, and the Pedix floor for ETAT priority signs (Q5), as groups, classifications and rules; Q1, Q2 and Q6 are encoded here |
| `src/rules_outside_imci.yaml` | Four Pedix rules (decision D3) for situations IMCI does not cover: airway threat, corrosive or snake bite, hives, chickenpox |
| `hpo_report.py` | Verifies the HPO ids of `exactMatch` / `closeMatch` against hp.obo and writes `reports/hpo_mappings.md` |
| `NOTICE.md` | Sources, licences and attribution (WHO, HPO, FDA); open decision on the licence of the data |
| `reference.py` | Plain two-valued evaluator that applies the rules; used by tests, superseded in the product by the rule engine (T2.2) |
| `src/medications.yaml` | Medicines parents ask about, with when NOT to give them at home (age, findings); never doses |
| `coverage.py` | `python -m ontology.coverage --write`: maps each Stage 0 keyword to its concept and flags behaviour changes |
| `reports/stage0_coverage.md` | Generated coverage report (a test fails when it is out of date) |
| `rdf.py` | `to_graph(onto)`: the ontology as an RDF graph (OWL vocabulary, records as SKOS concepts) |
| `graph.py` | `to_networkx(onto)`: the ontology as a NetworkX graph for the engine, the Evidence agent and the explorer |
| `build.py` | `python -m ontology.build`: writes `dist/` (Turtle, JSON-LD, graph JSON) and `reports/competency_questions.md`; `--check` fails when they are out of date |
| `shapes.ttl`, `shacl.py` | SHACL shapes and `python -m ontology.shacl`, which validates the RDF graph against them |
| `competency_questions.yaml`, `competency.py` | 32 questions in English with a SPARQL query and the expected answer; `python -m ontology.competency` runs them |
| `checks.py` | Rule conflicts (same conditions, overlapping ages, different conclusions) and gaps in the age groups |
| `review.py`, `reports/rule_review.md` | `python -m ontology.review --write`: every rule in words, grouped like IMCI, with Pedix-only rules marked, for a clinician (a test fails when out of date) |
| `dist/` | Generated forms of the ontology: `pedonto.ttl`, `pedonto.jsonld`, `pedonto.graph.json` (a test fails when they are out of date) |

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
"quấy". "trớ" names normal spit-up (`PO:fd_spitting_up`), never vomiting. Short Vietnamese words become other words once tone marks are removed ("nôn" and
"non" as in "sinh non", "ói" and "ơi", "ho" and "họ"), so the matcher (T2.1) must compare with tone
marks when the message has them and fall back to folded text only for messages typed without them.
More pairs found in T1.5b: "đau họng" (sore throat) and "đau hông" (flank pain), "uống kẽm" (zinc)
and "uống kém" (drinks poorly), "hóc" (choking) and "học", "đẹn" (thrush) and "đen". Such short
words are listed only inside a longer phrase ("bị hóc", "siro kẽm"); a test checks synonyms of
findings and medicines together.

## Search-only clinical terms (`hidden`)
Findings, danger signs and medicines may list `hidden: {en: [...], vi: [...]}`: the words guidelines
and clinicians use ("lethargy", "capillary refill", "hypoxaemia", "chest wall indrawing"). They become
`skos:hiddenLabel` in the RDF (shown to nobody, used for search) and are read only by the
knowledge-base tagger (`pedonto.Matcher.for_documents()`), never by the matcher of parents' messages,
so they cannot change a triage result. Policy (PedOnto 0.9.0, task T2.4a): every term occurs in the
knowledge-base text `ingestion/data/*.md` (apart from listed US/UK spelling variants), means the same
finding rather than a disease, and, like every synonym, belongs to one concept only. SHACL checks the
SKOS rule that a hidden label never repeats a preferred or alternative label of the same concept.

## Rules and classifications
A `TriageRule` says "in this age window, when these findings are present, this `Classification`
holds": every `requiresAll`, one of `requiresAny`, `requiresAtLeast: {n, of}` (two of three
dehydration signs) and none of `excludes`. A finding counts as present when one of its
subclasses is. Classifications belong to an `AssessmentGroup` (one IMCI box: infection,
jaundice, dehydration, feeding). Inside a group the most severe colour that fires wins, and the
green `isDefault` classification applies when none fires and the group was assessed (the
dehydration box only when the baby has diarrhoea). Groups never compete: the child's urgency is
the most urgent result over all groups, the Pedix rules and every danger sign whose
`emergencyFor` covers the age, so a rule can only escalate.

From 2 months (`PO:band_child`) a classification states `hasUrgency` only where it differs from the
colour mapping (pink = urgent, or emergency with a general danger sign; yellow = soon; green =
self_care): the Q1 changes, the ETAT emergencies and Q2. A pink row with no explicit urgency is
therefore an emergency for a child who also has a general danger sign. A few groups have no
"nothing found" default (persistent diarrhoea, blood in the stool, dengue, malnutrition,
anaemia): they are assessed only when a sign is reported.

Classifications of the sick young infant (under 2 months) carry an explicit `hasUrgency`: the
colour mapping asks about a general danger sign, which IMCI defines only from 2 months. The loader
checks that every classification is concluded by a rule (or is a group default), that a rule's age
meets its classification's age, and that no group has two defaults.
```python
from ontology.reference import evaluate
evaluate(onto, age_days=20, present=["PO:ds_lethargic"], measurements={"temperature": 38.5}).urgency  # "emergency"
```

## Medicines
A `Medication` records only reasons not to give it at home: `contraindicatedFor` (AgeGroups),
`minAgeDays` (months = 30 days, years = 365, as the age parser) and `avoidWith` (Findings; a
subclass counts, so black stool triggers "avoid with bleeding"). `onto.medication_cautions()`
returns the reasons; an empty list means no recorded caution, not a recommendation or a dose.
Every medicine cites the WHO Pocket Book or a U.S. FDA safety communication (public domain).

## YAML pitfall
In a one-line `{en: ..., vi: ...}` mapping a comma ends the value. Quote any label that contains one:
`label: {en: "Offer fluids often, in small amounts", vi: "..."}`. The loader reports the mistake, but quoting avoids it.

## Licensing of clinical sources
WHO IMCI charts are "All rights reserved": we encode the clinical logic and cite pages, we never copy text.
See `NOTICE.md` (added with the HPO/ICD-11 mappings) for attributions.

## Standard vocabularies
`Finding.exactMatch` and `closeMatch` hold Human Phenotype Ontology ids (74 of 110 findings and
every danger sign). Only ids are stored; the HPO file is not in the repository. `python -m
ontology.hpo_report --obo hp.obo --write` checks that every id exists and is not obsolete and
rewrites `reports/hpo_mappings.md`, which lists each mapping with the official HPO label and the
release it was checked against. `Classification.closeMatch` (ICD-11) is empty: see `NOTICE.md`.

## Build, validate, ask
```
python -m ontology.build          # rewrite dist/ and reports/competency_questions.md after changing src/*.yaml
python -m ontology.build --check  # exit 1 when they are stale (also run by the test suite)
python -m ontology.shacl          # check the RDF graph against shapes.ttl
python -m ontology.competency     # run the competency questions
```
The YAML in `src/` stays the only source. Three checks stand on top of the pydantic schema: the SHACL shapes
(structure of the RDF), the competency questions (what the ontology must be able to answer, including
questions that must find nothing, such as a rule without a citation) and `checks.py` (rule conflicts, age
gaps). In the RDF every record is an individual of an OWL class and a `skos:Concept`; the hierarchy of
findings is `skos:broader`, so `skos:broader+` in SPARQL finds all kinds of fever without a reasoner. The
namespace `https://example.org/pedonto/` is a placeholder: replace `NS` in `rdf.py` and rebuild when
PedOnto has a stable address.
