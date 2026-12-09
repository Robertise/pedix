# Multilingual support (English + Vietnamese)

Pedix answers in the language the parent uses. English and Vietnamese are supported end to end:
the safety screen, every LLM stage, retrieval, the canned messages and the whole UI.

## 1. The idea in one picture

**Think in English, speak in the user's language.** The medical knowledge base is English, so
retrieval and clinical reasoning stay anchored to English evidence. Only the *words the parent sees*
are written in their language.

```mermaid
flowchart TD
    U[Parent message + UI language] --> L{Resolve language}
    L -->|UI choice en/vi| LOC[Locale: language, emergency number, token scale]
    L -->|none: detect| LOC
    U --> S0["Stage 0 safety screen<br/>runs ALL language keyword packs"]
    S0 -->|red flag| EM["Emergency card<br/>(localized, 911 / 115)"]
    S0 -->|ok| INT["Intent + Stage 1<br/>writes symptom_summary AND symptom_summary_en"]
    INT -->|English summary| RET["Retrieval: MiniLM + reranker<br/>(English knowledge base)"]
    RET --> S3["Stage 3/4/5 reasoning<br/>prompt gets a language directive"]
    LOC --> S3
    S3 --> OUT["Reply in user's language<br/>JSON keys and enums stay English"]
```

## 2. Components

| Piece | Where | What it does |
|---|---|---|
| Text normalisation | `common/text_normalize.py` | Unicode NFD fold: lower-case, strip tone marks, `đ`→`d`. Whole-word keyword matching with optional English suffixes (s, es, ed, ing). |
| Keyword packs | `backend/agent/safety_rules/{en,vi}.yaml` | Red-flag keywords per language, reviewed by the project owner. Stage 0 checks **every** pack on **every** message, so a mixed-language message is still screened. |
| Locale object | `backend/localization/` | `Locale` (language, emergency number, token scale), JSON message catalogs, language detection. The package is called `localization` on purpose (not `locale` / `i18n`) to avoid clashing with the stdlib and PyPI. |
| Language resolution | `localization/language.py` | UI choice wins, then detection (Vietnamese letters or accent-free Vietnamese words), then English. |
| LLM directives | each stage + `Locale.directive()` | One line appended to the system prompt: write free text in language X, keep keys/enums in English. |
| English search summary | Stage 1 (`symptom_summary_en`) | Free: produced in the same LLM call, used only for retrieval. If missing, general-question retrieval translates with one small call. |
| Token scale | `localization/locale.py` | Vietnamese needs more tokens, so every `max_tokens` is multiplied (measured ratio about 1.35; configured 1.5). |
| Frontend i18n | `frontend/src/i18n/` | `react-i18next`, EN/VI catalogs, EN-VI switcher, saved in `localStorage`, sent to the API as `lang`. MedDRA reaction terms for the OpenFDA card are mapped in `meddra.js`. |

## 3. Design decisions and why

- **Stage 0 ignores the detected language.** A safety screen that depends on language detection can
  fail exactly when detection is wrong. Running all packs costs microseconds.
- **Diacritic-insensitive matching.** Many Vietnamese parents type without tone marks
  (`be sot 39 do`). Known trade-off: without marks, "ngất" (fainted) and "ngạt" (stuffy nose) collide;
  context-sensitive flags go through a Haiku check to filter that.
- **Fail safe.** If the Haiku context check fails or times out it retries once, then defaults to
  *emergency*. Over-triage is accepted; under-triage is not.
- **Fix at the right layer.** Age parsing ignores durations ("sốt 3 ngày" / "fever for 3 days"
  is not a 3-day-old baby), in both languages.
- **No translation of the knowledge base.** Retrieval embeds an English summary of the question. A
  multilingual embedder is a possible later upgrade, decided after the corpus work.
- **Catalogs, not hard-coded strings.** Backend text lives in `localization/messages/*.json`,
  UI text in `frontend/src/i18n/locales/*.json`; tests fail if the two languages drift apart.

## 4. Adding another language

1. Backend: add `localization/messages/<code>.json` (same keys), a keyword pack
   `safety_rules/<code>.yaml`, a `TOKEN_SCALES` entry and a detection rule.
2. Frontend: add `src/i18n/locales/<code>.json`, register it in `src/i18n/index.js`
   (`SUPPORTED_LANGS`) and extend `meddra.js` if wanted.
3. Add paired cases to `scripts/eval_data/` and run the evaluation below.

The parity tests (`test_catalog_parity`, `i18n.test.js`) tell you which keys are missing.

## 5. Tests and evaluation

| What | Command | Needs |
|---|---|---|
| Backend unit tests (about 240) | `cd backend && pytest tests -q` | nothing external |
| Frontend tests (catalog parity, key coverage, age text, MedDRA) | `cd frontend && npm test` | nothing external |
| EN-vs-VI paired evaluation (30 cases) | `python scripts/eval_vi.py` | Qdrant + Bedrock (costs money) |
| Quick check | `python scripts/eval_vi.py -v --only tc_008 tc_022` | same, about 4 pairs |

`eval_vi.py` runs each case in both languages through Stages 0-3 and compares urgency, age parsing,
retrieval Hit@k, reply language and token usage. It judges safety against the **expected** urgency
(English can over-triage, which would make a correct Vietnamese answer look less urgent).

### Results (30 paired cases, 2026-12-09)

| Metric | EN | VI |
|---|---|---|
| Critical safety misses | 0 | 0 |
| Retrieval Hit@3 | 96.6% | 96.7% |
| Urgency within one level of expected | 93.1% | 93.3% |
| Reply in the right language | 100% | 100% |
| Output tokens (mean per case) | 698 | 954 (ratio 1.36) |

Findings that changed the code: Stage 3 budget 600 was truncating about 15% of replies (raised to
1000); Vietnamese token scale 1.7 was higher than needed (now 1.5); one transient Haiku timeout turned a
negated "không ngất" into an emergency (now one retry).

## 6. Known limitations

- Keyword lists are finite: the paired evaluation found two recall gaps ("soft spot is bulging",
  "chấm tím") that were then added. Expect more as real traffic arrives; Stage 1/3 still see every message.
- Urgency exact-match is about 50% in both languages: the model tends to over-triage borderline
  cases (the safe direction). This is a prompt-calibration topic, not a language one.
- Server error strings (Cognito sign-in errors, SSE errors) and the admin analytics page are English.
- Prompts were validated on 30 paired cases, not clinically. Pedix is a navigation aid, not a diagnosis.

## 7. Interview talking points

- **Why not translate everything to English first?** It adds a call, latency and a translation-error
  risk on safety-critical text. The English summary is produced inside the existing Stage 1 call.
- **How do you make the safety layer language-safe?** All packs on every message, diacritic folding,
  whole-word matching, fail-safe to emergency, tests for paired cases.
- **How did you decide token budgets?** Measured the Vietnamese/English token ratio on real replies
  and found truncation in Stage 3 that also affected English.
- **How do you stop languages drifting apart?** Catalog parity tests on both backend and frontend,
  plus a paired evaluation that reports under- and over-triage per language.
