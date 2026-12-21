# Pedix 2.0 — AWS Go-Live Guide (Step by Step)

> **Who executes this?** You (the project owner). Nothing in this guide calls AWS, Bedrock, Qdrant, or EC2 automatically.
> Every step explains **what it does**, **what it costs**, and **what output to expect**.
> **Region:** `ap-southeast-1` (Singapore) · **Live URL:** `https://d2bx3usq72976a.cloudfront.net`
> **Golden rule:** Never commit `.env` or `key/*.pem`. Never run `uvicorn` with more than **1 worker**.

---

## 1. Inventory: What Exists Today

Before changing anything, here is what is already deployed in AWS versus what is only local in this repo (based on [`docs/cloud_setup.md`](cloud_setup.md), [`docs/deploy_update.md`](deploy_update.md), [`docs/deploy_v2.md`](deploy_v2.md), and [`README.md`](../README.md)):

| Component | Where it runs today | Status | Notes |
|---|---|---|---|
| **Frontend (React + Vite SPA)** | S3 (`pedix-frontend-prod`, private with OAC) + CloudFront (`d2bx3usq72976a.cloudfront.net`) | **Live** | Relative API calls (`VITE_API_BASE_URL=` empty in `.env.production`). Needs rebuild + upload + invalidation for Pedix 2.0 UI (`/ontology`, trace panel, clarification card). |
| **API Reverse Proxy** | EC2 `Pedix-Backend-Server` — Nginx port `80` | **Live** | CloudFront routes `/api/*` directly to EC2 Public DNS port 80 (`proxy_buffering off`, `proxy_read_timeout 300s`). **Note:** ALB (`pedix-internal-alb`), VPC Link (`fzvy02`), Target Group, and API Gateway (`96hnl890q4`) were **decommissioned** in Phase 2 to save ~$42.49/month. |
| **Backend (FastAPI)** | EC2 `Pedix-Backend-Server` (`t2.micro`/`t3.micro`, 30 GiB gp3 + 2 GiB swap), `systemd` service `pedix-backend`, `uvicorn --workers 1` on `127.0.0.1:8000` | **Live (Pedix 1.x / legacy)** | `PEDIX_PIPELINE` defaults to `legacy` in code (`backend/pipeline_config.py`). Pedix 2.0 (`graph`) is NOT switched on until you set `PEDIX_PIPELINE=graph` in `.env` and restart. |
| **Qdrant Vector DB** | Docker container on same EC2, bound to `127.0.0.1:6333`, persistent volume `/opt/pedicompass/qdrant_data` | **Live** | Holds the `pedix_kb` collection (401 chunks expected: 377 legacy + 24 CDC). **Concept tags** (`concept_tagger.py --apply`) need to be verified/applied on the server. |
| **Database (DynamoDB)** | AWS DynamoDB (`ap-southeast-1`, `PAY_PER_REQUEST`) | **Live** | 4 tables: `pedix_sessions`, `pedix_profiles`, `pedix_analytics_log`, `pedix_documents`. Auto-created on backend startup. |
| **Auth (Cognito + Lambda)** | Cognito User Pool `ap-southeast-1_Osm01gaEp` + `Pedix-PostConfirmation` Lambda | **Live** | Groups: `pedix-users`, `pedix-admins`. |
| **LLM (Amazon Bedrock)** | `global.anthropic.claude-haiku-4-5-20251001-v1:0` (both `BEDROCK_MODEL_ID` and `BEDROCK_HAIKU_MODEL_ID`) | **Live** | Pay-per-token. Used for triage reasoning; **not** called for Stage 0 emergencies caught by PedOnto. |
| **Pedix 2.0 Graph Code + Ontology** | Repo (`backend/workflow/`, `pedonto/`, `ontology/src/*.yaml`) | **Local / Ready to pull** | `ontology/dist/*` is git-ignored and not required at runtime (backend reads YAML; frontend reads `frontend/public/ontology/pedonto.graph.json`). |
| **MCP Server (`mcp_server/`)** | Local only (stdio or `127.0.0.1:8765` HTTP) | **Local only** | Read-only, deterministic, offline (no auth, no LLM, no DB). **Do not expose it publicly.** |
| **Evaluations (`scripts/eval_*`)** | Local only | **Local only** | Paid Bedrock runs; never run in CI. |

---

## 2. Target Architecture (Pedix 2.0)

No new AWS resources are needed. Pedix 2.0 runs on your existing setup:

