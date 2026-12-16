# PedOnto: sources, licences and attribution

PedOnto is the pediatric triage ontology of Pedix (`ontology/src/*.yaml`). It records clinical
logic and mappings; it does not copy the text of the documents it cites. This file lists what each
source allows and how PedOnto uses it. It is a working note, not legal advice; the licence of the
PedOnto data files is an open decision (see the last section).

| Source | Licence | How PedOnto uses it |
|---|---|---|
| WHO, *Management of the sick young infant aged up to 2 months, IMCI chart booklet* (2019) | CC BY-NC-SA 3.0 IGO | Rules and thresholds for babies under 2 months (`rules_young_infant.yaml`), paraphrased, with page citations |
| WHO, *Integrated Management of Childhood Illness: chart booklet* (March 2014) | All rights reserved | **Logic only**: signs, cut-offs and classifications are encoded in Pedix's own words (`rules_child.yaml`); no text or tables are copied |
| WHO, *Pocket Book of Hospital Care for Children*, 2nd ed. (2013) | CC BY-NC-SA 3.0 IGO | ETAT emergency and priority signs, dengue, measles, ear; paraphrased with section citations |
| U.S. FDA drug safety communications (codeine 2017, cough and cold medicines, benzocaine 2018) | U.S. Government work, public domain | Only to record when a medicine should not be given at home (`medications.yaml`) |
| Human Phenotype Ontology (HPO), release recorded in `reports/hpo_mappings.md` | HPO licence: free to use with attribution (https://hpo.jax.org) | Findings point to HPO terms by id (`exactMatch`, `closeMatch`); labels are quoted unchanged in the report; the HPO file itself is not in the repository |
| NIH, NINDS page on Reye's syndrome (https://www.ninds.nih.gov/health-information/disorders/reyes-syndrome) | U.S. Government work; public domain unless a page says otherwise (the NINDS policy page could not be fetched to confirm) | Only to record why aspirin is not given to children at home (`medications.yaml`) |
| Pedix decisions D1-D3 and Q1-Q6 | Project documents | Rules marked "Pedix" in the YAML; approved by the project owner |

## Attribution

- Contains material adapted from World Health Organization publications (2013, 2019). WHO does not
  endorse Pedix or its content, and the WHO name and logo are not used to suggest endorsement.
  The adapted material is distributed under CC BY-NC-SA 3.0 IGO terms: attribution, non-commercial,
  share-alike.
- Phenotype terms referenced from the Human Phenotype Ontology: Gargano MA, et al. *The Human
  Phenotype Ontology in 2024: phenotypes around the world.* Nucleic Acids Res. 2024. PedOnto does
  not modify HPO terms; it stores ids and quotes the official labels.
- ICD-11 is not included. Its licence (CC BY-ND 3.0 IGO) forbids derivatives, and the codes could not
  be verified without the WHO ICD API. `Classification.closeMatch` stays empty until they can.

## Regenerating and checking

```
python -m ontology.hpo_report --obo /path/to/hp.obo --write   # verifies every HP id, rewrites reports/hpo_mappings.md
python -m ontology.hpo_report --check                         # report agrees with the YAML (no HPO file needed)
```

## Licence of the PedOnto data (decided 2026-12-16)

Because the 2019 young-infant rows and the Pocket Book content are CC BY-NC-SA 3.0 IGO, the data
files that adapt them (`ontology/src/*.yaml`, `ontology/dist/*`, `ontology/reports/*`) are released
under **CC BY-NC-SA 3.0 IGO** (https://creativecommons.org/licenses/by-nc-sa/3.0/igo/): attribution,
non-commercial, share-alike. The code of Pedix keeps its own licence. This was agreed at gate G1;
it is a working note, not legal advice, so have the wording checked before the repository goes public.
