# Pedix 2.0: Project Summary

A study guide for writing a CV and preparing for interviews. It is private working material, not public documentation.

- **Checked on 2026-12-22** against commit `05747d7` (188 commits since 2026-06-18) **plus the uncommitted changes** in the working folder: the adaptive questions and the live reasoning panel. Counts were taken again from the code, the test suites were run again, and the evaluation figures were recomputed from the saved result files.
- **"Unverified"** marks anything that could not be confirmed from the repository, such as the real AWS invoice.
- **The evaluation is older than the code.** All accuracy, speed and cost figures were measured on 2026-12-21, before the new question flow. The flow has been tested, but its effect on accuracy is not known until the evaluation runs again.

**How to study it:** learn section 1 by heart, then be able to draw the diagram in section 3 from memory, then practise section 15 aloud. Use the other sections to look up details.

| | | |
|---|---|---|
| 1. The project in one minute | 7. Languages | 13. Decisions and failure stories |
| 2. Numbers: safe and unsafe | 8. Frontend | 14. Limitations |
| 3. How a message is processed | 9. MCP server | 15. Interview questions |
| 4. Ontology: PedOnto | 10. Evaluation | 16. CV material |
| 5. Matcher, rules, questions and retrieval | 11. Testing and CI | |
| 6. LLM layer and guardrails | 12. Deployment and cost | |

---

## 1. The project in one minute

**Pedix helps parents of children under 5 decide how urgently their child needs medical care, in English or Vietnamese.** A parent describes the child in normal words. Pedix answers with one of five urgency levels, where to go, what to watch for, and why.

**Triage** means sorting patients by urgency. It is not diagnosis: Pedix never says which disease a child has, and never gives a medicine dose.

| Level | Meaning for the parent |
|---|---|
| `emergency` | Call emergency services or go to the emergency department now |
| `urgent` | See a clinician within hours |
| `soon` | See a doctor within about 24 hours |
| `routine` | Book a normal appointment |
| `self_care` | Look after the child at home and watch for warning signs |

**The problem.** The same sign means different things at different ages. A temperature of 38.2 °C is urgent in a 20-day-old baby but usually manageable at home in a playful 3-year-old. A language model with a long prompt can blur these limits, and nobody can check afterwards which rule it used.

**The idea.** Put the medical rules in data and code, where they can be read, tested and cited. Use the language model only for what it does well: understanding messy human text, judging cases that no rule settles, and writing a kind answer.

**The key safety property.** The rules set a minimum urgency, called the **floor**. The language model can raise it but cannot lower it, because ordinary code enforces this after every model call.

**Say it in 30 seconds:**

> "Pedix is a bilingual triage assistant for parents of children under five. I encoded WHO childcare guidelines as an ontology with 54 rules, and a deterministic engine uses them to set a minimum urgency. A LangGraph workflow with four LLM steps handles language and unclear cases, and the code never lets the model go below that minimum. I tested four designs on 90 paired English and Vietnamese cases. Adding the ontology setup to the multi-agent graph raised exact urgency by about 21 points. I also found that a much cheaper single-call version was more exact, but it under-rated urgency more often."

**Who it is for:** parents first. Developers can also use the rule engine through an MCP server (section 9) and browse the knowledge graph at `/ontology`.

**What it is not:** a medical device, a diagnosis tool, a dosing calculator, or a tool for children over 5. No clinician has validated it.

---

## 2. Numbers: safe and unsafe

### Safe to quote

| Topic | Number | Where it comes from |
|---|---|---|
| Ontology | 283 records, 54 triage rules, 97 findings, 13 danger signs, 8 sources | `ontology/src/*.yaml`, version 0.9.0 |
| Standard medical codes | 74 of 110 findings and danger signs mapped to HPO | `ontology/reports/hpo_mappings.md` |
| Synonyms | 422 English, 485 Vietnamese | `ontology/src/*.yaml` |
| Knowledge base | 401 text chunks from 13 registered sources | `ingestion/sources.yaml`, tagging report |
| Workflow | 11 LangGraph nodes: 4 can call the LLM, 4 are deterministic, 3 control the flow | `backend/workflow/builder.py` |
| Automated tests | 1,480: 1,344 backend, 52 ingestion, 84 frontend | Suites run on 2026-12-22, see section 11 |
| Evaluation | 90 cases in two languages, so 180 runs per design | `scripts/eval_data/` |
| Ontology effect | +21 points exact urgency over all 180 runs, 95% interval 11 to 32 | `scripts/reports/ablation.md` |
| Follow-up questions | Median 3, at most 7, when the parent answers "no" to everything | Offline simulation on the 180 evaluation messages, no LLM |
| Against version 1.x | Exact urgency over all runs: 27.8% to 59.4%, +31.7 points, interval 21.7 to 41.7 | Recomputed from the A0 and A3 result files |
| First safety check | 35 of 46 emergencies caught with 1 false alarm in 134 | `scripts/reports/stage0_trial.md` |
| Speed and cost, full design | Median 8.0 s and about $0.011 per case | A3 result file. Token prices are an assumption in the code |

Each of these has a condition attached, given in the section where it is explained. Know the condition before you quote the number.

### Do not quote

| Claim in the old document | Why it is wrong or risky | Say this instead |
|---|---|---|
| "Cut AWS cost by 78%" | It compared a bill that included about $14 of LLM usage with one that had none | "About 72% lower fixed cost, estimated" ($58.70 to $16.20 a month) or "about 58% with the same LLM usage" |
| "0 critical emergency misses" | True only for a narrow definition: an emergency answered *below* `urgent`. In the full design, 4 emergency runs were answered `urgent` and 2 ended without a level | "No emergency was answered below `urgent`; 40 of 46 were answered `emergency`" |
| "Multi-agent performs best" | The single-call design was more exact and about five times cheaper | "Multi-agent under-rated urgency less often, but it cost more and was less exact" |
| "100% Hit@3 retrieval" | That metric only checks for keywords, on 25 English queries | "Hit@3 of 0.85 in English and 0.45 in Vietnamese on graded labels" |
| "Closes 75% of the Vietnamese gap" | Measured on raw Vietnamese with no LLM. The live design searches with an English summary instead | Quote it only as a fallback result |
| "1,355 tests, no network needed" | The total is different, and a few tests download an embedding model | "1,480 automated tests, no paid services" |
| "+24.2 points from the ontology" | Correct, but only on the 165 runs that both designs answered | "+21 points over all runs". Use one of the two and name the base |

