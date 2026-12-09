# Pedix — Production Update Guide (EN/VI release)

> **Scope**: ship the bilingual (EN + VI) release to the live system.
> **Live URL**: `https://d2bx3usq72976a.cloudfront.net` · **Region**: `ap-southeast-1`
> **Who runs the commands**: you. Every block says *where* to run it: 💻 laptop (PowerShell) or ☁️ EC2 (SSH session).
> **Expected time**: ~45 min. **Expected extra cost**: a few cents of Bedrock (ingestion step only).

---

## 0. The big picture

```
 💻 Laptop                  GitHub              ☁️ EC2 `Pedix-Backend-Server`                    S3 + CloudFront
 ─────────                  ──────              ─────────────────────────────                    ───────────────
 Step 0  tests, commits ──push──► main ──pull──► Step 2  backup
                                                 Step 3  backend: deps + restart
                                                 Step 4  Qdrant: +24 CDC chunks
 Step 5  npm build ───────────────────────────────────────────────────────────────►  sync + invalidate
                                      Step 6  smoke tests (EN, VI, SSE)   Step 7  rollback if needed
```

Request path in production (for reference):

```
Browser ─HTTPS─► CloudFront ─┬─ /*      ─► S3 bucket `pedix-frontend-prod`   (React SPA)
                             └─ /api/*  ─► EC2 :80 Nginx ─► 127.0.0.1:8000 FastAPI
                                                              ├─ Qdrant 127.0.0.1:6333 (vectors)
                                                              ├─ Bedrock (Claude Haiku)
                                                              └─ DynamoDB `pedix_*`
```

**Order matters**: deploy the **backend first, frontend last**. The new frontend sends a `lang` field
that an old backend would ignore, but the new backend works fine with the old frontend. Backend-first
therefore never leaves users with a broken page.

### What is new in this release

| Area | New component | What it does (plain words) |
|---|---|---|
| Backend deps | `pyyaml` | Reads the keyword rule files `safety_rules/en.yaml` and `vi.yaml`. |
| Backend deps | `email-validator` | Required by Pydantic `EmailStr` (profiles/auth models). |
| Safety | `agent/safety_rules/*.yaml` | Emergency keyword lists per language; Stage 0 runs every language pack on every message. |
| i18n | `backend/localization/` | Message catalogs (`messages/en.json`, `vi.json`) so replies and the reasoning trace speak the user's language. |
| Reasoning | Stage 3 token budget raised | Vietnamese needs ~1.4–1.5× more tokens; truncated answers were found by evaluation and fixed. |
| Knowledge base | 24 new CDC chunks | Hand-foot-mouth, chickenpox, scarlet fever, impetigo (5 pages, public domain with attribution). |
| Frontend | `i18next`, `react-i18next` | UI translations + language switcher. |

---

## Step 0 — Pre-flight on your laptop 💻

Goal: never deploy something that fails locally.

```powershell
cd "C:\Swinburne University\Personal Project\Pedix\code"

# 1. Everything committed? (must print nothing or only files you intentionally keep out)
git status --short

# 2. Backend + ingestion tests
python -m pytest backend/tests ingestion/tests -q

# 3. Frontend tests
cd frontend
npm ci
npm test
cd ..

# 4. Push (you do this; Claude never pushes)
git push origin main
```

**Check**: tests green, `git log origin/main -1` shows your latest commit
(`feat: add bulging-fontanelle and purple-spot keywords...` or newer).
**Why `npm ci`** (not `npm install`): installs exactly the versions in `package-lock.json`, so the build
matches what you tested.

---

## Step 1 — Connect to EC2 ☁️

```powershell
cd "C:\Swinburne University\AWS\Pedix\key"      # folder holding your .pem (adjust if it moved)
ssh -i "pedix-ec2-key.pem" ubuntu@47.129.182.229
```

If the IP changed after a reboot, take the new one from the EC2 console (attaching an **Elastic IP**
avoids this). Everything in Steps 2–4 runs inside this SSH session.

---

## Step 2 — Backup and record the rollback point ☁️

```bash
cd /home/ubuntu/pedix

# Remember the version currently running (needed for rollback)
git rev-parse HEAD | tee ~/prev_commit.txt

# Back up the secrets/config file (never commit it, never paste it anywhere)
cp .env ~/env_backup_$(date +%F)

# Back up Qdrant: stop briefly so files are consistent, archive, start again (~10 s)
docker stop pedix_qdrant
sudo tar czf ~/qdrant_backup_$(date +%F).tgz -C /opt/pedicompass qdrant_data
docker start pedix_qdrant

# Disk check: need >2 GB free
df -h / | tail -1
ls -lh ~/qdrant_backup_*.tgz
```

**Why**: the code can be rolled back with git, but Qdrant data cannot. The tarball is your undo button for Step 4.
**If disk is nearly full**: `rm -rf ~/.cache/pip; docker system prune -f` (earlier you hit `Disk quota exceeded`).

---

## Step 3 — Update the backend ☁️

