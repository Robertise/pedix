# Deploying Pedix 2.0 (graph pipeline) to the existing server

Pedix 2.0 adds the multi-agent LangGraph pipeline, the PedOnto ontology, the ontology Stage 0, the knowledge-graph page and
the MCP server. It runs on the **same** AWS setup as before ([`deploy_update.md`](deploy_update.md) has the console steps
for backup, `git pull`, frontend upload and CloudFront). This page lists only what is **new**. Nothing here creates new
AWS resources, and nothing is switched on until you set one environment variable, so you can deploy the code first and
opt in later.

## What is new on the server

| Item | Where | Needed at runtime |
|---|---|---|
| `backend/workflow/`, `backend/rag/graph_retriever.py`, `pedonto/`, `ontology/src/*.yaml` | backend code | yes |
| `langgraph`, `pyyaml`, `networkx`, `pydantic` | `backend/requirements.txt` | yes |
| `rdflib`, `pyshacl` | same file | no (ontology build and tests only) |
| `mcp` | same file | no (only `python -m mcp_server`) |
| `ontology/dist/*` | generated, **git-ignored** | no (the backend reads the YAML; the web page uses the copy in `frontend/public/ontology/`) |

## Environment variables (`.env` on the server)

| Variable | Values | Default | Meaning |
|---|---|---|---|
| `PEDIX_PIPELINE` | `legacy`, `single_onto`, `graph_no_onto`, `graph` | `legacy` | Which pipeline answers triage questions (ablation A0, A1, A2, A3). An unknown value stops the backend at start-up on purpose. |
| `PEDIX_STAGE0` | `ontology`, `legacy` | `ontology` | Emergency screen: ontology rules with no model call, or the old keyword list with a Haiku check. |

Recommended for the demo: `PEDIX_PIPELINE=graph`. Keep the default `legacy` until you have run the checks below.

## Steps (after the usual backup and `git pull`)

1. **Dependencies** (same command as before, `--no-cache-dir` keeps the 30 GB disk free):
   `pip install --no-cache-dir -r backend/requirements.txt`
2. **Concept tags in Qdrant.** The graph retriever also searches by the ontology concepts stored on each chunk. Run once on the
   server where Qdrant lives (the dry run writes nothing and prints a report; a backup file is written before `--apply`):
   ```bash
   python ingestion/concept_tagger.py            # dry run
   python ingestion/concept_tagger.py --apply
   ```
   Without the tags the pipeline still works (vector search only) but retrieval is weaker. Roll back with `--rollback`.
3. **One worker only.** The graph pipeline keeps a paused clarification in memory, so the service must use `--workers 1`
   (the setting `deploy_update.md` already requires for the SSE request ids).
4. **Opt in.** Add `PEDIX_PIPELINE=graph` to `.env`, then `sudo systemctl restart pedix-backend`.
5. **Frontend.** Build and upload as in `deploy_update.md` Step 5. Confirm that `frontend/public/ontology/pedonto.graph.json`
   is in the build (the knowledge-graph page loads it).

## Smoke tests

- `https://<your-domain>/api/health` returns ok. `free -m` on the server still shows free memory after a first question
  (the instance is small; the reranker and the ontology are loaded once).
- Chat, English: "My 2-month-old has a fever of 38.5 and is feeding poorly" answers *emergency* quickly. The panel on the right
  shows the **agent timeline** and the **Why this urgency** chain; a chip opens the knowledge graph.
- Chat, Vietnamese: a short message that gives the age but few details (for example "Bé 8 tháng tuổi sốt") may be answered with a card of up to three yes/no questions; answering them gives the final answer. If the card does not appear, the rules already had enough to decide.
- "hi" answers with a greeting and "his fever is 39" does not.
- Open `/ontology` and `/#mcp`.

## Rollback

Set `PEDIX_PIPELINE=legacy` (or remove the line) and restart the service. This returns to the previous behaviour with no code
revert. `PEDIX_STAGE0=legacy` does the same for the emergency screen.

## Cost and speed

Bedrock is the only paid part. The 90-pair evaluation of the graph pipeline (A3, 180 runs) cost about 1.8 USD, roughly
0.009 USD per English and 0.011 USD per Vietnamese question, with a median of 9 to 13 seconds. Emergencies caught by the safety gate
are answered with a fixed text and no model call. Run the evaluations yourself with `scripts/eval_e2e.py --pipeline <name>`; CI never calls Bedrock.

## Running the MCP server

It is a separate, read-only process for a person's own computer, not part of the website. See
[`../mcp_server/README.md`](../mcp_server/README.md).