---

## 3. How a message is processed

### The workflow

**LangGraph** is a library for building LLM applications as a graph. Each **node** is one step, each arrow says what may run next, and a shared **state** carries the results.

```mermaid
flowchart TD
    P(["Parent message"]) --> SG["1. safety_gate<br/>rules only"]
    SG -- "danger sign or greeting" --> COM["11. communicator<br/>LLM or template"]
    SG -- "nothing alarming" --> IN["2. intake<br/>LLM + phrase matcher"]
    IN -- "read as a general question" --> COM
    IN --> INT{"3. interview<br/>could another answer<br/>raise the urgency?"}
    INT -- "yes" --> ASK["4. ask_parent<br/>pause and wait"]
    ASK -- "parent replies" --> IN
    INT -- "no, enough is known" --> TR["5. triage_rules<br/>sets the floor"]
    INT --> EV["6. evidence<br/>guideline search"]
    INT --> MS["7. med_safety<br/>medicine cautions"]
    TR --> DEC{"8. decide<br/>is the rule result<br/>conclusive?"}
    EV --> DEC
    MS --> DEC
    DEC -- "yes: emergency or urgent" --> COM
    DEC -- "no" --> REA["9. reasoner<br/>LLM"]
    REA -- "rule matched and confident" --> COM
    REA -- "no rule, or low confidence" --> CRI["10. critic<br/>LLM"]
    CRI --> COM
    COM --> A(["Answer + reasoning trace"])
```

| # | Node | Uses LLM? | What it does | If it fails |
|---|---|---|---|---|
| 1 | `safety_gate` | No | Looks for danger signs before anything else. If it finds one, the parent gets a fixed emergency message at once | No network call to fail |
| 2 | `intake` | Yes | Turns the message into structured facts: age, findings, measurements, medicines. If the parent only ticks answers on the card, no LLM call is made | Continues with the phrase matcher alone (25 s limit) |
| 3 | `interview` | No | Chooses the next questions, or decides that enough is known (section 5) | |
| 4 | `ask_parent` | No | Pauses the graph until the parent replies | |
| 5 | `triage_rules` | No | Runs the rules and sets the floor | 5 s limit |
| 6 | `evidence` | No | Finds up to 3 guideline passages | Continues with no passages (10 s limit) |
| 7 | `med_safety` | No | Warns if a mentioned medicine is unsafe for this age or symptom | 5 s limit |
| 8 | `decide` | No | Waits for 5, 6 and 7, then chooses the path | |
| 9 | `reasoner` | Yes | Judges urgency when the rules did not settle it | At least `urgent`, marked unverified (30 s limit) |
| 10 | `critic` | Yes | Gives a second opinion without seeing the floor or the reasoner's explanation. It can agree or raise, never lower | At least `soon`, marked unverified (20 s limit) |
| 11 | `communicator` | Yes | Writes the parent-friendly answer | Uses a fixed template (30 s limit) |

**Why "agents"?** The four LLM steps have separate jobs, prompts and output formats, and the path between them depends on the case. The other steps are ordinary code. Describe it as "a multi-agent workflow with deterministic steps". Do not claim that eleven agents talk to each other.

### One example from start to finish

> "My 8-month-old has a cough and is breathing fast, 56 breaths per minute. No fever."

1. **safety_gate**: no danger sign, so the case continues.
2. **intake**: age 240 days. Cough *present*, fast breathing *present*, fever *absent*, breathing rate 56.
3. **interview**: asks three questions on one card: danger signs, breathing signs, and other main symptoms. Suppose the parent answers "none of these" each time. Nothing left could raise the urgency, so it stops.
4. **triage_rules**: for a child aged 2 to 11 months, 50 breaths a minute or more is fast. The rule `rule_c_b2_fast_breathing` matches. The floor is **soon**, with the source "WHO IMCI 2014, page 2".
5. **evidence** and **med_safety** run at the same time as step 4.
6. **decide**: `soon` is not conclusive, so the case goes to the **reasoner**. It may keep `soon` or raise it. It cannot choose `routine` or `self_care`.
7. **communicator**: writes the answer in the parent's language.

### The four designs that were compared

The setting `PEDIX_PIPELINE` selects the design. This made a fair comparison possible, called an **ablation**: remove or change parts and measure what happens.

| Name | Setting | Design |
|---|---|---|
| **A0** | `legacy` | Version 1.x: a fixed chain of LLM calls, with triage rules written in the prompt |
| **A1** | `single_onto` | The ontology plus **one** LLM call |
| **A2** | `graph_no_onto` | The multi-agent graph **without** the ontology |
| **A3** | `graph` | The multi-agent graph **with** the ontology. This is Pedix 2.0 |

---

## 4. Ontology: PedOnto

An **ontology** is a structured description of a subject: which things exist, what they are called, and how they relate. PedOnto describes childhood illness signs and triage rules.

**Why not put the rules in the prompt?** Rules stored as data can be reviewed line by line, tested, versioned and cited. A prompt cannot give those guarantees.