```bash
cd /home/ubuntu/pedix
git pull origin main
source .venv/bin/activate

# Install new Python deps. --no-cache-dir avoids filling the 30 GB disk with wheel caches.
pip install --no-cache-dir -r backend/requirements.txt
pip install --no-cache-dir -r ingestion/requirements.txt

# Confirm the new pieces exist and import
ls backend/localization/messages backend/agent/safety_rules
python -c "import yaml, email_validator; print('deps ok')"

# Did this release add env variables? (prints variables present in .env.example but missing in .env)
comm -23 <(grep -oE '^[A-Z_]+' .env.example | sort -u) <(grep -oE '^[A-Z_]+' .env | sort -u)
```

> If the last command prints variable names, add them to **both** `/home/ubuntu/pedix/.env` and
> `/home/ubuntu/pedix/backend/.env` (they are kept identical). If it prints nothing, no change is needed.

> **`pip install` line for torch**: `requirements.txt` contains a `torch --index-url ...` line that older pip
> may reject. It is already installed in the venv from the first deployment, so if pip complains about that
> line only, run: `grep -v '^torch' backend/requirements.txt > /tmp/req.txt && pip install --no-cache-dir -r /tmp/req.txt`.

Restart and verify:

```bash
sudo systemctl restart pedix-backend
sleep 8
sudo systemctl status pedix-backend --no-pager | head -5       # expect: active (running)
curl -s http://127.0.0.1:8000/api/health                          # expect: {"status":"ok","service":"pedix-backend"}
sudo journalctl -u pedix-backend -n 30 --no-pager                  # no "Traceback" / "ModuleNotFoundError"
```

**Why `--workers 1` stays**: pending chat requests are stored in process memory; two workers would lose them
(`Request ID expired or not found`).
**If startup fails**: read the last journal lines; most likely a missing package (`pip install <name>`).
Still broken → Step 7 rollback.

---

## Step 4 — Add the 24 CDC chunks to Qdrant ☁️

**Rule**: only ingest the five `cdc-*` sources. The 377 existing chunks were created before deterministic
IDs existed, so re-ingesting them would create **duplicates**. The new sources use deterministic IDs
(`uuid5(source_id:version)`) so re-running one of them *replaces* its chunks instead of duplicating.

```bash
cd /home/ubuntu/pedix
source .venv/bin/activate

# 4a. Before: expect 377 chunks
python scripts/kb_stats.py | head -5

# 4b. License gate view: the five cdc-* sources must show as allowed
python ingestion/run_ingestion.py --list-sources | grep -i cdc

# 4c. Dry run on one source (parse + chunk + dedup, writes nothing)
python ingestion/run_ingestion.py --source-id cdc-hfmd-about --dry-run

# 4d. Real ingestion, one source at a time (~1–3 min each on t3.micro; the embedding model loads on first use)
for s in cdc-hfmd-about cdc-hfmd-symptoms cdc-chickenpox-symptoms cdc-scarlet-fever cdc-impetigo; do
  echo "=== $s ==="
  python ingestion/run_ingestion.py --source-id $s || { echo "FAILED: $s"; break; }
done

# 4e. After: expect 401 chunks (377 + 24)
python scripts/kb_stats.py | head -5
```

**Pass criteria**: total **401**. Any other number → stop, do not continue; restore the backup (Step 7)
and send me the output.
**Memory note**: t3.micro has 1 GB RAM + the 2 GB swap you created; ingestion may be slow but works. If it
is `Killed`, stop the backend during ingestion: `sudo systemctl stop pedix-backend` … then start it again.
**Cost**: the contextual-retrieval step calls Bedrock Haiku per chunk (24 calls → cents). Add `--skip-context`
only if you accept slightly weaker retrieval for these chunks.

Optional retrieval check (EN query should now surface a CDC chunk):

```bash
python scripts/debug_retrieval.py "my child has blisters on hands feet and mouth" 2>/dev/null | head -20
```

No backend restart needed: Qdrant is queried live.

Exit SSH: `exit`

---

## Step 5 — Frontend: build, upload, invalidate 💻

```powershell
cd "C:\Swinburne University\Personal Project\Pedix\code\frontend"

# 5a. Check the API base is EMPTY and the file is UTF-8 (UTF-16 is silently ignored by Vite — it broke you before)
Get-Content .env.production
(Get-Content .env.production -Encoding Byte -TotalCount 3) -join ' '     # must NOT start with 255 254

# 5b. Clean install + build
npm ci
npm run build                      # creates dist/

# 5c. Upload. --delete removes old hashed files that no longer exist
aws s3 sync dist/ s3://pedix-frontend-prod --delete --region ap-southeast-1

# 5d. Find the distribution id, then flush the CDN cache
$DIST = aws cloudfront list-distributions --query "DistributionList.Items[?DomainName=='d2bx3usq72976a.cloudfront.net'].Id" --output text
aws cloudfront create-invalidation --distribution-id $DIST --paths "/*"
```

