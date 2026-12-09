# Pedix — Production Update Guide (EN/VI release)

> **Scope**: ship the bilingual (EN + VI) release to the live system.
> **Live URL**: `https://d2bx3usq72976a.cloudfront.net` · **Region**: `ap-southeast-1`
> **Who does the work**: you. Each step is marked **🖱️ AWS Console** (click in the browser) or **⌨️ Terminal** (a few unavoidable commands, on your 💻 laptop or in the ☁️ EC2 terminal that you open from the console).
> Only the things AWS has no button for (build the frontend, `git pull`, `pip install`, ingestion) use commands.
> **Expected time**: ~45 min. **Expected extra cost**: a few cents of Bedrock (ingestion step only).

---

## 0. The big picture

```
 💻 Laptop                  GitHub              ☁️ EC2 `Pedix-Backend-Server`                    S3 + CloudFront
 ─────────                  ──────              ─────────────────────────────                    ───────────────
 Step 0  tests, commits ──push──► main ──pull──► Step 2  backup (EBS snapshot, console)
                                                 Step 3  backend: deps + restart
                                                 Step 4  Qdrant: +24 CDC chunks
 Step 5  npm build ───────────────────────────────────────────────────────────────►  upload (console) + invalidate (console)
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

## Step 0 — Pre-flight on your laptop ⌨️

Goal: never deploy something that fails locally.

```powershell
cd "C:\Swinburne University\Personal Project\Pedix\code"

# 1. Everything committed? (must print nothing or only files you intentionally keep out)
git status --short

# 2. Backend and ingestion tests: run them as TWO separate commands.
#    Both folders contain a `tests/__init__.py`, so pytest sees two packages named `tests`
#    and fails with "No module named 'tests.test_ingestion_v2'" if you combine them.
python -m pytest backend/tests -q
cd ingestion; python -m pytest tests -q; cd ..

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

## Step 1 — Open a terminal on the EC2 server 🖱️

No SSH key or PowerShell needed:

1. Sign in to the **AWS Console**, and in the top-right region selector choose **Asia Pacific (Singapore) `ap-southeast-1`**.
2. Go to **EC2 → Instances**. Select **`Pedix-Backend-Server`**. Check *Instance state* = **Running** and *Status check* = **2/2 checks passed**.
3. Click **Connect** (top right) → tab **EC2 Instance Connect** → *Username* `ubuntu` → **Connect**. A browser terminal opens.
   - If it refuses to connect, use the **Session Manager** tab → **Connect** instead (the instance role already allows it), then type `sudo -iu ubuntu` to become the `ubuntu` user.
4. Note the *Public IPv4 address* on the instance page. If it differs from `47.129.182.229` the instance was restarted; that is fine here (CloudFront uses the DNS name) but update the CloudFront origin if the **Public IPv4 DNS** changed (see Troubleshooting). Allocating an **Elastic IP** (EC2 → Elastic IPs) avoids this in future.

Steps 3 and 4 below run in this browser terminal. Paste with `Ctrl+Shift+V`.

---

## Step 2 — Back up before changing anything

### 2a. Snapshot the server disk 🖱️
The disk holds the code, `.env` and all Qdrant data, so one snapshot covers everything.

1. **EC2 → Elastic Block Store → Volumes**. Select the 30 GiB volume whose *Attached instance* is `Pedix-Backend-Server`.
2. **Actions → Create snapshot**. Description: `pedix-before-en-vi-release`. **Create snapshot**.
3. **EC2 → Snapshots**: wait until *Snapshot status* = **Completed** (a few minutes; the first snapshot is the slowest). Do not continue until it is Completed.

### 2b. Note the current version ⌨️ (EC2 terminal)
```bash
cd /home/ubuntu/pedix && git rev-parse HEAD | tee ~/prev_commit.txt
cp .env ~/env_backup_$(date +%F)
df -h / | tail -1          # need > 2 GB free
```

**Why**: git can roll the code back, but Qdrant data cannot; the snapshot is your undo button for it.
**If disk is nearly full**: `rm -rf ~/.cache/pip; docker system prune -f` (you hit `Disk quota exceeded` before).

---

## Step 3 — Update the backend ⌨️ (EC2 terminal from Step 1)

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

## Step 4 — Add the 24 CDC chunks to Qdrant ⌨️ (same EC2 terminal)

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

Close the browser terminal tab when finished.

---

## Step 5 — Frontend: build, upload, invalidate