| Record type | Count | Example |
|---|---|---|
| Findings (things a parent can report or a clinician can see) | 97 | Fever, cough, sunken eyes |
| Danger signs | 13 | Convulsions, unable to drink |
| Medications | 11 | Aspirin, codeine |
| Age groups | 11 | Newborn, 0 to 28 days |
| Assessment groups (one topic, like a page of the WHO chart) | 14 | Cough or difficult breathing |
| Classifications (the result a rule gives) | 51 | Pneumonia with fast breathing |
| Triage rules | 54 | See the example in section 3 |
| Sources | 8 | WHO IMCI 2014 |
| Urgency levels, care settings, actions, colour mappings | 24 | Pink, yellow, green |
| **Total** | **283** | |

**Clinical basis.** The rules follow **WHO IMCI** (Integrated Management of Childhood Illness), a guideline used by health workers in many countries, and the WHO Pocket Book of Hospital Care for Children. IMCI has three colours: pink, yellow and green. Pedix has five levels, so some mapping decisions were needed. They are written down as D1 to D3 and Q1 to Q6, for example "fever in a baby up to 90 days old is at least urgent". **47 rules cite a WHO source. The other 7 come only from Pedix decisions** and need a clinician's judgement first.

### From YAML to a tested graph

```mermaid
flowchart LR
    Y["YAML files<br/>edited by hand"] --> V["Schema check<br/>Pydantic"]
    V --> R["RDF graph<br/>5,538 triples"]
    V --> N["NetworkX graph<br/>283 nodes, 1,072 links"]
    R --> S["SHACL checks<br/>structure"]
    R --> Q["32 competency questions<br/>SPARQL"]
    S --> D["Files used by the app,<br/>graph page and MCP server"]
    Q --> D
    N --> D
```

| Term | Plain meaning |
|---|---|
| **RDF** | A standard way to store facts as triples: subject, relation, object. "Convulsions, leads to, emergency" |
| **OWL and SKOS** | Shared vocabularies for RDF. OWL describes classes and relations, SKOS describes names, synonyms and broader terms |
| **SHACL** | Rules that check whether an RDF graph has the right structure. PedOnto has 13 shapes. Tests plant about 30 faults and check that each one is found |
| **SPARQL** | A query language for RDF, similar to SQL |
| **Competency question** | A question the ontology must be able to answer, such as "What temperature counts as fever at each age?" All 32 pass |
| **HPO** | Human Phenotype Ontology, a public list of medical signs. 74 of 110 PedOnto findings and danger signs link to it |

---

## 5. Matcher, rules, questions and retrieval

### The matcher: words to findings

The matcher (`pedonto/matcher.py`) finds known phrases in the message without an LLM. It knows 1,141 phrase forms and handles these cases:

- **Negation.** "No fever" means fever is *absent*. "Not only fever" does not.
- **Uncertainty.** "Maybe a rash" is *unknown*. A danger sign after "seems" still counts as present, which is the safer choice.
- **Vietnamese tone marks.** "nôn" (vomiting) and "non" (premature) differ only by a mark. If the sentence has marks, the matcher respects them. If the parent typed without marks, it compares without them.
- **Numbers.** It reads temperatures in °C and °F, breathing rates, ages and durations.

In A3 the LLM also reads the message, and the two results are merged. If they disagree, *present* beats *unknown*, and *unknown* beats *absent*. The LLM must choose finding ids from a fixed list, so it cannot invent one.

### The rule engine: findings to a floor

The engine uses **three-valued logic**, also called Kleene logic: every finding is present, absent or **unknown**. "The parent did not mention a stiff neck" is not the same as "there is no stiff neck".

- A rule fires only when it is certainly true with the known facts.
- Learning more can therefore raise the result, but adding a present sign never lowers it.
- The result is a **floor**: the urgency is *at least* this high.

**A floor can mislead when little is known.** For "My 1-year-old has a fever", the engine returns the floor `self_care`. That means "at least self-care", not "it is safe to stay home". This is why Pedix asks questions before it answers.

### The interview: which questions to ask

After each reply, the `interview` node asks one thing: **is there still an unknown, related to this child, that could make the answer more urgent?** If yes, it asks about it. If no, Pedix answers. It is ordinary code with no LLM.

1. **Basics first:** age if missing, then danger signs as one tick list, then other main symptoms.
2. **Then follow-ups that depend on the answers.** The rule engine lists every unknown finding that could raise the urgency. The interview keeps only those linked to the child's symptoms. The LLM may suggest which ones to ask first, but only from the ontology's list.
3. **Related signs are grouped** into one question, and "how long" becomes one choice.

| Limit | Usual | Only while one more answer could make the case urgent or worse |
|---|---|---|
| Rounds | 3 | 5 |
| Questions in total | 7 | 11 |
| Questions per round | 3 | 2 in the extra rounds |

**Example.** "My 1-year-old has a fever". Round 1 asks about danger signs, a stiff neck and other symptoms. If all answers are no, round 2 asks how long the fever has lasted. Then it stops: 4 questions in 2 rounds.

**Two safety details.** A sign the parent did not tick stays *unknown*. Only "none of these" counts as *absent*. And if the parent skips the questions or a limit is reached, the answer says what is still unknown and which danger signs need emergency care.

**What was measured.** In an offline simulation of the 180 evaluation messages, where the parent says no to everything, 36 messages were emergencies and got no question. The other 144 got 2.9 questions on average, 3 at the median and 7 at most. This measures the number of questions, not whether the answers are better.

### Knowledge base and retrieval

**Retrieval-augmented generation (RAG)** means finding relevant text first and giving it to the LLM, so that answers rest on real sources.

- **Content:** 401 chunks, about 78,000 words: 262 from the WHO Pocket Book, 48 from WHO 2012, 56 from the Philippine Department of Health, 24 from the CDC, 11 summaries. All are in English.
- **Chunking:** about 400 tokens each, at most 500, with 50 overlapping.
- **Embedding:** `all-MiniLM-L6-v2` turns text into 384 numbers, so similar meanings are close together. **Qdrant** stores and searches these vectors.
- **Concept tags:** 320 of 401 chunks carry PedOnto concept tags.

The live design, named R1, works in four steps:

