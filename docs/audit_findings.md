# Pedix 2.0 — Completeness Audit Report

> **Mode:** Initial audit + targeted repo fixes applied for live blockers (see status column).
> **Scope:** Medical safety, known gaps, security, quality/CI/licences, and UX leftovers.
> **Pending (not started):** Demo video, and any paid eval/ingestion run beyond what `aws_go_live.md` requires.

---

## 1. Summary Findings Table

| # | Item | Severity | Proposed Fix | Effort |
|---|---|---|---|---|
| 1 | **Emergency path (Qdrant down / Bedrock down / timeouts)** — Stage 0 (`OntologyScreen`) runs deterministically with zero LLM/DB calls; parallel nodes wrap errors with safe fallbacks (`nodes_parallel.py:24`); failed Reasoner → `urgent`, failed Critic → unverified + `>= soon`; failed Communicator → deterministic template (`nodes_output.py:148`). | **OK (Verified)** | No blocker. Add an automated integration test simulating Qdrant down during an emergency query if not already covered. | Low (1h) |
| 2 | **No explicit dosing-block regex in `OutputValidator`** — `backend/guardrails/output_validator.py` blocks definite *diagnosis* assertions (EN & VI), not dosing patterns (`mg/kg`, `mL every X hours`). Ontology only stores cautions (never doses). | **should** | Add precision-high dosing-advice warning/block patterns (EN & VI) to `OutputValidator`, tested against benign phrases. | Low (2h) |
| 3 | **Double `create_agent()` instantiation** — both `chat.py` and `chat_stream.py` previously created separate `GraphAgent` instances. | **Fixed** | Added shared `get_agent()` singleton in `backend/agent/orchestrator.py` and wired both routes to it. | Done |
| 4 | **`MemorySaver` is in-process only** — requires `uvicorn --workers 1` (`backend/workflow/agent.py:58`). Restarting the server loses paused clarification cards (gracefully falls back to session history). | **should** | Acceptable for single-instance demo with `--workers 1`. Document clearly; later consider DynamoDB/SQLite checkpointer if scaling horizontally. | Medium (1d) |
| 5 | **No input size limit on chat API models** — `MessageRequest` and `RegisterRequest` previously had no `max_length` on `message`. | **Fixed** | Added `Field(min_length=1, max_length=4000)` to `MessageRequest` and `RegisterRequest`. | Done |
| 6 | **No rate limiting on chat endpoints** — `/api/chat/message`, `/api/chat/register`, and `/api/chat/stream` allow anonymous requests with no throttling. | **blocker** | Add lightweight rate limiting (e.g. `slowapi` or Nginx `limit_req_zone` per IP) before sharing the live link widely. | Low (2h) |
| 7 | **Permissive CORS config** — `backend/api/middleware/cors.py:8` sets `allow_origins=["*"]`, `allow_methods=["*"]`, `allow_headers=["*"]`. | **should** | Read allowed origins from `settings.frontend_url` (plus `http://localhost:5173` for dev) instead of wildcard `*`. Safe today only because CloudFront uses same-origin `/api/*`. | Low (30m) |
| 8 | **PII in logs (email + JWT in URL)** — `backend/api/routes/auth.py:76,91,103,118` logs `req.email` in plaintext; `chat_stream.py:122` accepts `?token=...` in the GET query string (logged by Nginx/CloudWatch and browser history). | **should** | Mask/omit emails in `auth.py` logs; drop unused `?token=` param from `chat_stream.py` (comment on line 123 notes auth already happens at `POST /register`). | Low (1h) |
| 9 | **Prompt injection defence** — Relying on tool-structured LLM outputs, deterministic Stage 0 / rule floor ("only escalate"), and `OutputValidator`. No dedicated input-injection classifier/sanitizer. | **nice** | Keep rule-floor invariant enforced in code; consider flagging obvious override phrases in Stage 1 / Intake tests. | Medium (0.5d) |
| 10 | **Secrets in git history** — Checked filenames only (`git ls-files`, `git log --all --stat` for `.env`, `*.pem`, `key/*`): **0 matches found**. | **OK (Clean)** | Keep `.gitignore` intact. Never commit `.env` or `key/`. | None |
| 11 | **OpenFDA not ported to the graph pipeline** — `OpenFDAClient` is only wired into legacy `agent/orchestrator.py` and `stage3_reasoning.py`. `backend/workflow/nodes_parallel.py:79` (`make_med_safety`) checks ontology cautions only (`stubs.py:35` still mentions OpenFDA). | **should** | Either port `OpenFDAClient` as an optional timeout-wrapped lookup inside `make_med_safety`, or explicitly mark it as legacy-only in docs. | Medium (0.5d) |
| 12 | **Per-node token trace cut** — `backend/workflow/state.py:25` tracks `llm_calls: int` per node, not `input_tokens`/`output_tokens` per node (tokens come only from aggregate Bedrock usage meter). | **nice** | Record per-node token deltas if cost debugging per agent becomes important. | Low (2h) |
| 13 | **A3 13-pair rerun & A1 run status** — `e2e_A3_20261221_merged.json` has **0 `llm_call_errors`** after merging all 13 rerun pairs, but mixes base SHA `098ce95` with patch SHA `da6cfda` (A0/A2 used `d8fa9eb`). `e2e_A1_20261221_124854.json` has 180 runs, **1 `llm_call_errors`**, older SHA `0f4a990`. | **should** | Mark A3 provisional until a clean rerun on a single commit completes (A1 included). Do **not** run paid evals without user approval. | Low (money: ~$2.40 for A1+A3) |
| 14 | **README stale hero numbers** — `README.md:26-27` displays `75% exact urgency` and `$0.002 per case` (from the prior A1 run), while the ablation table notes A1 is pending and A3 is provisional. | **should** | Clarify in the hero table that `75% / $0.002` is the prior A1 (`single_onto`) run, or update to match the current clean/provisional commit once A1/A3 rerun. | Low (15m) |
| 15 | **Local test environment mismatches** — Locally, `pytest` had 5 collection errors (`test_mcp_server.py`, `test_ontology_build.py`, `test_ontology_competency.py`, `test_ontology_hidden_labels.py`, `test_ontology_shacl.py`), and `vitest` crashed under Node `v20.20.2` (`undici/lib/interceptor/decompress.js:78` `bind` error; CI uses Node `22`). | **should** | Use Node 22 locally (e.g. `nvm`) and install full `backend/requirements.txt` + run `python -m ontology.build` before running full local pytest. | Low (30m) |
| 16 | **4 pre-existing ESLint issues** (3 errors, 1 warning; CI runs lint with `continue-on-error: true`). | **nice** | Fix the 3 `react-hooks/set-state-in-effect` errors and 1 `react-hooks/exhaustive-deps` warning, then remove `continue-on-error: true` from `.github/workflows/ci.yml:71`. | Low (1h) |
| 17 | **Licences / NOTICE / Attribution** — Code is MIT (`LICENSE`); `ontology/NOTICE.md` correctly documents WHO CC BY-NC-SA 3.0 IGO, HPO attribution (Gargano et al. 2024), U.S. FDA public domain, and excludes ICD-11 (ND licence). | **OK (Verified)** | Before making the repo public, verify wording in `ontology/NOTICE.md` (already flagged in line 43 as a working note, not legal advice). | Low (15m) |
| 18 | **Mobile & Dark Mode check** — `frontend/index.html` has pre-paint `data-theme` script (prevents light flash); `tailwind.config.js` configures `darkMode: ['selector', '[data-theme="dark"]']` and `margin-mobile` tokens. | **nice** | Do one manual pass on a mobile viewport (~390px) and in dark mode after deploying to CloudFront (especially trace panel, clarification card, and `/ontology`). | Low (30m) |
| 19 | **Live bugs found during Go-Live: `.env` `extra_forbidden` crash & 62-question clarification card** — `Settings` rejected `PEDIX_PIPELINE` / `PEDIX_STAGE0` in `.env`; `pick_questions` had no cap (`2910ab4`) and sorted alphabetically (`bulging fontanelle` asked on a 3-year-old). | **Fixed** | Declared `pedix_pipeline` / `pedix_stage0` in `config.py` + `pipeline_config.py`; capped `pick_questions` at `MAX_QUESTIONS = 3` with symptom-linked + WHO IMCI danger-sign prioritization, age filter (`>=540d` skips fontanelle), deduplication, and clean English phrasing. | Done |

