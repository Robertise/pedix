# pedonto: the runtime side of PedOnto

`ontology/` holds the data (YAML, RDF, rules). `pedonto/` is the code the agents and the rule engine call.

```python
from pedonto import match
r = match("Bé 8 tháng tuổi sốt 39 độ, không co giật, thở 62 lần/phút")
r.statuses()       # {"PO:fd_fever": "present", "PO:ds_convulsions": "absent", ...}
r.measurements     # {"temperature": 39.0, "respiratory_rate": 62.0}
r.age_days         # 240
```

| File | What it does |
|---|---|
| `matcher.py` | Text to concepts with a status (present, absent, unknown); whole words, longest phrase first, tone marks respected |
| `lexicon.py` | The cue words as data: negation, uncertainty, resolution, words that stop a negation |
| `engine.py` | Rule engine: finding statuses and measurements in, urgency, fired rules with sources, next questions out |
| `graph.py` | Graph queries: `expand` (concepts to retrieve evidence for), `trace` (nodes and links behind one answer), `explain`, `path` |
| `measure.py` | Temperature, breathing rate, oxygen, weight, feeds a day and how many days a symptom has lasted |

## Two matchers: parents and documents
`Matcher.default()` reads what parents type and knows labels and synonyms (`alt`) only.
`Matcher.for_documents()` also knows the search-only clinical terms (`hidden`, skos:hiddenLabel) such as
"lethargy", "chest wall indrawing" or "hypoxaemia"; the knowledge-base tagger (T2.4) uses it. Hidden terms
therefore never change a triage result, and a test checks that the parent matcher cannot see them.

## Rules the matcher follows
- A sentence with tone marks is compared with them ("nôn" vomiting, "non" premature). A sentence without any is compared folded, because many parents type that way.
- Everything ambiguous resolves to "present": a comma ends a negation, "and" and "but" do not carry it, "still" and "vẫn" cancel it, and a danger sign is never cleared by "has stopped" or "hết".
- A question is "unknown" only when it asks whether the symptom exists ("bé có sốt không?"), not when it reports it and asks something else.
- Numbers are only read with a clear context; "3 tháng tuổi" is an age, "sốt 3 ngày" a duration.
- The matcher helps the Intake agent and the rule engine. It never replaces Stage 0: on the labelled eval cases it reaches 35 of 42 emergencies (112 of 174 runs exact before the synonym additions, 122 after). The misses left are phrasings the ontology still has no synonym for ("a 1-minute shaking episode") and words split by other words ("thóp trên đỉnh đầu ... đang phồng lên"). Hedges ("seems", "có vẻ", "dường như") keep a danger sign present but make any other finding unknown.

## The rule engine

```python
from ontology import load_ontology
from pedonto import Engine
engine = Engine(load_ontology())
a = engine.assess_text("Bé 14 tháng sốt 39 độ, ho")        # or engine.assess(age_days, statuses, measurements)
a.urgency          # what is certain from what is known (a floor: more answers can only raise it)
a.fired_rules      # rule, classification, urgency, matched findings, sources
a.questions        # unknown findings that would raise the urgency, most useful first
a.conflicts        # the message and a measurement disagree: the parent is asked again
```

- Every finding is present, absent or unknown. A rule is true, false or unknown; only a rule that is true for sure fires.
- A measurement beats the word: "sốt" with 37.8 at 65 days (cut-off 38.0) makes `fd_fever` unknown and lists a conflict.
- `urgency_if_unmentioned_absent` is the answer if every finding not mentioned were absent (the reference evaluator's view). The agents may show it only after asking.
- Combining with other agents: use `most_urgent(onto, rules_urgency, agent_urgency)`. An agent can raise the rules' answer and never lower it.
- Tests: differential against `ontology/reference.py` on 800 random inputs, a finding turning present never lowers the urgency, the urgency is a floor for every way the unknowns could turn out, every question really raises it.
- On the 174 labelled runs (matcher plus engine): 124 exact, 47 below the label, 3 above, 35 of 42 emergencies. 30 of the 47 are runs where nothing in the message reaches any rule (the answer is `None`, not a wrong answer).