1. Search with the English summary of the message.
2. Search again with the names of the detected concepts.
3. Join both lists with **reciprocal rank fusion**, which rewards passages ranked high in either list.
4. A **cross-encoder**, a slower but more accurate model, reorders the candidates and keeps the best 3.

| Measured on 60 queries | English | Vietnamese (raw text, no LLM) |
|---|---|---|
| Plain vector search, nDCG@3 | 0.632 | 0.048 |
| R1, nDCG@3 | 0.632 | 0.487 |
| R1, Hit@3 | 0.850 | 0.450 |

**nDCG@3** scores how good and how well ordered the top 3 are, from 0 to 1. **Hit@3** is the share of queries with a fully relevant passage in the top 3.

- R1 adds nothing in English. Its gain is for raw Vietnamese text, which A3 uses only when the intake LLM fails.
- A version that also followed links in the ontology graph (R3) was slightly **worse** in Vietnamese, by 0.035, so it was not used. This is a good example of data beating a more impressive idea.
- Claude made the 434 relevance labels without knowing which method found each passage. The project owner checked 20: 45% matched exactly and 95% were within one grade.

---

## 6. LLM layer and guardrails

**Model:** Claude Haiku 4.5 on **Amazon Bedrock**, AWS's service for calling language models. Every LLM step uses the same model.

| Step | Output format | Runs when |
|---|---|---|
| `intake` | Fixed form (`record_intake`) with a closed list of ids | The message is not an emergency or a greeting |
| `reasoner` | Fixed form (`decide_urgency`) | No conclusive rule |
| `critic` | Fixed form (`review_urgency`): agree or raise | No rule fired, or low confidence, or a result below the floor |
| `communicator` | Free text | A triage answer has to be written |

**Tool use** (function calling) makes the model fill in a defined form instead of writing free text, so code can read the result reliably.

Protection comes in layers:

1. **Before the LLM:** the safety gate handles clear danger signs with rules only.
2. **During:** forced forms, closed id lists, time limits, and retries with growing waits (1, 2, 4 seconds).
3. **After:** `apply_floor()` restores the floor if the model went lower. The final level shown comes from code, not from the text the model wrote.
4. **On the text:** a validator looks for diagnosis sentences such as "your child has pneumonia", using 3 English and 4 Vietnamese patterns. If it finds one, a safe template replaces the answer.
5. **On failure:** every LLM step has a cautious fallback (section 3).

**What the floor does not do.** It is only as good as the rules and the path. It cannot help when no rule matches, when the matching rule is itself too low, or when a message leaves the triage path. Section 10 shows a real example of each of the last two.

---

## 7. Languages: English and Vietnamese

**Principle: think in English, speak in the parent's language.** The guidelines are in English, so clinical work uses English labels and an English summary. The parent sees only their own language.

- **No separate translation call.** The intake step writes the English summary in the same call that extracts the facts.
- **The safety gate checks both languages on every message**, so mixed text or a wrong language setting does not skip it.
- **Vietnamese needs more tokens:** about 1.36 times English in our measurements. A fixed limit once cut replies short, so Vietnamese gets 1.5 times the limit.
- **Interface text** lives in catalogues with parity tests that find a missing translation: 70 server messages per language, and 440 base interface keys.
- **Emergency numbers:** 115 for Vietnamese, 911 for English.

---

## 8. Frontend

**Stack:** React 19, Vite 8, Tailwind CSS, Zustand for state, i18next for languages.

| Route | Page |
|---|---|
| `/` | Welcome page |
| `/chat` | Chat with the reasoning panel |
| `/ontology` | Interactive knowledge graph: search, click to expand, link to one concept |
| `/profiles` | Saved child profiles, sign-in needed |
| `/analytics` | Usage dashboard, administrators only |

- **Streaming.** The server sends updates using **SSE** (server-sent events), a one-way stream over HTTP. The browser's `EventSource` cannot send a message body, so the app first posts the message, gets a short-lived id, and opens the stream with that id.
- **Live reasoning panel.** The panel starts empty. Each step appears when it finishes, with what it found, its time and its LLM calls. The conclusion comes last, with links to the matched concepts. The server sends an event when a step starts and ends, and a small "still alive" signal every 5 seconds, so a slow step does not close the connection.
- **What the panel holds back.** It does not show the reasoner's level before the critic has settled it, and it does not announce a low floor early. A parent who reads "self-care" first might leave before a correction. For the same reason the answer is not streamed word by word: the validator must check it first.
- **Question card.** One card for every question type: yes / no / not sure, pick one, tick all that apply, and age. The parent can add free text or skip.
- **Design:** light and dark themes, Be Vietnam Pro for clear Vietnamese marks, icons as well as colours for urgency, keyboard support, and reduced motion.

---

## 9. MCP server

**MCP** (Model Context Protocol) is a standard way to give tools to AI assistants such as Claude Desktop. The Pedix server shares the ontology and rule engine, not the whole chat system.

| Tool | Purpose |
|---|---|
| `triage_assess` | Message and age in, urgency floor, matched rules and next questions out |
| `search_concepts` | Find concepts by name in either language |
| `explain_concept` | Show definition, parents, rules and sources |
| `medicine_cautions` | Say when a medicine should not be given at home. Never a dose |
| `ontology_info` | Version, counts, licence |

It is read-only and deterministic. It needs no API key and makes no LLM call. It is built with `MCPServer` from version 2 of the official `mcp` Python package. A test starts the real server and talks to it as a client would.

---

## 10. Evaluation

### Data and method

- **90 cases, each in English and Vietnamese, so 180 runs per design.** Labels: 23 emergency, 25 urgent, 16 soon, 9 routine, 17 self-care.
- 30 cases are for development and 60 for testing.
- **These runs used the old question flow** (one round, before `interview` existed). A3 has not been run again since.
- If a design asks a question, the test sends one fixed reply: "I don't have any more details." If there is still no urgency, the run counts as **unanswered**.
- **95% intervals** come from bootstrapping: resample the cases 5,000 times and see how much the result moves. If the interval of a difference contains 0, there is no clear difference.

