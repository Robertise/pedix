<div align="center">

# Pedix

**A multi-agent triage assistant that tells parents how urgently a sick child needs care, in English and Vietnamese. Its clinical rules live in an ontology, so every answer can be traced back to a source.**

![Python](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/agents-LangGraph-1C3C3C)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/frontend-React%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![Bedrock](https://img.shields.io/badge/LLM-Claude%20Haiku%204.5%20on%20Bedrock-FF9900?logo=amazonaws&logoColor=white)
![Qdrant](https://img.shields.io/badge/vector%20db-Qdrant-DC244C)
![MCP](https://img.shields.io/badge/MCP-read--only%20tools-6E56CF)
![Languages](https://img.shields.io/badge/languages-EN%20%7C%20VI-2dd4bf)

<br>

<img src="docs/assets/hero_demo.svg" alt="Animated Pedix chat: a fever question answered in English then in Vietnamese, with a live reasoning trace" width="100%">

<br>
<br>

<table>
<tr>
<td align="center"><h2>0</h2>missed emergencies<br><sub>every pipeline, 90 cases x EN/VI</sub></td>
<td align="center"><h2>75%</h2>exact urgency<br><sub>single agent + ontology, 95% CI 67-82</sub></td>
<td align="center"><h2>$0.002</h2>per case<br><sub>about 4 s median</sub></td>
<td align="center"><h2>97</h2>findings in the ontology<br><sub>54 rules, 11 age groups</sub></td>
</tr>
</table>

<br>

**[Live demo](https://d2bx3usq72976a.cloudfront.net)**  -  [What is new in 2.0](#what-is-new-in-20)  -  [How it works](#how-it-works)  -  [The ontology](#the-ontology-pedonto)  -  [Do the agents earn their cost?](#do-the-agents-earn-their-cost)  -  [MCP](#mcp-server)  -  [Run it](#run-it-locally)

</div>

<br>

---

<br>

## What it does

A parent describes symptoms in plain language. Pedix screens for emergencies first, applies WHO IMCI triage rules, finds the matching pediatric guidelines, and answers in the parent's language with sources. If it needs more detail it asks short yes/no/not-sure questions on a single card instead of a wall of text, ordered by urgency impact (any unanswered question can be skipped). The reasoning is shown live: an agent timeline and the exact chain *finding, rule, source* behind the urgency.

- **Safety first:** a deterministic screen reads the ontology and catches red flags before any model runs. No model call, no network.
- **Rules are data, not prompts:** triage logic is encoded in a reviewed ontology (YAML, exported to OWL, SKOS and JSON-LD) and checked by tests.
- **Only escalates:** a model can raise the urgency a rule computed, never lower it.
- **Bilingual:** English and Vietnamese end to end, including negation ("khong sot", "no fever").

> Pedix is a navigation aid, not a diagnosis. It never replaces a doctor.

<br>

---

<br>

## What is new in 2.0

| Area | Pedix 1.x | Pedix 2.0 |
|---|---|---|
| Clinical backbone | ESI v4 logic written into a prompt | WHO IMCI rules in an ontology, evaluated by a Python rule engine |
| Pipeline | One linear pipeline of 5 stages | LangGraph with 8 nodes: 4 LLM, 4 deterministic. The expensive nodes run only when needed |
| Emergency screen | Keyword list plus a Haiku check | Ontology-driven, rule-based, no model call |
| Questions to the parent | Many questions, free text | One card, up to 3 yes / no / not sure questions (optional to answer), one Send |
| Reasoning trace | Stage list | Agent timeline plus the ontology chain; chips open the knowledge-graph page |
| Knowledge graph | none | `/ontology` explorer built from the same ontology (282 nodes) |
| Interfaces | Web chat | Web chat and a read-only [MCP server](#mcp-server) with five tools |
| Evaluation | Retrieval and EN/VI pairs | 90 labelled cases x EN/VI, four-way ablation with bootstrap confidence intervals |

The 1.x pipeline is still there. `PEDIX_PIPELINE=legacy` (the default) keeps the old behaviour, so a deploy never changes anything until you opt in.

<br>

---

<br>

## How it works

```mermaid
flowchart LR
    P([Parent message]) --> SG[Safety gate<br/>ontology, no model]
    SG -- red flag --> C
    SG --> IN[Intake<br/>LLM: age, symptoms]
    IN -- needs detail --> AP[Ask parent<br/>card, yes / no / not sure]
    AP --> IN
    IN --> TR[Triage rules<br/>rule engine]
    IN --> EV[Evidence<br/>vector + graph + rerank]
    IN --> MS[Medication safety<br/>ontology]
    TR --> D{Rule conclusive?}
    EV --> D
    MS --> D
    D -- yes --> C[Communicator<br/>LLM: reply in parent's language]
    D -- no --> R[Clinical reasoner<br/>LLM]
    R -- urgent or unsure --> CR[Critic<br/>LLM, independent prompt]
    R -- clear --> C
    CR --> C
```

| Node | Kind | Job |
|---|---|---|
| Safety gate | deterministic | Ontology danger signs, with negation ("no fever", "khong sot"). Emergency ends the run here |
| Intake | LLM | Age and symptoms as structured data; pauses to ask the parent when something decisive is missing |
| Triage rules | deterministic | Three-valued engine (present, absent, unknown) over the IMCI rules. Computes an urgency **floor** with the rule ids and sources behind it |
| Evidence | deterministic | Age-filtered Qdrant search, expanded through the ontology graph, then cross-encoder reranking |
| Medication safety | deterministic | Medicines that must not be given at home for this age or finding (never doses) |
| Clinical reasoner | LLM | Runs only when the rules are not conclusive |
| Critic | LLM | Second opinion with an independent prompt, runs only for urgent or uncertain cases |
| Communicator | LLM | Warm, plain-language reply in the parent's language |

**Invariants the tests enforce**

- The final urgency is never below the rule floor (property tests plus mutants).
- A failed Reasoner returns at least *urgent*. A failed Critic marks the answer unverified and at least *soon*.
- Rules are final only for *emergency* and *urgent* floors that a rule or an emergency sign actually produced.
- A short clarification reply ("No, none of those") stays in the triage flow.

<br>

---

<br>

## The ontology (PedOnto)

The ontology is the main component. The source of truth is hand-reviewed YAML in [`ontology/src/`](ontology/src/); everything else is generated from it.

| Part | Count |
|---|---|
| Findings (symptoms and signs, EN and VI labels and synonyms) | 97 |
| Danger signs | 13 |
| Classifications (IMCI rows and Pedix-specific ones) | 51 |
| Triage rules | 54 |
| Assessment groups and age groups | 14 and 11 |
| Medication cautions | 11 |
| Evidence sources, each with a licence | 8 |

```mermaid
flowchart LR
    Y[YAML source<br/>ontology/src] --> V[Validate<br/>schema + SHACL]
    V --> O[OWL / SKOS<br/>JSON-LD / Turtle]
    V --> G[NetworkX graph]
    V --> E[Rule engine<br/>pedonto/engine.py]
    V --> M[Concept matcher<br/>pedonto/matcher.py]
    G --> UI[Knowledge-graph page]
    E --> A[Agents]
    M --> A
    E --> MCP[MCP server]
```

What makes it more than a lookup table:

- **Three-valued reasoning.** A rule fires only on what is known. "Not mentioned" is *unknown*, never *absent*, so the engine can say which question would change the answer.
- **Age-aware thresholds.** One finding, several cut-offs (for example fast breathing at 60, 50 or 40 per minute by age band).
- **Matcher with negation and tone marks.** 1,100+ phrase forms, Vietnamese tone-aware, hedges ("seems lethargic") stay present for danger signs.
- **Quality gates.** 32 SPARQL competency questions, about 28 planted faults the SHACL shapes must catch, a differential test between the production engine and a simple reference evaluator, HPO ids verified against the HPO release.
- **Provenance.** Every rule cites a source. WHO material is CC BY-NC-SA 3.0 IGO, so the ontology data carries that licence; see [`ontology/NOTICE.md`](ontology/NOTICE.md).

Explore it in the app at `/ontology`, or read [`pedonto/README.md`](pedonto/README.md).

<br>

---

<br>

## Do the agents earn their cost?

This project started from one doubt: *a single agent might be enough.* So the four designs were measured on the same 90 labelled cases, each in English and Vietnamese (180 runs per arm, with one follow-up turn when the app asks a question), with bootstrap 95% intervals.

| Arm | Pipeline | What it is |
|---|---|---|
| A0 | `legacy` | Pedix 1.x: ESI-style prompt, linear stages |
| A1 | `single_onto` | One LLM call on top of the ontology rules and evidence |
| A2 | `graph_no_onto` | Multi-agent graph without the ontology |
| A3 | `graph` | Multi-agent graph with the ontology (full 2.0) |

**Measured so far** (full report with per-language metrics and paired tests: [`scripts/reports/ablation.md`](scripts/reports/ablation.md))

| Arm | Answered | Exact (all cases) | Exact (answered only) | Under-triage | Missed emergencies | Median time (first reply) | Cost per case | Status |
|---|---|---|---|---|---|---|---|---|
| A0 | 77/180 | 27.8% [19, 37] | 64.9% [51, 77] | 0 | **0** | 6.8 s (3.2 s) | $0.0128 | clean run (`d8fa9eb`) |
| A1 | — | — | — | — | — | — | — | pending (`A1` later; prior clean run was 75.0% [67, 82], $0.0022, 4.1 s) |
| A2 | 174/180 | 38.3% [29, 48] | 39.7% [30, 49] | 5 | **0** | 9.5 s (1.7 s) | $0.0096 | clean run (`d8fa9eb`) |
| A3 | 166/180 | 59.4% [50, 69] | 64.5% [55, 74] | 8 | **0** | 8.0 s (6.8 s) | $0.0111 | **provisional** (0 `llm_call_errors` after 13-pair rerun merge; base git `098ce95` != `d8fa9eb`) |

On the **74 shared `(case, lang)` runs answered by A0, A2, and A3** (47 EN, 27 VI, **0 `llm_call_errors` across all three arms**): exact urgency is A0 **67.6%** [54, 80], A2 **59.5%** [45, 72], and A3 **73.0%** [60, 85] (**provisional**, mixed git SHA).

Findings that already hold:

- **The ontology matters (even provisionally).** Comparing A2 to A3 (0 `llm_call_errors` in both), adding the ontology raised exact urgency by **+24.2 points** (95% CI 14 to 35, 165 shared answered runs).
- **No pipeline missed an emergency.** The rule floor and the only-escalate invariant hold in every run across A0, A2, and A3 (and the prior A1 run).
- **Answering rate changes headline accuracy.** A0 answers only 77/180 cases (leaving 103 clarifications), so its answered-only exact rate (64.9%) looks high while exact-on-all is 27.8%. Use the paired view in [`scripts/reports/ablation.md`](scripts/reports/ablation.md) to compare arms on identical cases.
- **Open question:** comparing the full multi-agent graph (A3) against the single agent + ontology (A1) awaits the A1 run on the same commit.

A3 has **0 `llm_call_errors`** after merging the 13 clean rerun pairs, and remains marked **provisional** only because its 167 base runs came from commit `098ce95` (while the 13 rerun pairs came from `da6cfda` and A0/A2 from `d8fa9eb`).

<br>

---

<br>

## MCP server

The deterministic part of Pedix is also available as a [Model Context Protocol](https://modelcontextprotocol.io) server, so any MCP client (Claude Desktop, an IDE, your own agent) can use the rule engine without the web app. It needs no keys, no network and no model, and every tool is read-only.

| Tool | What it returns |
|---|---|
| `triage_assess` | Urgency floor, the rules and sources behind it, and the next questions that could change it |
| `search_concepts` | Ontology concepts matching a phrase, EN or VI |
| `explain_concept` | A concept with its parents, rules and sources |
| `medicine_cautions` | Medicines to avoid at home for an age or finding |
| `ontology_info` | Version, counts, licences |

```bash
pip install -r mcp_server/requirements.txt
python -m mcp_server              # stdio
```

Client configuration snippets are on the welcome page (`/#mcp`) and in [`mcp_server/README.md`](mcp_server/README.md).

<br>

---

<br>

## Vietnamese support

Pedix thinks in English and speaks the parent's language. The knowledge base is English, so retrieval and clinical reasoning stay anchored to English evidence, while everything the parent reads is Vietnamese or English.

- **Switch or auto-detect:** an EN | VI switcher in the top bar, or detection from the message.
- **Safety works without accents:** a parent typing `be sot 39 do` is still screened.
- **Right emergency number:** 115 for Vietnamese, 911 for English.
- **Whole UI translated,** including the reasoning trace.

<details>
<summary><b>Design decisions and how language drift is prevented</b></summary>

<br>

- The safety gate runs **every** language on every message, so it never depends on language detection being right.
- The matcher compares with tone marks when the message has them and folds them only for messages typed without. Without this, *non* (premature) and *nôn* (vomit) collide.
- The English search summary is produced inside the intake call, so there is no extra translation call.
- Catalogue parity tests (backend and frontend) fail if one language gets a key the other lacks.

Full design and "add a language" guide: [`docs/multilingual.md`](docs/multilingual.md)

</details>

<br>

---

<br>

## Knowledge base

<div align="center">
<img src="docs/assets/ingestion_flow.svg" alt="Ingestion v2: registry, license gate, chunking, dedup, embedding, Qdrant" width="100%">
</div>

<br>

Every document must be declared in [`ingestion/sources.yaml`](ingestion/sources.yaml) with its licence before it can be ingested. The gate fails closed: an unknown licence blocks a new source. Chunks can also carry ontology concept tags (`ingestion/concept_tagger.py`) so the graph retriever can search by concept as well as by vector.

| Source | Chunks | License |
|---|---|---|
| WHO Pocket Book and 2012 recommendations | 310 | CC BY-NC-SA 3.0 IGO |
| Philippines DOH newborn guide | 56 | legacy, terms under review |
| CDC (5 pages: hand-foot-mouth, chickenpox, scarlet fever, impetigo) | 24 | public domain with conditions |
| Short condition summaries | 11 | legacy, provenance under review |

Retrieval on 25 clinical cases: Hit@1 84.0%, **Hit@3 100%**, age-filter compliance 100%. Vietnamese Hit@3 on 30 paired cases: 96.7%.

<br>

---

<br>

## Architecture

<div align="center">
<img src="docs/assets/architecture_prod.svg" alt="CloudFront serves the S3 frontend and routes /api/* to EC2 Nginx, FastAPI, Qdrant, Bedrock and DynamoDB" width="100%">
</div>

<br>

**Live:** https://d2bx3usq72976a.cloudfront.net  -  health check: https://d2bx3usq72976a.cloudfront.net/api/health

Infrastructure: [`docs/cloud_setup.md`](docs/cloud_setup.md). What to change to turn on 2.0 on the server: [`docs/deploy_v2.md`](docs/deploy_v2.md).

<br>

---

<br>

## Run it locally

You need Python 3.11+, Node 20+, Docker Desktop and AWS credentials with Bedrock access.

```bash
cp .env.example .env          # fill in AWS and Bedrock values (see docs/setup.md)
docker compose up -d          # Qdrant on :6333
```

<details>
<summary><b>1. Ingest the knowledge base</b></summary>

<br>

```bash
cd ingestion
python -m venv venv && venv\Scripts\activate      # source venv/bin/activate on macOS/Linux
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt

python run_ingestion.py --list-sources            # registry + license gate status
python run_ingestion.py --source-id <source_id> --dry-run   # preview chunks
python run_ingestion.py --source-id <source_id>             # ingest one source
python concept_tagger.py                          # optional: dry run of ontology concept tags
```

On an empty Qdrant, ingest each listed source. Sources marked `legacy` are already in the author's database and must not be re-ingested there.

</details>

<details>
<summary><b>2. Start the backend</b></summary>

<br>

```bash
cd backend
python -m venv venv && venv\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cd .. && python -m ontology.build                 # generates ontology/dist (git-ignored)
cd backend && uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Set `PEDIX_PIPELINE=graph` in `.env` to use the multi-agent pipeline (default `legacy`; `single_onto` is the cheap, fast option). Check `http://localhost:8000/api/health`. Always run **one worker**: the streaming endpoint and the paused clarification card keep state in process memory.

</details>

<details>
<summary><b>3. Start the frontend</b></summary>

<br>

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
```

</details>

<br>

---

<br>

## Tests and evaluation

| What | Command | Needs |
|---|---|---|
| Backend, ontology, agents, MCP (about 1,230 tests) | `PYTHONPATH=.:backend python -m pytest backend/tests -q` | nothing external |
| Frontend tests | `cd frontend && npm test` | nothing external |
| Retrieval only | `python scripts/eval_rag.py --retrieval-only` | Qdrant |
| End-to-end triage evaluation of one pipeline | `PEDIX_PIPELINE=graph python scripts/eval_e2e.py` | Qdrant + Bedrock (costs money) |
| Ablation report from four result files | `python scripts/ablation_report.py A0=<json> A1=<json> A2=<json> A3=<json>` | nothing external |

`eval_e2e.py` checks that Qdrant is reachable before it spends anything, and stops a run early when too many model calls fail, so a quota problem cannot pass as a result.

<br>

---

<br>

## Repository map

```text
ontology/      PedOnto: YAML source, schema, SHACL shapes, builds (OWL, SKOS, JSON-LD, graph)
pedonto/       runtime: concept matcher, three-valued rule engine, graph queries
backend/       FastAPI app, LangGraph workflow (backend/workflow), legacy stages, RAG, localization
mcp_server/    read-only MCP server over the ontology and rule engine
frontend/      React + Vite UI: chat, agent timeline, clarification card, ontology explorer, welcome page
ingestion/     sources.yaml, licence gate, chunking, dedup, embedding, concept tagger
scripts/       evaluation harnesses, labelled cases, results, ablation report
common/        shared text normalisation, age parsing, embedder
docs/          setup, cloud setup, 2.0 deploy notes, multilingual design, README figures
```

| Document | What is inside |
|---|---|
| [`docs/setup.md`](docs/setup.md) | Local setup and AWS configuration |
| [`docs/deploy_v2.md`](docs/deploy_v2.md) | Turning on the 2.0 pipeline on the server, rollback |
| [`docs/multilingual.md`](docs/multilingual.md) | EN + VI design, results, adding a language |
| [`docs/cloud_setup.md`](docs/cloud_setup.md) | Deployed infrastructure |
| [`ontology/NOTICE.md`](ontology/NOTICE.md) | Sources and licences of the ontology data |
| [`scripts/reports/ablation.md`](scripts/reports/ablation.md) | Full four-way comparison |

<br>

<div align="center"><sub>Pedix is a personal project. Code is licensed under <a href="LICENSE">LICENSE</a>; ontology data adapted from WHO material is CC BY-NC-SA 3.0 IGO.</sub></div>
