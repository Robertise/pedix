<div align="center">

# Pedix

**Tells parents how urgently a sick child needs care, in English and Vietnamese, and shows the rule and source behind every answer.**

![LangGraph](https://img.shields.io/badge/agents-LangGraph-1C3C3C)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/frontend-React-61DAFB?logo=react&logoColor=black)
![Bedrock](https://img.shields.io/badge/LLM-Claude%20on%20Bedrock-FF9900)
![MCP](https://img.shields.io/badge/MCP-server-6E56CF)

<a href="https://d2bx3usq72976a.cloudfront.net/welcome/demo.mp4"><img src="docs/assets/demo.webp" alt="Pedix demo: a parent describes a fever, answers a few questions and learns how urgent it is" width="100%"></a>

<sub>Click for the full demo with sound (voice: elevenlabs.io)</sub>

<table>
<tr>
<td align="center" width="25%"><h2>&lt; 0.1 s</h2>danger-sign check<br><sub>no model call</sub></td>
<td align="center" width="25%"><h2>+21 pts</h2>exact urgency<br><sub>from adding the ontology</sub></td>
<td align="center" width="25%"><h2>54</h2>triage rules<br><sub>each with its source</sub></td>
<td align="center" width="25%"><h2>2</h2>languages<br><sub>English and Vietnamese</sub></td>
</tr>
</table>

**[Live demo](https://d2bx3usq72976a.cloudfront.net)** · [How it works](#how-it-works) · [Ontology](#the-ontology) · [Results](#results) · [MCP server](#mcp-server) · [Run it](#run-it-locally)

</div>

A parent describes symptoms in their own words. Pedix checks for emergencies, applies triage rules based on WHO IMCI (the WHO guide to childhood illness), looks up pediatric guidelines, and answers with one of five urgency levels.

> Pedix helps parents decide where to go. It does not diagnose and does not replace a doctor.

<br>

## How it works

<img src="docs/assets/workflow.svg" alt="Three messages take three routes through the agents: emergency, settled by a rule, and open case" width="100%">

Pedix is a LangGraph workflow of ten steps. Six are plain code and four call the model. Emergencies skip the model entirely, and the Reasoner and Critic run only when no rule settles the case.

<br>

### Asking the parent

<img src="docs/assets/questions.svg" alt="Pedix asks for the basics, checks whether another answer could raise the urgency, then asks a follow-up or concludes" width="100%">

Pedix starts with age, danger signs and other main symptoms, then picks each follow-up from the answers so far. It asks at most 3 questions at a time and usually no more than 7 in total. It goes up to 11 only while a sign it has not asked about could still make the case urgent.

<br>

## The ontology

<img src="docs/assets/ontology.svg" alt="Fast breathing at ten months passes the age cut-off, fires a WHO IMCI rule and becomes: see a doctor soon" width="100%">

The clinical logic lives in reviewed YAML files, not in prompts. A fact the parent has not mentioned stays *unknown*, so the rule engine knows which question is worth asking. You can browse the graph in the app at `/ontology` or read the [ontology guide](ontology/README.md).

<br>

## Finding evidence

<img src="docs/assets/evidence.svg" alt="Guidelines pass a licence gate into Qdrant; each message is searched two ways, fused, reranked and cut to three passages" width="100%">

The knowledge base holds 401 passages, mainly from WHO, with others from the Philippine DOH and the CDC. New documents need a declared licence before they can be added.

<br>

## Results

Four designs were tested on the same 90 labelled cases, each in English and Vietnamese, before the current question flow was added.

| Design | Exact urgency | Emergencies recognised | Rated too low | Median time | Cost per case |
|---|---|---|---|---|---|
| Pedix 1.x, no agents | 28% | 38 of 46 | 0 | 6.8 s | $0.013 |
| Multi-agent, no ontology | 38% | 44 of 46 | 5 | 9.5 s | $0.010 |
| Single agent + ontology (two runs) | 74 to 75% | 40 to 44 of 46 | 17 to 24 | 4.1 to 6.3 s | $0.002 |
| **Multi-agent + ontology (this app)** | 59% | 40 of 46 | 8 | 8.0 s | $0.011 |

Of the six emergencies this app did not label as such, four were rated urgent and two ended on a question with no level. Adding the ontology to the multi-agent version raised exact urgency by 21 points (95% interval 11 to 32). The single agent with the ontology is faster, cheaper and exact about 16 points more often (5 to 26). The multi-agent version rated fewer cases too low, but that gap is clear against only one of the two single-agent runs. Runs that ended without a level count as not exact. See the [full report](scripts/reports/ablation.md).

<br>

## MCP server

The rule engine also runs as a read-only [MCP](https://modelcontextprotocol.io) server, so Claude Desktop or any other MCP client can use it. It needs no API key, model or network.

```bash
pip install -r mcp_server/requirements.txt
python -m mcp_server
```

Setup for each client is in the [MCP guide](mcp_server/README.md).

<br>

## Architecture

<img src="docs/assets/architecture.svg" alt="CloudFront serves the React app from S3 and sends API calls to FastAPI on EC2, which uses Qdrant, Bedrock and DynamoDB" width="100%">

<br>

## Run it locally

You need Python 3.11+, Node 20+, Docker, and an AWS account with Bedrock access and a Cognito user pool, because the chat asks users to sign in. The [setup guide](docs/setup.md) covers both.

```bash
cp .env.example .env             # add your AWS values, set PEDIX_PIPELINE=graph
docker compose up -d             # Qdrant

# knowledge base: list the sources, then add them one by one
cd ingestion && pip install -r requirements.txt
python run_ingestion.py --list-sources
python run_ingestion.py --source-id <source_id>

# backend, http://localhost:8000 (keep it to one worker)
cd ../backend && pip install -r requirements.txt
uvicorn main:app --reload

# frontend, http://localhost:5173 (in a second terminal)
cd frontend && npm install && npm run dev
```

Run the tests with `PYTHONPATH=.:backend python -m pytest backend/tests -q` from the root (after `python -m ontology.build`) and `npm test` in `frontend/`.

<br>

## More documentation

[Setup](docs/setup.md) · [Deployment](docs/deploy_v2.md) · [Usage limits](docs/usage_limits.md) · [Languages](docs/multilingual.md) · [Cloud infrastructure](docs/cloud_setup.md) · [Data sources and licences](ontology/NOTICE.md)

Code is under the [MIT License](LICENSE). Ontology data adapted from WHO material is CC BY-NC-SA 3.0 IGO.