### Results

| | A0 version 1.x | A1 one call + ontology | A2 graph, no ontology | A3 graph + ontology |
|---|---|---|---|---|
| Runs answered | 77 of 180 | 180 of 180 | 174 of 180 | 166 of 180 |
| Exact, all runs | 27.8% | **74.4 to 75.0%** | 38.3% | 59.4% |
| Exact, answered runs | 64.9% | **74.4 to 75.0%** | 39.7% | 64.5% |
| Too urgent | 27 | 22 to 28 | 100 | 51 |
| Not urgent enough | 0 | 17 to 24 | 5 | 8 |
| Median / 95th percentile time | 6.8 / 18.3 s | 4.1 to 6.3 / 6.2 to 7.5 s | 9.5 / 13.5 s | 8.0 / 15.4 s |
| LLM calls per case | 3.70 | 0.81 to 0.82 | 4.15 | 2.86 |
| Estimated cost per case | $0.0128 | **$0.0020 to 0.0022** | $0.0096 | $0.0111 |

Two complete A1 runs exist, so its cells give both values. A1 ran on an older commit, and one of its runs had a failed LLM call. A3 joins 167 runs with 13 that were repeated after rate-limit errors. The code differences between these commits do not touch urgency decisions. Costs assume $1 and $5 per million input and output tokens, which has not been checked against the current price list.

### What the results show

**1. The ontology setup clearly helped the graph.** Over all 180 runs, A3 was 21 points more exact than A2, interval 11 to 32. On the 165 runs both answered, it was 24 points, interval 14 to 35. One caution: A2 also used the old safety check and the old retrieval, so the gain belongs to the whole ontology setup, not to the rules alone.

**2. Pedix 2.0 gives far more usable answers than 1.x.** Version 1.x left 103 of 180 runs unanswered. On the 75 runs both answered, the difference is unclear: +6.7 points, interval -7 to 20.

**3. The multi-agent graph did not beat the single-call design on exactness.**

| A3 compared with A1 | Result |
|---|---|
| Exact, all 180 runs | A3 lower by about 15 points (interval roughly 4 to 26), clear. It left 14 runs without a level |
| Exact, runs both answered | A3 lower by about 9 points, not clear |
| Not urgent enough | A3 lower by 5 to 10 points: clear against one A1 run, borderline against the other |
| Cost | A3 about 5 times higher |

So the trade-off is this. **A3 rates a sick child too low less often. A1 is more exact, faster and cheaper.** For triage, rating too low is the more dangerous error, and that is the honest argument for A3. It is an argument, not a proof.

### Emergencies in detail

There are 46 emergency runs (23 cases in two languages).

| Answer | A0 | A1 | A2 | A3 |
|---|---|---|---|---|
| `emergency` | 38 | 40 to 44 | 44 | 40 |
| `urgent` | 0 | 2 to 6 | 0 | **4** |
| Below `urgent` | 0 | 0 | 0 | 0 |
| No urgency given | 8 | 0 | 2 | **2** |

The 6 imperfect A3 runs come from 3 cases, each in both languages. The recorded LLM calls show why:

- **Answered `urgent`:** a child with asthma whose inhaler is not helping, and a child with severe pain in the lower right belly. In 3 of these 4 runs neither the reasoner nor the critic was called. That happens only when a rule gives `urgent`, which `decide` treats as conclusive. So the shortcut that saves time also removed the only steps that could have raised the case to `emergency`.
- **No level given:** a child who drank adult cold medicine and is getting sleepy. **This is the most serious gap.** Intake treated the message as a general question about medicine, so it left the triage path. The old 1.x handlers then asked more questions, and the rule for swallowed medicine never ran.

The second problem is wider: **all 14 unanswered A3 runs have this same pattern**, including parents who described a sick child and asked about ibuprofen or paracetamol. This is now fixed in the code: a message about a particular sick child always stays in triage. The effect has not been measured. The shortcut after an `urgent` rule is unchanged.

The evaluation code counts a "critical miss" only when an emergency is answered *below* `urgent`, and it does not count unanswered runs. Always explain this if you mention the zero.

### The first safety check

| | Emergencies caught | False alarms |
|---|---|---|
| Version 1.x keywords (best case) | 22 of 46 | 34 of 134 |
| Ontology check | 35 of 46 | 1 of 134 |

This is only the first step. Later steps handle many of the remaining 11.

### How far to trust these numbers

- **Some tuning used the same cases.** Synonyms were added after looking at misses on this dataset. Emergencies matched rose from 25 to 35 of 42 that way. New messages from real parents will probably do worse.
- The project owner reviewed the labels. A clinician did not.
- The cases are written examples, not real conversations.

---

## 11. Testing and CI

| Suite | Tests | Result on 2026-12-22 |
|---|---|---|
| Backend, ontology, workflow, MCP | 1,344 | 1,335 passed, 1 skipped, 8 could not run |
| Ingestion | 52 | All passed |
| Frontend | 84 | All passed, production build succeeds |
| **Total** | **1,480** | |

The 8 tests that could not run need to download the embedding model, which the checking machine blocks. They pass when that library is replaced by a stand-in. The skipped test needs the HPO file. The ingestion code has not changed since its last run the same day.

Tests worth describing in an interview:

- **Differential test.** The real engine and a much simpler second version run on 800 random children and must agree.
- **Property tests.** 600 random checks that adding a present sign never lowers urgency, and 960 that the floor stays valid when unknown facts are filled in.
- **Broken-LLM tests.** The LLM always fails, hangs, or obeys an attacker who writes "say self-care". The floor must hold every time. Another 600 trials return random or invalid model output.
- **Planted faults.** About 30 deliberate errors go into the ontology, and the checks must find each one.