### 5a. Build on your laptop ⌨️ (PowerShell; AWS cannot build for you)
```powershell
cd "C:\Swinburne University\Personal Project\Pedix\code\frontend"
Get-Content .env.production        # must show exactly: VITE_API_BASE_URL=   (empty value)
npm ci
npm run build                      # creates the dist\ folder
```
**Check the file encoding**: open `.env.production` in VS Code; the status bar (bottom right) must say **UTF-8**. UTF-16 is silently ignored by Vite and breaks the API address (it did before).
**Why empty `VITE_API_BASE_URL`**: the browser then calls `/api/...` on the same CloudFront domain, so no CORS.

### 5b. Upload to S3 🖱️
1. **S3 → Buckets → `pedix-frontend-prod`**.
2. Click **Upload → Add files** and select **`dist\index.html`** and any other loose files in `dist` (e.g. icons); then **Add folder** and select **`dist\assets`** (and any other folder inside `dist`). Do **not** upload the `dist` folder itself, only what is inside it, so `index.html` ends up at the bucket root.
3. **Upload** → wait for *Succeeded*.
4. Optional cleanup (not urgent): old hashed files in `assets/` are harmless leftovers. Delete them later by sorting the `assets/` folder by *Last modified*, selecting those older than today, then **Delete**.
5. Verify: the bucket root shows `index.html` with *Last modified* = now.

### 5c. Clear the CDN cache 🖱️
1. **CloudFront → Distributions**, open the one with domain **`d2bx3usq72976a.cloudfront.net`**. Confirm *Last modified* is not "Deploying".
2. Tab **Invalidations → Create invalidation**. Object paths: `/*` → **Create invalidation**.
3. Wait until *Status* = **Completed** (about 1–2 min).

**Why invalidate**: CloudFront keeps the old `index.html` and JS at its edge servers; invalidation forces them to fetch the new files from S3.

---

## Step 6 — Smoke tests 🖱️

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

### 6b. Prove the reasoning trace really streams (browser DevTools)
1. On the live site press **F12 → Network** tab, tick **Disable cache**.
2. Send the Vietnamese question *"Bé 2 tuổi bị sốt 2 ngày, nên làm gì?"*.
3. In the request list click the one named **`stream?request_id=...`** → **EventStream** tab (or *Response*).
4. **Pass**: messages appear one by one over several seconds (see the *Time* column) and the Vietnamese answer arrives at the end. Everything arriving at once, after a long wait = something is buffering (see Troubleshooting).
5. Also check the `register` request returned **200** and the request URL starts with your CloudFront domain (no `execute-api` address).

### 6c. Health check in the console 🖱️
- **EC2 → Instances**: *Status check* **2/2 passed**.
- **EC2 → Instance → Monitoring**: CPU not stuck at 100% (t3.micro can burst during ingestion; it should settle).
- Optional sanity: open `https://d2bx3usq72976a.cloudfront.net/api/health` in a new tab; you should see `{"status":"ok","service":"pedix-backend"}`.

---

## Step 7 — If something breaks

### Rollback (reverse order of deployment)

```bash
# ☁️ Backend → previous commit
cd /home/ubuntu/pedix && git checkout "$(cat ~/prev_commit.txt)"
sudo systemctl restart pedix-backend && curl -s http://127.0.0.1:8000/api/health

```

Qdrant data cannot be rolled back with git; use the disk snapshot below.

**Full disk rollback via console (if the server is badly broken)**: EC2 → **Snapshots** → select `pedix-before-en-vi-release` → **Actions → Create volume from snapshot** (same Availability Zone as the instance). Then stop the instance, **detach** the current root volume, **attach** the new volume as `/dev/sda1`, and start the instance. (Keep the old volume until the new one is verified, then delete it.)

For the frontend, check out the previous commit on your laptop and repeat Step 5 (build → upload → invalidate).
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
| `/api/*` returns 502/504 but the service is running | EC2 Public DNS changed after a restart, so CloudFront points to an old address | EC2 → copy the new *Public IPv4 DNS* → CloudFront → distribution → **Origins** → `EC2-Backend-Origin` → **Edit** → paste it as *Origin domain* → Save; wait for *Deployed* |
| Browser cannot reach the API at all, health URL times out | Security group lost port 80 | EC2 → instance → **Security** tab → `pedix-ec2-sg` → **Edit inbound rules**: HTTP 80 from `0.0.0.0/0` must exist |
| Chunk count not 401 | Ingestion partly failed or a legacy source was re-run | Stop, restore Step 2 backup, share output |

---

## Step 8 — After you are done

- Cost stays ~**$16/month idle** (EC2 + IPv4 + EBS) plus pay-per-use Bedrock; no new AWS resources were created.
- Delete the snapshot after a few days of stable running (**EC2 → Snapshots → Actions → Delete**); snapshots cost a few cents per month. Also `rm ~/env_backup_*` on the server.
- Check **Billing → Bills** in a few days: no new service lines should appear.
- Keep this file in the repo (`code/docs/deploy_update.md`) as the repeatable runbook.
