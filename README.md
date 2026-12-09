<div align="center">

# Pedix

**An agentic RAG assistant that helps parents decide how urgently a sick child needs care, in English and Vietnamese.**

![Python](https://img.shields.io/badge/python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/frontend-React%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![Bedrock](https://img.shields.io/badge/LLM-Claude%20Haiku%204.5%20on%20Bedrock-FF9900?logo=amazonaws&logoColor=white)
![Qdrant](https://img.shields.io/badge/vector%20db-Qdrant-DC244C)
![Languages](https://img.shields.io/badge/languages-EN%20%7C%20VI-2dd4bf)

<br>

<img src="docs/assets/hero_demo.svg" alt="Animated Pedix chat: a fever question answered in English then in Vietnamese, with a live reasoning trace" width="100%">

<br>

<table>
<tr>
<td align="center" width="25%"><h2>100%</h2>Hit@3<br><sub>25 clinical cases</sub></td>
<td align="center" width="25%"><h2>96.7%</h2>Hit@3 in Vietnamese<br><sub>30 paired EN/VI cases</sub></td>
<td align="center" width="25%"><h2>0</h2>critical safety misses<br><sub>English and Vietnamese</sub></td>
<td align="center" width="25%"><h2>401</h2>guideline chunks<br><sub>WHO · PH DOH · CDC</sub></td>
</tr>
</table>

<br>

**[Live demo](https://d2bx3usq72976a.cloudfront.net)**  -  [How it works](#how-it-works)  -  [Vietnamese support](#vietnamese-support)  -  [Knowledge base](#knowledge-base)  -  [Results](#results)  -  [Architecture](#architecture)  -  [Run it](#run-it-locally)

</div>

<br>

---

<br>

## What it does

A parent describes symptoms in plain language. Pedix screens for emergencies first, finds the matching pediatric guidelines, reasons about the right level of care and answers in the parent's language with sources. The reasoning is shown live, step by step, so the answer is never a black box.

- **Safety first:** a deterministic screen catches red flags before any model runs.
- **Grounded:** answers come from WHO, Philippines DOH and CDC guidance, with citations.
- **Bilingual:** English and Vietnamese end to end, including the safety rules.

> Pedix is a navigation aid, not a diagnosis. It never replaces a doctor.

<br>

---

<br>

## How it works

<div align="center">
<img src="docs/assets/pipeline_flow.svg" alt="Pipeline: safety screen, analysis, retrieval, reasoning, reflection, output" width="100%">
</div>

<br>

<details>
<summary><b>What each stage does</b></summary>

<br>

| Stage | Job | Technique |
|---|---|---|
| 0 Safety screen | Stop and show an emergency card on red flags | Keyword match in every language, plus a Haiku check for ambiguous cases. Fails safe to *emergency* |
| 1 Query analysis | Child's age and symptoms as structured data | Bedrock tool use (schema-guaranteed output) |
| 2 Retrieval | Find the right guideline chunks | Age-filtered Qdrant search, then cross-encoder reranking |
| 3 Reasoning | Pick a care pathway and urgency | Tool use with the ESI v4 triage logic in the prompt |
| 4 Reflection | Is the answer complete? | If not, loop back to Stage 2 |
| 5 Output | Warm, plain-language reply | Free text in the parent's language |

</details>

<details>
<summary><b>Why it is built this way</b></summary>

<br>

- **Deterministic first.** The part that must never fail (red flags) does not depend on a model's mood.
- **Structured outputs.** Tool use means the pipeline gets valid JSON, not text to parse.
- **Two-pass retrieval.** Fast vector search finds candidates, a slower cross-encoder picks the best.
- **Reflection loop.** A cheap self-check catches thin answers before the parent sees them.

</details>

<br>

---

<br>

## Vietnamese support

Pedix thinks in English and speaks the parent's language. The knowledge base is English, so retrieval and clinical reasoning stay anchored to English evidence, while everything the parent reads is written in Vietnamese or English.

- **Switch or auto-detect:** an EN | VI switcher in the top bar, or detection from the message.
- **Safety works without accents:** a parent typing `be sot 39 do` is still screened.
- **Right emergency number:** 115 for Vietnamese, 911 for English.
- **Whole UI translated,** including the live reasoning trace.

<details>
<summary><b>Design decisions and how language drift is prevented</b></summary>

<br>

- Stage 0 runs **every** language pack on every message, so it never depends on language detection being right.
- Accent-insensitive, whole-word matching; a Haiku check resolves collisions such as *ngất* (fainted) vs *ngạt* (stuffy nose).
- The English search summary is produced inside the existing Stage 1 call, so there is no extra translation call.
- Catalog parity tests (backend and frontend) fail if one language gets a key the other lacks.
- Measured token ratio Vietnamese/English is about 1.36, which led to retuned token budgets.

Full design, results and "add a language" guide: [`docs/multilingual.md`](docs/multilingual.md)

</details>

<br>

---

<br>

## Knowledge base

<div align="center">
<img src="docs/assets/ingestion_flow.svg" alt="Ingestion v2: registry, license gate, chunking, dedup, embedding, Qdrant" width="100%">
</div>

<br>

Every document must be declared in [`ingestion/sources.yaml`](ingestion/sources.yaml) with its license before it can be ingested. The gate is fail-closed: an unknown license blocks any new source. Documents ingested before the gate existed are marked `legacy` and are being reviewed one by one.

| Source | Chunks | License |
|---|---|---|
| WHO Pocket Book and 2012 recommendations | 310 | CC BY-NC-SA 3.0 IGO |
| Philippines DOH newborn guide | 56 | legacy, terms under review |
| CDC (5 pages: hand-foot-mouth, chickenpox, scarlet fever, impetigo) | 24 | public domain with conditions |
| Short condition summaries | 11 | legacy, provenance under review |

<details>
<summary><b>Ingestion v2 details</b></summary>

<br>

- **Registry + gate:** `registry.py` reads `sources.yaml` and refuses sources without a verified license and attribution.
- **Stable ids:** document ids are `uuid5(source_id:version)`, so re-ingesting replaces rather than duplicates.
- **Dedup:** exact and near-duplicate chunks are removed (`dedup.py`).
- **Multi-label age groups** let one chunk serve several age filters.
- **Tools:** `scripts/kb_stats.py` (counts per source) and `scripts/debug_retrieval.py` (why a chunk ranked where it did).

</details>

<br>

---

<br>

## Results

All numbers come from the committed result files in [`scripts/eval_results/`](scripts/eval_results/).

**Retrieval on 25 clinical cases**

| Hit@1 | Hit@3 | Age-filter compliance |
|---|---|---|
| 84.0% | **100%** | **100%** |

**English vs Vietnamese on 30 paired cases**

| Metric | EN | VI |
|---|---|---|
| Critical safety misses | **0** | **0** |
| Retrieval Hit@3 | 96.6% | **96.7%** |
| Urgency within one level of expected | 93.1% | **93.3%** |
| Reply in the right language | 100% | 100% |
| Output tokens per case (mean) | 698 | 954 |

<details>
<summary><b>What the evaluation changed</b></summary>

<br>

- Stage 3 token budget raised from 600 to 1000: replies were being cut off.
- Vietnamese token scale tuned from 1.7 down to 1.5 after measuring.
- The Haiku context check now retries once before failing safe, after one transient timeout.
- Two missing keywords found by the paired cases were added after owner review.

Known limits: exact urgency match is about 50% in both languages (the model errs toward over-triage, the safe direction); the admin analytics page and server error strings are still English.

</details>

<br>

---

<br>

## Architecture

<div align="center">
<img src="docs/assets/architecture_prod.svg" alt="CloudFront serves the S3 frontend and routes /api/* to EC2 Nginx, FastAPI, Qdrant, Bedrock and DynamoDB" width="100%">
</div>

<br>

**Live:** https://d2bx3usq72976a.cloudfront.net · Health check: https://d2bx3usq72976a.cloudfront.net/api/health

Infrastructure details: [`docs/cloud_setup.md`](docs/cloud_setup.md)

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
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Check `http://localhost:8000/api/health`. Always run **one worker**: the streaming endpoint keeps pending requests in process memory.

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
| Backend unit tests (about 240) | `cd backend && pytest tests -q` | nothing external |
| Frontend tests | `cd frontend && npm test` | nothing external |
| Retrieval only | `python scripts/eval_rag.py --retrieval-only` | Qdrant |
| Full triage evaluation | `python scripts/eval_rag.py` | Qdrant + Bedrock (costs money) |
| EN vs VI paired evaluation | `python scripts/eval_vi.py` | Qdrant + Bedrock (costs money) |

<br>

---

<br>

## Repository map

```text
backend/       FastAPI app: agent stages, guardrails, localization, auth, RAG
frontend/      React + Vite UI, react-i18next catalogs (EN, VI)
ingestion/     sources.yaml, license gate, chunking, dedup, embedding
scripts/       evaluation harnesses, test cases, results, KB tools
common/        shared text normalisation, age parsing, embedder
docs/          setup, cloud setup, multilingual design, README figures
```

| Document | What is inside |
|---|---|
| [`docs/setup.md`](docs/setup.md) | Local setup and AWS configuration |
| [`docs/multilingual.md`](docs/multilingual.md) | EN + VI design, results, adding a language |
| [`docs/cloud_setup.md`](docs/cloud_setup.md) | Deployed infrastructure |

<br>

<div align="center"><sub>Pedix is a personal project. Licensed under the terms in <a href="LICENSE">LICENSE</a>.</sub></div>