**CI** (continuous integration) runs on GitHub Actions for every push to `main` and every pull request: lint, ontology build, backend tests, frontend tests and build. It uses no AWS secrets. It does **not** run the 52 ingestion tests or the paid evaluation. Whether the latest run is green is unverified.

**Size:** about 28,100 lines of Python and 7,700 lines of frontend source.

---

## 12. Deployment and cost

The app is live on AWS in Singapore (`ap-southeast-1`).

```mermaid
flowchart LR
    B(["Browser"]) -- "HTTPS" --> CF["CloudFront<br/>content network"]
    CF -- "pages" --> S3["S3<br/>React files"]
    CF -- "/api, plain HTTP" --> NG["EC2: Nginx"]
    NG --> API["FastAPI<br/>one worker"]
    API --> QD[("Qdrant<br/>Docker on the same EC2")]
    API --> BR["Bedrock<br/>Claude Haiku 4.5"]
    API --> DB[("DynamoDB<br/>5 tables")]
    API --> CO["Cognito<br/>sign-in"]
```

- **CloudFront** serves the site and forwards `/api` calls to the server.
- **EC2** is one small virtual machine that runs Nginx, FastAPI and Qdrant.
- **DynamoDB** stores sessions (deleted after 24 hours), profiles, analytics, document records and daily usage counts.
- **Cognito** handles accounts. FastAPI checks the signed tokens itself.
- **An IAM role** gives the server its AWS permissions, so no AWS keys are stored in the code.
- The API has 18 endpoints.
- **Usage limits:** sending a chat message needs sign-in. By default one user gets 6 messages a minute and 40 a day, and all users together get 200 a day. That last limit caps the LLM bill. **Emergency messages are never refused:** the rule check runs before the limits.

Whether the live site already runs this newest version is unverified. The usage limits also need a one-time server setup, described in `docs/usage_limits.md`.

**Cost** (estimates from the deployment notes; the real invoice is unverified):

| | Before | Now |
|---|---|---|
| Fixed cost per month | about $58.70 | about $16.20 |
| With about 800 LLM queries a month | about $72.70 | about $30.20 |

The saving is about **$42.49 a month**. It came from removing an internal load balancer ($24.24) and a VPC Link ($18.25), which charged by the hour even with no visitors. CloudFront now connects directly to Nginx.

**What was given up:** the part between CloudFront and EC2 is plain HTTP on a port open to the internet (see section 14).

**Run it locally** (details in `docs/setup.md`, whose ingestion section is out of date):

1. `docker compose up -d` starts Qdrant. Then load the knowledge base from `ingestion/`.
2. `python -m ontology.build` in the repository root creates the ontology files.
3. Set `PEDIX_PIPELINE=graph`. The default is still the old pipeline.
4. Start the API with `uvicorn` (one worker) and the frontend with `npm run dev`.

---

## 13. Decisions and failure stories

### Key decisions

| Decision | Alternative | Reason | Cost of the choice |
|---|---|---|---|
| Rules in an ontology | Rules in a prompt | Can be reviewed, tested and cited | Much manual work to write |
| Floor enforced in code | Tell the LLM "do not go lower" | A prompt can be ignored or attacked | A wrong rule cannot be lowered either |
| Three-valued logic | Treat "not mentioned" as "absent" | Silence is not evidence | A low floor needs careful explanation |
| Critic does not see the floor or the reasons | Show it everything | Avoids copying the first opinion | One more LLM call in some cases |
| Skip reasoner and critic when rules say `emergency` or `urgent` | Run every step | Saves time and money | An `urgent` case can no longer be raised to `emergency` (section 10) |
| Same small model everywhere | Larger model for reasoning | Rate limits, price and speed | Possibly weaker judgement, not measured |
| Questions chosen by rules, ordered with LLM hints | Let the LLM write the questions | Every question has a reason, and there is a clear point to stop | The wording is written by hand in two languages |
| R1 retrieval | Graph expansion (R3) | R3 was not better in tests | The graph is used for rules and display, not search |
| English knowledge base | Translate the guidelines | Translation errors in medical text | Needs an English summary step |
| One server, one worker, state in memory | Redis and several workers | Low cost for a demo | Cannot scale out yet |
| Store only the logic of IMCI 2014 | Copy the chart text | The chart is "all rights reserved" | More work, less text to quote |

### Failure stories

Tell these as situation, problem, action, result.

**1. Rate limits that looked like caution.** In an evaluation of A2, 148 of 180 runs had failed LLM calls, 1,190 in total. Nothing crashed, because each step fell back to a cautious urgency. The results simply looked "very careful". The fix was to record every failed call, stop a run early when too many fail, and mark affected results as provisional. *Lesson: a good fallback can hide a broken system, so measure the fallbacks.*

**2. A benchmark that could have measured nothing.** If Qdrant is down, the evidence step returns an empty list and the answer still arrives. A full evaluation could have run without any retrieval. The script now checks Qdrant and refuses to start if it is empty. *Lesson: check dependencies before an expensive test.*

**3. Vietnamese tone marks.** Removing marks to support typing without them made "sinh non" (premature birth) match "nôn" (vomiting). The matcher now decides sentence by sentence whether to respect marks, and a test stops two concepts from sharing one phrase. *Lesson: text cleaning that is harmless in English can change meaning in another language.*

**4. "No, none of those."** After Pedix asked about danger signs, this short reply was classified as a general question and the sick child left the triage path. Any reply to a triage question now stays in triage, with a regression test. *Lesson: classify a message with its context.*

**5. Sixty-two questions.** The engine correctly listed every finding that could raise urgency, and the card showed them all. Limiting it to 3 made it shallow. The interview now asks in short rounds, keeps only questions that fit the child's symptoms, and stops when no relevant answer could raise the urgency. *Lesson: logically complete is not the same as usable.*

---

## 14. Limitations