```mermaid
flowchart LR
    U(["Parent Browser"]) -- "HTTPS" --> CF["CloudFront CDN<br/>d2bx3usq72976a.cloudfront.net"]
    CF -- "/* (static SPA)" --> S3["S3 Private Bucket<br/>pedix-frontend-prod (OAC)"]
    CF -- "/api/* (no cache)" --> NG["EC2 Nginx :80<br/>proxy_buffering off"]
    NG -- "127.0.0.1:8000" --> API["FastAPI + LangGraph<br/>uvicorn --workers 1<br/>(MemorySaver + PendingRequestStore)"]
    API -- "127.0.0.1:6333" --> QD[("Qdrant Docker<br/>/opt/pedicompass/qdrant_data")]
    API -- "IAM Role: Pedix-EC2-Role" --> BR["Amazon Bedrock<br/>Claude Haiku 4.5 (ap-southeast-1)"]
    API -- "IAM Role: Pedix-EC2-Role" --> DDB[("DynamoDB<br/>4 pedix_* tables")]
    API -- "JWKS verify" --> COG["Cognito User Pool"]
```

**Why `--workers 1` is mandatory:**
- `PendingRequestStore` (`POST /api/chat/register` → `GET /api/chat/stream`) lives in process memory.
- LangGraph's `MemorySaver` (paused clarification cards) also lives in process memory (`backend/workflow/agent.py`).
- Running 2+ workers causes random `Request ID expired or not found` errors and lost clarification state.

**Secrets handling (no keys in git):**
- On EC2, use the attached IAM role **`Pedix-EC2-Role`** so `boto3` gets temporary credentials automatically—do **not** put `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` into git or even into the server's `.env` if the role already covers Bedrock and DynamoDB.
- Server-only settings live in `/home/ubuntu/pedix/.env` (and keep `/home/ubuntu/pedix/backend/.env` in sync if present). Never commit `.env` or `key/*.pem`.

---

## 3. Pre-Flight Checklist (AWS Console, ~$0)

Do these once before deploying Pedix 2.0:

1. **Bedrock Model Access (`ap-southeast-1`)**
   - AWS Console → **Amazon Bedrock** → **Model access** (or **Foundation models**).
   - Confirm **Anthropic Claude Haiku 4.5** is enabled in `ap-southeast-1`.
   - Confirm you are using the **inference profile ID** (`global.anthropic.claude-haiku-4-5-20251001-v1:0`), NOT a bare model ID (bare IDs fail with `ValidationException: on-demand throughput isn't supported`).
2. **Raise Bedrock Quota (prevents Haiku throttling seen during evals)**
   - During the A3 evaluation, **13 of 180 runs** hit `llm_call_errors` (Bedrock throttling).
   - AWS Console → **Service Quotas** → **AWS services** → search **Amazon Bedrock**.
   - Find the cross-region inference / **Claude Haiku 4.5** *Tokens per minute* and *Requests per minute* quotas for `ap-southeast-1`.
   - Click **Request increase at account level** (e.g., 2×–5× your current quota for demo traffic). Note: AWS may take a few hours to a day to approve; cost is still **$0** (you only pay for tokens actually used).
3. **IAM Role (`Pedix-EC2-Role`)**
   - AWS Console → **EC2** → **Instances** → select `Pedix-Backend-Server` → **Security** tab → confirm **IAM Role** is `Pedix-EC2-Role`.
   - Confirm its policy allows `bedrock:InvokeModel` / `bedrock:InvokeModelWithResponseStream`, DynamoDB read/write on `pedix_*`, and SSM Session Manager (optional backup shell).
4. **Security Groups (`pedix-ec2-sg`)**
   - EC2 → **Security** tab → `pedix-ec2-sg` → **Inbound rules**:
     - Port `80` (HTTP) from `0.0.0.0/0` (needed for CloudFront `/api/*` origin).
     - Port `22` (SSH) **ideally restricted to your IP** (not `0.0.0.0/0`), or rely on EC2 Instance Connect / SSM Session Manager.
     - Port `8000` (FastAPI) and `6333` (Qdrant) must **NOT** be open to the internet (they stay on `127.0.0.1`).