---

## 2. Detailed Notes by Area

### Medical Safety
- **Emergency path with Qdrant/Bedrock down:** Verified in `backend/workflow/nodes_parallel.py`, `nodes_output.py`, and `pipeline_config.py`. Stage 0 (`PEDIX_STAGE0=ontology`, default) is fully deterministic with **zero network or model calls**. All three parallel nodes (`triage_rules`, `evidence`, `med_safety`) are wrapped in `with_timeout(..., fallback)` so a Qdrant outage leaves `evidence: []` (logs `"node failed"`) without blocking the rule floor. If the Communicator LLM fails or times out (30 s), `nodes_output.py:148` falls back to `template_text(...)`.
- **Disclaimer visible:** Confirmed in `WelcomePage.jsx:59` (`t('welcome.footer.disclaimer')`) and `mcp_server/tools.py` (`DISCLAIMER` included in server instructions).
- **No dosing advice:** Ontology stores only contraindications/cautions (`medications.yaml`). `OutputValidator` checks diagnosis assertions (EN & VI) but lacks explicit dosing-pattern checks (item #2 above).
- **Stage 0 behaviour:** `PEDIX_STAGE0=ontology` is default. Unknown values raise `ValueError` at startup (fail-closed, no silent fallback).

### Security Details
- **Authentication:** `get_optional_user` is used on chat routes (anonymous sessions allowed); `get_current_user` protects `/api/profiles`; `get_admin_user` protects `/api/analytics`. Ownership checks exist on `session_id` in `chat.py` and `chat_stream.py`.
- **PII in logs:** `backend/api/routes/auth.py` logs `req.email` verbatim on register/verify/resend/login failures (lines 76, 91, 103, 118). `chat_stream.py:122` defines `token: Optional[str] = Query(None)` even though line 123 documents that it is unused.
- **Git secret hygiene:** Verified filenames only (never opened `.env` or `key/`). No `.env`, `*.pem`, or `key/*` files appear in `git ls-files` or `git log --all --stat`.

### ESLint Leftovers (Verified Exact Output)
Running `npm run lint` in `frontend/` reported **4 problems (3 errors, 1 warning)**:
1. `frontend/src/components/Profiles/ProfileModal.jsx:24:9` — **error** `react-hooks/set-state-in-effect` (`setFormData(...)` in `useEffect`)
2. `frontend/src/pages/ChatPage.jsx:25:30` — **error** `react-hooks/set-state-in-effect` (`setSelectedMessageIndex(...)` in `useEffect`)
3. `frontend/src/pages/ChatPage.jsx:26:6` — **warning** `react-hooks/exhaustive-deps` (missing dependency `messages`)
4. `frontend/src/pages/ProfilesPage.jsx:30:5` — **error** `react-hooks/set-state-in-effect` (`loadProfiles()` in `useEffect`)

### Eval & Ablation Status (Exact JSON Metadata)
- **`e2e_A3_20261221_162708.json`**: 180 runs, **13 `llm_call_errors`**, git `098ce95` (dirty).
- **`e2e_A3_20261221_merged.json`**: 180 runs, **0 `llm_call_errors`** (all 13 pairs replaced from `e2e_A3_rerun_both.json`, `e2e_A3_rerun_en.json`, `e2e_A3_rerun_vi.json`, `e2e_A3_rerun_vi2.json` at git `da6cfda`). Still marked **provisional** because base SHA `098ce95` ≠ `d8fa9eb` (A0/A2).
- **`e2e_A1_20261221_124854.json`**: 180 runs, **1 `llm_call_errors`**, git `0f4a990` (dirty). Pending clean rerun on the same commit as A0/A2/A3.

---

## 3. Pending (Do Not Start Without User Approval)
- **Demo video** recording/editing.
- **Any paid Bedrock/eval/ingestion run** beyond what is needed in `docs/aws_go_live.md` (clean single-commit A1/A3 rerun is optional and ~$2.40 total).
