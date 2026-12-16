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
| `measure.py` | Temperature, breathing rate, oxygen, weight, feeds a day and how many days a symptom has lasted |

## Rules the matcher follows
- A sentence with tone marks is compared with them ("nôn" vomiting, "non" premature). A sentence without any is compared folded, because many parents type that way.
- Everything ambiguous resolves to "present": a comma ends a negation, "and" and "but" do not carry it, "still" and "vẫn" cancel it, and a danger sign is never cleared by "has stopped" or "hết".
- A question is "unknown" only when it asks whether the symptom exists ("bé có sốt không?"), not when it reports it and asks something else.
- Numbers are only read with a clear context; "3 tháng tuổi" is an age, "sốt 3 ngày" a duration.
- The matcher helps the Intake agent and the rule engine. It never replaces Stage 0: on the labelled eval cases it reaches 35 of 42 emergencies (112 of 174 runs exact before the synonym additions, 122 after). The misses left are phrasings the ontology still has no synonym for ("a 1-minute shaking episode") and words split by other words ("thóp trên đỉnh đầu ... đang phồng lên"). Hedges ("seems", "có vẻ", "dường như") keep a danger sign present but make any other finding unknown.