5. **AWS Billing Budget Alert (Beginner Safety Net)**
   - AWS Console → **Billing and Cost Management** → **Budgets** → **Create budget**.
   - Choose **Zero spend budget** or **Monthly cost budget** (e.g. **$20/month** or **$5/month** if you're on Free Tier credits).
   - Add your email for alerts at **50%**, **80%**, and **100%** of budget.
   - Cost: **$0** (first 2 budgets are free).
6. **Check disk space and take an EBS Snapshot before updating**
   - EC2 → **Elastic Block Store** → **Volumes** → select the 30 GiB volume attached to `Pedix-Backend-Server` → **Actions → Create snapshot** (`pedix-before-v2`).
   - Wait until status is **Completed** before running commands.
   - Cost: **~$0.05–$0.20/month** while you keep the snapshot (delete it after a few stable days).

---

## 4. Data Steps (Qdrant on the Server)

All commands below run in the **EC2 terminal** (EC2 → `Pedix-Backend-Server` → **Connect** → EC2 Instance Connect or Session Manager).

### 4a. Verify Qdrant is running and check point counts
```bash
docker ps --filter name=pedix_qdrant
curl -s http://127.0.0.1:6333/collections/pedix_kb | python3 -m json.tool | head -n 25
```
- **Expected:** `status: "green"`, `points_count: 401` (377 legacy + 24 CDC).
- **Cost:** **$0**.
- **If `points_count` is `0` or container is missing:** Check that the volume mount points to `/opt/pedicompass/qdrant_data`. If you need to re-ingest from scratch on an empty Qdrant, follow the registry instructions in [`docs/deploy_update.md`](deploy_update.md) Step 4 (note: only ingest approved sources via `python ingestion/run_ingestion.py --source-id <id>`; running contextual retrieval calls Bedrock Haiku once per chunk—roughly **a few cents** for 24 CDC chunks or **~$0.30–$1.00** for a full KB re-ingest with context; pass `--skip-context` for **$0**).

### 4b. Apply PedOnto Concept Tags (Dry Run → Apply)
The graph retriever searches by both vector similarity and ontology concept tags (`concepts`, `concept_scores`, `concepts_meta`).
- **Cost estimate:** **$0.00**. `ingestion/concept_tagger.py` is pure Python TF-IDF matching—it does **not** re-embed vectors and makes **zero** LLM/Bedrock calls.

```bash
cd /home/ubuntu/pedix
source .venv/bin/activate

# 1. Dry run (writes nothing to Qdrant; generates aggregate report)
python ingestion/concept_tagger.py
# Expected: prints summary table (401 chunks scanned, coverage %, no errors)

# 2. Apply (automatically writes a backup file in ingestion/out/concept_tags_backup_*.jsonl first)
python ingestion/concept_tagger.py --apply
# Expected: tags written in batches + keyword index created on `concepts`
```

- **Verify:**
```bash
python -c "from qdrant_client import QdrantClient; c=QdrantClient('http://127.0.0.1:6333'); p=c.scroll('pedix_kb', limit=1, with_payload=True)[0][0]; print('keys:', sorted(p.payload.keys())); print('concepts:', p.payload.get('concepts'))"
```
- **Expected:** `'concepts'`, `'concept_scores'`, `'concepts_meta'` are present in payload keys.
- **Rollback (if anything looks wrong):**
```bash
python ingestion/concept_tagger.py --rollback
# Or restore exact previous values from the backup file printed during --apply:
# python ingestion/concept_tagger.py --restore ingestion/out/concept_tags_backup_<timestamp>.jsonl
```

---

## 5. Pipeline Default (Gate G2)

In [`backend/pipeline_config.py`](../backend/pipeline_config.py), the code default stays `legacy` for safe deployment. You opt into Pedix 2.0 via `/home/ubuntu/pedix/.env`:

```bash
PEDIX_PIPELINE=graph
PEDIX_STAGE0=ontology
```

- **Why `graph` (A3)?** In the ablation report ([`scripts/reports/ablation.md`](../scripts/reports/ablation.md)), A3 (`graph`) achieved the best overall balance: **59.4% exact on all 180 runs**, **64.5% exact on answered runs**, **73.0% on the 74 shared answered runs** (vs A0 67.6%, A2 59.5%), **0 missed emergencies**, **$0.0111/case**, median **8.0 s**.
- **Important caveat:** A3 is currently marked **provisional** because its 167 base runs came from commit `098ce95` and its 13 rerun pairs came from `da6cfda` (while A0/A2 ran on `d8fa9eb`). Keep this caveat visible until a clean single-commit rerun (including A1) is confirmed.
- **Cheap fallback:** `PEDIX_PIPELINE=single_onto` (A1) uses a single LLM call over ontology facts (~**$0.002/case**, ~4 s median in the prior run).
- **Zero-risk rollback:** `PEDIX_PIPELINE=legacy` (A0) restores Pedix 1.x behavior with no code revert.

---

## 6. Deploy Commands (In Order)

### Step 1 — Back up current commit & check disk (EC2 terminal)
```bash
cd /home/ubuntu/pedix
git rev-parse HEAD | tee ~/prev_commit.txt
df -h / | tail -1
```
- **Expected:** Commit SHA saved; at least **2 GB free** on `/`.
- **If disk is tight:** `rm -rf ~/.cache/pip && docker system prune -f`

### Step 2 — Pull code & install dependencies (EC2 terminal)
```bash
cd /home/ubuntu/pedix
git pull origin main
source .venv/bin/activate
pip install --no-cache-dir -r backend/requirements.txt
```
- **Note:** If pip complains about the `torch --index-url ...` line, run:
  `grep -v '^torch' backend/requirements.txt > /tmp/req.txt && pip install --no-cache-dir -r /tmp/req.txt`
- **Verify:**
```bash
python -c "import langgraph, yaml, networkx, pydantic, rdflib, pyshacl, mcp; print('deps ok')"
```
- **Expected:** `deps ok`
- **Cost:** **$0**.

### Step 3 — Verify environment variables & enable `graph` (EC2 terminal)
```bash
# Check for any new keys in .env.example missing from your .env
comm -23 <(grep -oE '^[A-Z_]+' .env.example | sort -u) <(grep -oE '^[A-Z_]+' .env | sort -u)
```
Add these lines to `/home/ubuntu/pedix/.env` (and `/home/ubuntu/pedix/backend/.env` if you keep both):
```bash
PEDIX_PIPELINE=graph
PEDIX_STAGE0=ontology
```
Confirm the `systemd` unit still uses `--workers 1`:
```bash
grep ExecStart /etc/systemd/system/pedix-backend.service
```
- **Expected:** Contains `--workers 1` and `--port 8000`.

### Step 4 — Run Section 4b (`concept_tagger.py`) if not done yet
(Dry run, then `--apply`.)

### Step 5 — Restart backend & check health (EC2 terminal)
```bash
sudo systemctl restart pedix-backend
sleep 8
sudo systemctl status pedix-backend --no-pager | head -n 5
curl -s http://127.0.0.1:8000/api/health
echo ""
free -m
```
- **Expected:** `active (running)`, `{"status":"ok","service":"pedix-backend"}`, and positive `available` RAM.

### Step 6 — Build & upload Frontend (Laptop PowerShell + AWS Console)
```powershell
cd "C:\Swinburne University\Personal Project\Pedix\code\frontend"
Get-Content .env.production          # must be exactly: VITE_API_BASE_URL=  (empty, UTF-8)
npm ci
npm run build
Test-Path dist\ontology\pedonto.graph.json   # must return True
```
- Upload the **contents** of `dist\` (not the `dist` folder itself) to S3 bucket **`pedix-frontend-prod`** (AWS Console → S3 → Upload).
- Invalidate CloudFront cache: AWS Console → **CloudFront** → `d2bx3usq72976a.cloudfront.net` → **Invalidations** → **Create invalidation** → `/*`. Wait until **Completed** (~1–2 min).
- **Cost:** First 1,000 invalidation paths/month are **$0**.

### Step 7 — Live Verification Checklist (Expected Cost: ~$0.01)

| Check | Action | Expected Output |
|---|---|---|
| **Health** | Open `https://d2bx3usq72976a.cloudfront.net/api/health` | `{"status":"ok","service":"pedix-backend"}` |
| **EN Emergency** | Ask: *"My 2-month-old has a fever of 38.5 and is feeding poorly"* | Immediate **emergency** card (**911**), answered by Stage 0 with **no LLM call** ($0.00). |
| **VI Emergency** | Switch to Tiếng Việt, ask: *"Con tôi bị co giật và khó thở"* | Immediate **emergency** card (**115**), no long delay ($0.00). |
| **Trace panel** | Send a non-emergency case (e.g. *"My 3-year-old has blisters on hands, feet and mouth"*) | Right panel shows **agent timeline** and **Why this urgency** chain with clickable ontology chips. |
| **Ontology page** | Open `https://d2bx3usq72976a.cloudfront.net/ontology` | Knowledge-graph explorer loads (`pedonto.graph.json`, 282 nodes). |
| **MCP server (local)** | On your laptop: `python -m mcp_server` (or check `/#mcp` on the website) | Starts cleanly over stdio with 5 read-only tools (`triage_assess`, `search_concepts`, `explain_concept`, `medicine_cautions`, `ontology_info`). |

---

## 7. HTTPS, CORS, Logs, Rollback & Cost

- **HTTPS:** Terminated at **CloudFront** (`ViewerProtocolPolicy: redirect-to-https`). CloudFront connects to EC2 Nginx on port 80 inside the AWS network.
- **CORS:** Because `.env.production` sets `VITE_API_BASE_URL=`, the browser calls `/api/...` on the **same origin** (`d2bx3usq72976a.cloudfront.net`), so CORS is not triggered. (See [`audit_findings.md`](audit_findings.md) about tightening `allow_origins=["*"]` in `backend/api/middleware/cors.py` later.)
- **CloudFront cache invalidation:** Always run `/*` invalidation after uploading new files to S3; `/api/*` already uses `CachingDisabled`.
- **Log locations:**
  - Backend logs: `sudo journalctl -u pedix-backend -f` (or `-n 100 --no-pager`)
  - Nginx logs: `/var/log/nginx/access.log` and `/var/log/nginx/error.log`
  - Lambda logs: CloudWatch → Log groups → `/aws/lambda/Pedix-PostConfirmation`
  - Qdrant logs: `docker logs -n 50 pedix_qdrant`
- **How to roll back:**
  - *Switch pipeline only (fastest, no restart wait beyond 8s):* change `PEDIX_PIPELINE=legacy` in `.env` and run `sudo systemctl restart pedix-backend`.
  - *Revert backend code:* `cd /home/ubuntu/pedix && git checkout "$(cat ~/prev_commit.txt)" && sudo systemctl restart pedix-backend`.
  - *Revert Qdrant tags:* `python ingestion/concept_tagger.py --rollback`.
  - *Worst case (disk):* restore the EBS snapshot (`pedix-before-v2`) you created in Section 3.
- **How to stop everything to avoid cost:**
  1. EC2 → `Pedix-Backend-Server` → **Instance state → Stop instance** (stops compute charges immediately; keeps EBS disk and Qdrant data intact).
  2. *Note:* After stopping and starting again, the EC2 **Public IPv4 DNS** may change—update the CloudFront `/api/*` Origin domain if it does (or allocate an Elastic IP).
  3. Delete old EBS snapshots once you no longer need them.
- **Estimated monthly cost:**
  - Idle infrastructure (after Free Tier expires): **~$16/month** (EC2 `t3.micro` + Public IPv4 + 30 GiB gp3 EBS). During Free Tier: **~$0–$4/month** (Public IPv4 is ~$3.65/mo if not covered).
  - Bedrock usage (Claude Haiku 4.5): **~$0.011/query** with `graph` (A3), **~$0.002/query** with `single_onto` (A1), **$0.00** for Stage 0 emergencies. For 100–500 demo queries/month: **~$1–$5/month**.

---

## 8. Troubleshooting Table

| Symptom | Likely Cause | How to Check / Fix |
|---|---|---|
| **Bedrock `ThrottlingException` / slow or failed calls** | Account Haiku quota too low | Check `journalctl -u pedix-backend -n 100` for `ThrottlingException`. Request a quota increase in **Service Quotas → Amazon Bedrock** (Section 3.2), or temporarily set `PEDIX_PIPELINE=single_onto` (fewer calls per query). |
| **Evidence / sources silently empty** | Qdrant container stopped, collection empty, or retrieval timed out (10 s) | Check logs for **`"node failed"`** or **`"node timed out"`** (`backend/workflow/nodes_parallel.py`). Run `docker ps` and `curl -s http://127.0.0.1:6333/collections/pedix_kb` to verify `points_count > 0`. |
| **CORS error in browser console** | `.env.production` had a non-empty `VITE_API_BASE_URL` or was saved as UTF-16 | Verify `.env.production` is UTF-8 with `VITE_API_BASE_URL=`, run `npm run build`, re-upload to S3, and invalidate `/*`. |
| **`502 Bad Gateway` on `/api/*`** | FastAPI crashed/restarting, or EC2 Public DNS changed after stop/start | Run `sudo systemctl status pedix-backend` and `journalctl -u pedix-backend -n 50`. If healthy on `127.0.0.1:8000`, compare EC2 *Public IPv4 DNS* against CloudFront → **Origins** → `/api/*` origin. |
| **Vietnamese diacritics look broken or fallback font used** | Blocked Google Fonts (`fonts.googleapis.com`) or browser cache | `frontend/index.html` loads **`Be Vietnam Pro`** (400/500/600) specifically for Vietnamese glyphs. Check DevTools → **Network** for blocked `fonts.googleapis.com` / `fonts.gstatic.com` requests. |
| **Chat trace arrives all at once / "Connection lost"** | Nginx buffering enabled | Ensure Nginx `/api/` location has `proxy_buffering off;` and `proxy_read_timeout 300s;`, then `sudo nginx -t && sudo systemctl reload nginx`. |
| **`Request ID expired or not found`** | More than 1 Uvicorn worker | Verify `--workers 1` in `/etc/systemd/system/pedix-backend.service`, then `sudo systemctl daemon-reload && sudo systemctl restart pedix-backend`. |