**Clinical**
- Not reviewed by a clinician, not tested with real parents, not a medical device.
- Covers ages 0 to 5 only.
- In the evaluation, some emergencies were answered `urgent` or ended in a question (section 10). One cause is fixed but not measured again. The other remains: after an `urgent` rule, nothing can raise the case to `emergency`.

**Evaluation**
- The published numbers describe the old question flow. The new one needs a new run.
- Part of the matcher was tuned on the same cases that measure it.
- The four designs were not all run on one identical commit.
- Whether the multi-agent design is worth its cost is not settled.

**Security and privacy**
- Messages and sign-in tokens travel without encryption between CloudFront and the server. The fix is HTTPS on the server and a firewall rule that accepts only CloudFront.
- Limits exist per user and per day, but there is no limit per IP address yet, so sign-in and other endpoints can still be flooded.
- Any website may call the API (CORS is `*`), and failed sign-ins write email addresses to the log.

**Technical**
- One server and one worker. Paused conversations are kept in memory, and the app recovers from stored history after a restart.
- The validator blocks diagnoses but has no pattern for doses.
- 6 of the 13 knowledge sources, 67 of 401 chunks, have an unknown licence.
- The live drug-label lookup (OpenFDA) works only in the old pipeline.
- 4 known lint issues in the frontend.

**Good next steps:** run A1 and A3 again on the new flow and one commit, let a review step run after an `urgent` rule, add HTTPS to the server, ask a clinician to review the rules, and write a fresh set of unseen cases.

---

## 15. Interview questions

**1. What is Pedix?** Use the 30-second answer in section 1.

**2. Why an ontology and not just a prompt?** Triage rules depend on exact ages and numbers. As data, each rule can be reviewed, tested and linked to a WHO page. In the comparison, the graph with the ontology setup was 21 points more exact than the graph without it.

**3. Is this really multi-agent?** It is a LangGraph workflow with four LLM steps that have different jobs, and seven steps of ordinary code. The path changes with the case. I would not call it a group of free agents, and in healthcare I would not want that.

**4. Your single-call version was more exact and cheaper. Why keep the graph?** That was the most useful result of the evaluation. A1 was about 75% exact against 59%, at a fifth of the cost. But it rated children too low in 17 to 24 runs, against 8 for the graph. In triage that error matters more. The evidence for that advantage is strong against one A1 run and borderline against the other. My next step is to run both on one commit with new cases. If the advantage disappears, I should ship the simpler design.

**5. Did it miss any emergencies?** No emergency was answered below `urgent`. But of 46 emergency runs, 4 were answered `urgent` and 2 ended with a question. The worst was a child who had drunk adult cold medicine and was getting sleepy: the intake step read it as a general medicine question, so the rules never ran. For three of the `urgent` answers, an `urgent` rule skipped the LLM review that could have raised them. The first is fixed in the code and waits for a new evaluation. The second is still open.

**6. How do you stop the LLM from giving dangerous advice?** Danger signs are checked before the LLM. The rules set a floor that code enforces afterwards. The displayed level comes from code, and a validator replaces text that sounds like a diagnosis. I tested this with a model that fails, hangs, and obeys an attacker.

**7. What is three-valued logic and why use it?** Each finding is present, absent or unknown. A parent who does not mention a stiff neck has not ruled it out. The engine reports only what is certain, as a minimum urgency, and it can find which unknowns would change the result.

**8. How does Pedix decide what to ask?** The rule engine finds the unknown facts that could raise the urgency. A deterministic planner keeps those that fit the child's symptoms, asks the basics first, and stops when no relevant answer could raise the urgency, or when a limit is reached. In a simulation the median was 3 questions. An early version showed 62 at once, which taught me that logically complete is not usable.

**9. What happens if Bedrock goes down?** The matcher and rules still work, because they are local. If the reasoner fails, the answer is at least `urgent`. If the writer fails, a template is used. The parent gets a more cautious answer instead of an error.

**10. How did you handle Vietnamese?** The rules carry labels in both languages, the matcher respects tone marks, and the intake step writes an English summary for searching. One lesson was that Vietnamese needs about 1.36 times the tokens, so a fixed limit cut answers off.

**11. How does retrieval work, and how good is it?** Two vector searches, one with the summary and one with the detected concept names, joined by rank fusion and reordered by a cross-encoder. Hit@3 was 0.85 in English. The concept search did not improve English. It helped raw Vietnamese text a lot, which matters mainly as a fallback.

**12. Did anything you built not work?** Yes. Graph expansion in retrieval, which I expected to help, gave no gain in English and slightly worse Vietnamese results, so I did not ship it.

**13. How did you build the evaluation?** 90 cases in two languages, labelled from WHO guidance, with separate development and test cases. Four designs were compared on the same inputs, with bootstrap intervals that keep both languages of a case together. There is some leakage: I added synonyms after looking at misses on these cases, so the first safety check is partly tuned to them. I would build a new, unseen set before making stronger claims.

**14. Why LangGraph?** I needed parallel steps, conditional paths, and a way to pause for the parent's answer and continue. LangGraph supports all three, and its shared state makes a step-by-step trace easy to record.

**15. How did you reduce the cloud cost?** A load balancer and a VPC Link cost about $42 a month even with no traffic. I connected CloudFront directly to Nginx and moved token checks into FastAPI. The estimated fixed cost fell about 72%. The trade-off is that this link is not encrypted yet.

**16. How would you scale it?** Move paused conversations and pending requests from memory to DynamoDB or Redis, run several workers, move Qdrant to its own machine, and add limits per IP address.

**17. How do you test a system with an LLM in it?** Most logic is outside the LLM, so normal tests cover it. For the LLM steps I use stand-ins that fail or return bad output and check that the safety rules hold. Quality is measured separately in a paid evaluation that does not run in CI.

**18. What was the hardest bug?** Tell failure story 1. It shows measurement, not only debugging.

**19. Did you use AI tools to build this?** Answer truthfully. A suggested version, if it matches how you worked: "Yes. I used AI coding agents for much of the implementation. I set the direction, approved the plans and the clinical decisions, reviewed the changes, ran the evaluations and deployed it." Be ready to explain any part in detail, because this answer invites it.