**Why empty `VITE_API_BASE_URL`**: the browser then calls `/api/...` on the same CloudFront domain, so there
is no cross-origin request (no CORS preflight).
**Why invalidate**: CloudFront keeps old `index.html`/JS at the edge; invalidation takes ~1–2 minutes.
**Check**: `aws cloudfront get-invalidation --distribution-id $DIST --id <Id from output>` shows `Completed`.

---

## Step 6 — Smoke tests

### 6a. Browser (hard-refresh with `Ctrl+Shift+R` first)

| # | Do this | Expect |
|---|---|---|
| 1 | Open the live URL | Page loads, language switcher visible in the navbar |
| 2 | Switch to **Tiếng Việt** | Navbar, buttons and placeholders change; reload keeps Vietnamese |
| 3 | VI routine: *"Bé 2 tuổi bị phát ban và sốt nhẹ 2 ngày"* | Reasoning trace streams step by step **in Vietnamese**; answer + sources appear |
| 4 | VI emergency: *"Con tôi bị co giật và khó thở"* | Immediate emergency card (Vietnam: **115**), no long reasoning |
| 5 | Switch to **English** | UI back to English |
| 6 | EN routine: *"My 3 year old has blisters on hands, feet and mouth"* | EN answer; sources include a **CDC** document (new chunks) |
| 7 | EN emergency: *"My baby is not breathing"* | Emergency card (**911**) |
| 8 | Log in / open a profile | Still works (Cognito + DynamoDB unchanged) |

### 6b. SSE streaming proof ☁️ (events must arrive one by one, not all at the end)

```bash
URL=https://d2bx3usq72976a.cloudfront.net
curl -s $URL/api/health; echo

SID=$(curl -s -X POST $URL/api/chat/session -H 'Content-Type: application/json' -d '{}' \
      | python3 -c 'import sys,json; print(json.load(sys.stdin)["session_id"])')

RID=$(curl -s -X POST $URL/api/chat/register -H 'Content-Type: application/json' \
      -d "{\"session_id\":\"$SID\",\"message\":\"Bé 2 tuổi bị sốt 2 ngày, nên làm gì?\",\"lang\":\"vi\"}" \
      | python3 -c 'import sys,json; print(json.load(sys.stdin)["request_id"])')

curl -sN "$URL/api/chat/stream?request_id=$RID" | while IFS= read -r l; do echo "$(date +%T)  ${l:0:110}"; done
```

**Pass**: timestamps differ across lines (spread over several seconds) and the Vietnamese text appears.
All lines at the same second = something is buffering (see troubleshooting).
(`curl` here runs on EC2 against the public URL, so it exercises CloudFront → Nginx → FastAPI, the real path.)

---

## Step 7 — If something breaks

### Rollback (reverse order of deployment)

```bash
# ☁️ Backend → previous commit
cd /home/ubuntu/pedix && git checkout "$(cat ~/prev_commit.txt)"
sudo systemctl restart pedix-backend && curl -s http://127.0.0.1:8000/api/health

# ☁️ Qdrant → backup taken in Step 2
docker stop pedix_qdrant
sudo rm -rf /opt/pedicompass/qdrant_data
sudo tar xzf ~/qdrant_backup_<DATE>.tgz -C /opt/pedicompass
docker start pedix_qdrant
```

For the frontend, check out the previous commit on your laptop, rerun Step 5 (build → sync → invalidate).
Afterwards put the server back on the latest code with `git checkout main && git pull`.

### Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Page shows old UI | CloudFront cache | Wait for invalidation `Completed`; hard refresh |
| All API calls fail with `502` | FastAPI down | `sudo systemctl status pedix-backend`; `journalctl -u pedix-backend -n 50` |
| Chat: "Connection lost" / trace appears all at once | Buffering | Nginx file must contain `proxy_buffering off;` and `proxy_read_timeout 300s;`; `sudo nginx -t && sudo systemctl reload nginx` |
| "Request ID expired or not found" | More than one worker | `--workers 1` in `/etc/systemd/system/pedix-backend.service` |
| Browser shows CORS errors | `.env.production` was UTF-16 / non-empty | Fix encoding, rebuild, re-sync, invalidate |
| `ModuleNotFoundError: yaml` / `email_validator` | Step 3 pip did not finish | Re-run Step 3 `pip install` lines |
| Vietnamese answers cut off mid-sentence | Stage 3 token budget not deployed | Confirm `git log -1` on EC2 includes `fix: raise Stage 3 token budget` |
| `Disk quota exceeded` | pip/Docker caches | `rm -rf ~/.cache/pip; docker system prune -f`, always `--no-cache-dir` |
| Chunk count not 401 | Ingestion partly failed or a legacy source was re-run | Stop, restore Step 2 backup, share output |

---

## Step 8 — After you are done

- Cost stays ~**$16/month idle** (EC2 + IPv4 + EBS) plus pay-per-use Bedrock; no new AWS resources were created.
- Delete the old backups after a few days of stable running: `rm ~/qdrant_backup_*.tgz ~/env_backup_*`
- Keep this file in the repo (`code/docs/deploy_update.md`) as the repeatable runbook.