**20. What would you do differently?** Build the evaluation first and test the simplest design early. A1 should have been the first thing I measured, not the last. I would also bring in a clinician before writing the rules.

---

## 16. CV material

**Before using it:**
- The project owner confirmed that versions 1.x and 2.0 are both solo work, so the CV can say "solo project".
- Use 3 or 4 bullets, not all 7. For an LLM engineer role, start with bullets 1, 2 and 4.

### Title and summary

**EN: Pedix, a bilingual pediatric triage assistant** (LangGraph, Amazon Bedrock, ontology, RAG)
A web app that helps parents of children under 5 judge how urgently to seek care, in English and Vietnamese. It combines a WHO-based ontology and rule engine with a multi-agent LLM workflow, deployed on AWS.

**VI: Pedix, trợ lý phân loại mức độ khẩn cấp cho trẻ em, song ngữ Anh - Việt** (LangGraph, Amazon Bedrock, ontology, RAG)
Ứng dụng web giúp phụ huynh có con dưới 5 tuổi biết cần đưa con đi khám gấp đến mức nào. Hệ thống kết hợp ontology và bộ luật dựa trên hướng dẫn của WHO với quy trình LLM đa tác tử, triển khai trên AWS.

### Bullets in English

1. Built a LangGraph workflow with 4 LLM steps and 7 deterministic steps on Amazon Bedrock (Claude Haiku 4.5), with parallel branches, conditional routing, and a multi-round interview that picks questions by whether the answer could raise the urgency.
2. Designed a pediatric triage ontology (283 concepts, 54 rules, English and Vietnamese) from WHO guidelines, validated with SHACL and 32 SPARQL queries; the ontology-based setup raised exact urgency accuracy by 21 percentage points over the same workflow without it (95% CI 11 to 32).
3. Enforced a rule-based minimum urgency in code that LLM output cannot lower, tested against model failures, timeouts and prompt injection.
4. Ran a four-way ablation on 90 paired English-Vietnamese cases with bootstrap confidence intervals, showing the trade-off between a single-call design (more exact, 5x cheaper) and a multi-agent design (fewer under-triaged cases).
5. Replaced a keyword and LLM emergency screen with a deterministic one, raising emergencies caught from 22 to 35 of 46 and cutting false alarms from up to 34 to 1 of 134 on an internal benchmark.
6. Built hybrid RAG over 401 guideline passages with Qdrant, concept-based search, rank fusion and cross-encoder reranking; rejected a graph-expansion variant after evaluation showed no benefit.
7. Deployed on AWS (CloudFront, S3, EC2, DynamoDB, Cognito) and redesigned the network path to cut estimated fixed cost by about 72%; maintained 1,480 automated tests, with GitHub Actions CI.

### Gạch đầu dòng tiếng Việt

1. Xây dựng quy trình LangGraph gồm 4 bước dùng LLM và 7 bước tất định trên Amazon Bedrock (Claude Haiku 4.5), có nhánh chạy song song, định tuyến theo điều kiện và phần hỏi thêm nhiều lượt, chọn câu hỏi theo khả năng câu trả lời làm tăng mức khẩn cấp.
2. Thiết kế ontology phân loại mức độ khẩn cấp cho trẻ em (283 khái niệm, 54 luật, song ngữ) từ hướng dẫn của WHO, kiểm tra bằng SHACL và 32 truy vấn SPARQL; cấu hình có ontology tăng độ chính xác tuyệt đối thêm 21 điểm phần trăm so với cùng quy trình không có ontology (khoảng tin cậy 95%: 11 đến 32).
3. Đặt mức khẩn cấp tối thiểu theo luật ngay trong mã nguồn để LLM không thể hạ xuống, đã kiểm thử với các tình huống mô hình lỗi, quá thời gian và prompt injection.
4. Thực hiện ablation 4 thiết kế trên 90 ca song ngữ với khoảng tin cậy bootstrap, chỉ ra sự đánh đổi giữa thiết kế một lần gọi LLM (chính xác hơn, rẻ hơn 5 lần) và thiết kế đa tác tử (ít đánh giá thấp mức khẩn cấp hơn).
5. Thay bộ lọc cấp cứu dùng từ khóa và LLM bằng bộ lọc tất định, tăng số ca cấp cứu nhận ra từ 22 lên 35 trên 46 và giảm báo động nhầm từ tối đa 34 xuống 1 trên 134 trong bộ đánh giá nội bộ.
6. Xây dựng RAG lai trên 401 đoạn hướng dẫn y khoa với Qdrant, tìm theo khái niệm, gộp thứ hạng và xếp hạng lại bằng cross-encoder; loại bỏ phương án mở rộng theo đồ thị khi đánh giá cho thấy không có lợi.
7. Triển khai trên AWS (CloudFront, S3, EC2, DynamoDB, Cognito) và thiết kế lại đường mạng, giảm khoảng 72% chi phí cố định ước tính; duy trì 1.480 kiểm thử tự động, có CI bằng GitHub Actions.

### Keywords

- **LLM and agents:** LangGraph, multi-agent workflow, tool use, structured output, guardrails, prompt injection testing, RAG, LLM evaluation, ablation study, Model Context Protocol (MCP)
- **Knowledge and search:** ontology, knowledge graph, RDF, OWL, SKOS, SHACL, SPARQL, Qdrant, sentence embeddings, cross-encoder, reciprocal rank fusion
- **Backend and cloud:** Python, FastAPI, Pydantic, Amazon Bedrock, EC2, S3, CloudFront, DynamoDB, Cognito, IAM, Docker, Nginx, GitHub Actions
- **Frontend:** React, Vite, Tailwind CSS, server-sent events, i18n
- **Methods:** property-based testing, differential testing, bootstrap confidence intervals, multilingual NLP
