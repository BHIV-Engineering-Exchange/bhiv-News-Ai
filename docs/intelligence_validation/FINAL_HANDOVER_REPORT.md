# FINAL_HANDOVER_REPORT.md — BHIV-SAM-GUP-AIML-01

- **Assignment:** BHIV-SAM-GUP-AIML-01 — Samachar & Guptachar Intelligence Validation
- **Owner:** Tanishka Rajkiran Vinodiya · **Accountable Lead:** Ganesh · **Security Coordination:** Ishan Shirode
- **Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`
- **Branch:** `tanishka/intelligence-validation-dec2026` (base commit `31382ba54000be764b40b0f368ff1780d8a389c1` from `origin/main`)
- **Original branch preserved:** `tanishka/samachar-validation` (`435af73eefb2341dee16d8ed2451cac98ac7b082`)
- **Date:** 19 December 2026
- **Commit / Push Status:** **UNCOMMITTED** (awaiting explicit user approval)

> **Missing Primary Source Document:** `BHIV_Tanishka_Intelligence_Validation_Task.pdf` is **not** present in the repository workspace. PDF-based cross-checking remains **PENDING**; no PDF-only acceptance criteria were fabricated.

---

## 1. Completed Work

- Audited repository architecture, git worktrees (`audit/samachar-qcg-p0-fixes` at `df4c199` read-only), ingestion pipelines, AI/ML models, Guptachar security boundaries, Quantum Bridge, retrieval engine, dashboard telemetry, and multimodal adapters.
- Installed missing local `.venv` packages: `pypdf==5.4.0`, `python-docx==1.2.0`, `langdetect==1.0.9`, `cryptography==51.0.1`, and `en_core_web_sm==3.8.0`.
- Built 100-case synthetic benchmark (`evaluation_dataset.jsonl`, `DATASET_CARD.md`, `LABELING_GUIDELINES.md`, reproducible `run_evaluation.py`).
- Produced all 14 required reports + `evaluation_results.json` under `docs/intelligence_validation/`.
- Applied 16 bounded, backward-compatible code/test changes (see `git diff --stat`), including **DEF-SEC-01**, **DEF-SEC-02**, **DEF-SEC-03**, **DEF-SEC-04**, and **DEF-SEC-07**.
- Verified `blackhole-frontend` production build (`npm ci`, `prisma generate` v6.19.2, `tsc --noEmit` 0 errors, `next build` exit `0`, **`25` app routes / `27/27` static pages generated**).

## 2. Verified Test Results (Independent Pre-Commit Run)

- **Pytest (15 files, `PYTHONPATH=unified_tools_backend`, synthetic `JWT_SECRET`, test-only `SAMACHAR_ENABLE_DEMO_LOGIN=true`):** **`142 passed, 0 failed, 28 warnings` (`26.07s`)**
- **`test_truth_intelligence.py`:** **`7/7 passed` (exit `0`)**
- **Combined total:** **`149 passed, 0 failed`**
- **File adapters re-verified:** `TXT`, `MD`, `JSON`, `CSV`, `DOCX` (paragraph+table, empty/corrupt negative), `PDF` (valid 1-page, empty/corrupt negative), `Satellite` envelope.
- **Live HTTP (`api/samachar_api.py` `ThreadingHTTPServer`):** `200` valid (deduplicated summary), `400` empty / non-string / bad JSON, `404` wrong route.
- **`git diff --check`:** exit `0` (zero whitespace/conflict issues).
- **Secret scan on `git diff`:** clean (only removed hardcoded `"uniguru-dev-key-2025"` string; no real secrets added).

## 3. Evaluation Methodology & Verified Metrics (`n=100` synthetic)

Dataset breakdown: `public_news=25`, `synthetic_restricted=15`, `duplicates=10`, `malformed=10`, `conflicting=10`, `multilingual=10`, `multimodal_docs_geo=10`, `search_retrieval=10` (100 unique IDs).

| Metric | Result | Notes |
| --- | --- | --- |
| `ClassificationEngine` (`n=25`) | `Acc=1.0000`, `Macro F1=1.0000` | Rule-based; controlled handcrafted English set |
| `EntityExtractor` (`en_core_web_sm`, `has_ner=True`, `n=25`) | Loc **`F1=0.8571`** (`P=0.9231, R=0.8000`); Org **`F1=0.6000`** (`P=0.7500, R=0.5000`); Date `F1=0.0769` (metadata backfill); All **`F1=0.5135`** | Baseline with `spacy.blank("en")` was `F1=0.0377` (`0/15` loc, `0/12` org) |
| `sentiment.analyze` (`n=25`, word-boundary regex) | Polarity `Acc=0.8400, Macro F1=0.8312`; Tone `Acc=0.9600, Macro F1=0.9589` | Eliminated `"Hyderabad"`/`"bad"` and `"enterprise"`/`"rise"` substring false positives |
| `summarizer.summarize_short` (`n=25`) | Lexical faithfulness `1.0000` (`0.020 ms`) | Extractive fallback only (Uniguru env vars unset) |
| Guptachar boundary (`RES-001`–`RES-015`) | **`15/15 PASS`** | Fail-closed on explicit, nested, missing, invalid, low-truth, outer-override, and `GUP-` trace cases |
| Duplicates (`DUP-001`–`DUP-010`) | `6/10` raw trimmed SHA-256 · **`9/10` canonical** (`normalize_dedup_key`) | `DUP-003` preserves RFC 3986 case-sensitive URL paths |
| Malformed (`MAL-001`–`MAL-010`) | **`9/10 PASS`** | Only `MAL-003` (missing title/source silently processed) open |
| Conflicting (`CON-001`–`CON-010`) | **`7/10 PASS`** | Up from `5/10`; `CON-005`, `CON-007`, `CON-008` open |
| Multilingual (`ML-001`–`ML-010`) | `10/10` no-crash, `3/10` non-`Unclassified`, `0/10` entities | English-only rules & model |
| Multimodal / Docs / Geo (`MM-001`–`MM-010`) | **`9 PASS, 1 BLOCKED, 0 FAIL`** | Blocked: `MM-010` (`VISION_RUNTIME_URL` unconfigured) |
| Search / Retrieval (`RET-001`–`RET-010`) | **`10/10 exact`**, `P@5=1.0`, `R@5=1.0` (`n=8` defined), `tz_bug=False` | Zero restricted leaks with `public_only=True` |
| `NewsIntelligenceService` latency (`n=25`) | Mean **`11.904 ms`**, max `21.196 ms` | With real `en_core_web_sm` |

## 4. Security Defect Status (Honest Distinction)

| ID | Status | Detail |
| --- | --- | --- |
| **DEF-SEC-01** | **FIXED** | `main.py:8341-8371` (`_load_public_output_store_items`) blocks `GUP-`, top-level `boundary`/`route`, and `is_public_retrieval_blocked()` (verified via FastAPI `TestClient`). |
| **DEF-SEC-02** | **FIXED (with caveat)** | `quantum_bridge/service.py:102-122` blocks `GUP-` and restricted stored `source_trace_id` (`PermissionError` → HTTP `403` in `main.py`). *Caveat:* records without `classification` or top-level `boundary`/`route` remain allowed to preserve `test_quantum_bridge_qcg.py` compatibility. |
| **DEF-SEC-04** | **FIXED** | `main.py:8270-8308` (`GET /api/v1/quantum/bridge/{trace_id}`) blocks `GUP-` and top-level/nested restricted records with HTTP `404` (verified via FastAPI `TestClient`). |
| **DEF-SEC-07** | **FIXED** | `sankalp-insight-node/agents/summarizer.py:19-20` replaced literal URL and `"uniguru-dev-key-2025"` strings with `UNIGURU_URL` / `UNIGURU_API_KEY`. |
| **DEF-SEC-03** | **FIXED** | `runtime/quantum_bridge_client.py:353-356` accepts optional `dependencies`; `main.py:8688` passes `[Depends(require_real_user)]`; `tests/test_quantum_bridge.py` updated with `_auth_headers()` and `test_quantum_bridge_requires_authentication` (`401`). |
| **DEF-SEC-05** | **OPEN (PLANNED)** | Dual divergent Guptachar (`HS256` roles + `output_guptachar/` vs `RS256` permissions + `OutputStore/guptachar/`) and dual Quantum Bridge stacks (`MAX_QUBITS=4` vs `6`, `QCG_BASE_URL` vs `QCG_URL`). Zero-breakage consolidation plan documented in `DEF_SEC_05_CONSOLIDATION_PLAN.md` pending Ganesh & Ishan approval. |

## 5. Remaining External Dependencies & Coordination Items

- **External services / credentials (Ganesh / Kanishk / Service Owners):** `VISION_RUNTIME_URL`, `BUCKET_URL`, `CYBER_KAVACH_URL`, live `JWT_SECRET` / Pravesh SSO subdomain mapping, live IBM Cloud QPU (`live_qpu_available: false`), approved Guptachar staging accounts.
- **Unwired ecosystem connectors:** `TANTRA`, `VAJRA`, `InsightFlow`, `MASTERDB/AKASHIC`.
- **Ishan & Ganesh coordination:** `DEF-SEC-05`, reconciling `audit/samachar-qcg-p0-fixes` (`df4c199` — minor overlap only in `quantum_bridge_client.py` signature and `test_quantum_bridge.py` headers), and staging authorization matrix sign-off.
- **Tanishka:** Supply `BHIV_Tanishka_Intelligence_Validation_Task.pdf` for PDF cross-check; approve commit/push.

## 6. Limitations of Synthetic Evaluation

- All 100 cases are handcrafted synthetic fixtures — **not** open-world production news or live agency intelligence.
- `ClassificationEngine` `1.0000` reflects controlled rule coverage, not generalization accuracy on unseen news.
- `EntityExtractor` date FPs (`24`) arise from `NewsIntelligenceService` metadata backfill (`publication_date`).
- `DEF-NER-02` (dropping uppercase acronyms `len <= 3` like `RBI`, `BCCI`, `ICC`, `IPL`) and `DEF-NER-03` (dropping camelCase like `OpenAI`) remain documented for owner policy decision.
- `Vision` tests (`test_vision_intelligence_service.py`, `test_vision_runtime_client.py`) were not run in the 149-test pass because `VISION_RUNTIME_URL` is unconfigured.

## 7. Pre-Commit Working Tree Note

- Running `contract_validation_test.py` deleted tracked 0-byte `contract_test.db` during teardown — **already restored** via `git checkout -- contract_test.db`. Running `test_api.py` created untracked **`news_ai_local.db`** — do **not** stage `news_ai_local.db` or `bhiv-News-Ai-quantum-audit/`.

---

## 9. Dated Alignment Update — 21 December 2026 (Local `blackhole_auth` Integration)

> Preserves all 19 December 2026 results above unchanged; records the subsequent local HS256 authentication verification separately.

### Local Environment & Verified Services
- **`blackhole_auth` (`C:\Users\Tanishka\Desktop\blackhole_auth`, sibling repo, `main` @ `181225f`):**
  - Auth backend (Express): `http://localhost:8080` (`GET /api/health` → `200`, `samachar` registered in `apps.json` and `/api/auth/contract`, email-only HS256 cookie `blackhole_token`).
  - Auth launcher UI (Vite): `http://localhost:5173` (`200`).
- **Samachar backend (FastAPI / Uvicorn):** `http://127.0.0.1:8000` (`200`, SQLite at gitignored `output/samachar_auth_local.db`, preserving tracked `unified_tools_backend/news_ai.db` and untracked root `news_ai_local.db`).
- **Samachar frontend (Next.js 14):** `http://localhost:3000` (`/login` → `200`, `/feed` → `200` via FastAPI `GET /api/v1/live-feed`).
- **Local gitignored config files created (zero tracked source changes, no real secrets committed):** `unified_tools_backend/.env` and `blackhole-frontend/.env.local` (Option A Guest Mode: `BHIV_AUTH_STRICT=false`, `NEXT_PUBLIC_BHIV_AUTH_STRICT=false`, `NEXT_PUBLIC_API_URL=http://localhost:8000`, `BHIV_COOKIE_NAME=blackhole_token`, `BHIV_APP_KEY=samachar`, matching local `JWT_SECRET`).

### Local Verification Results (21 Dec 2026)
- **Unit tests:** `pytest tests/test_bhiv_auth.py -q` (from `unified_tools_backend/`) → **`6 passed` (`8.18s`)**.
- **Live end-to-end HTTP/cookie checks:** **`25/25 passed`** covering health/contract/launcher/`/login`, CORS (`http://localhost:3000`, `Allow-Credentials: true`), unauthenticated `401` enforcement, Option A Guest Mode (`200` read, `403 signin_required` write), `admin@blackholeinfiverse.com` email-only login (`200`, `roles: ["admin"]`, `samachar` allowed), cookie and `Authorization: Bearer` acceptance on `:8000`, `GET /api/v1/telemetry` (`200`), `POST /api/v1/guptachar/truth-query` (`200`), non-admin app-ACL denial (`403 app_not_allowed`), Next.js `/api/setup-database` admin guard (`401`/`403`), and logout (`200` → `/api/me` `401`).
- **Feed check:** `GET http://localhost:3000/feed` → `200` (reads from FastAPI `GET /api/v1/live-feed` → `200`).

### Still Pending / Blocked (Local vs Remote Distinction)
- **Local HS256 auth is verified**; **remote production Pravesh** (`https://pravesh.blackholeinfiverse.com` → `https://samachar.blackholeinfiverse.com` `Secure` cookies) and **RS256 Guptachar issuer verification** (`DEF-SEC-05`) remain **BLOCKED / PENDING**.
- **Port `8080` collision:** Local `blackhole_auth` (`:8080`) conflicts with default `VISION_RUNTIME_URL=http://127.0.0.1:8080`; Vision Runtime needs an alternate local port to run concurrently.
- **PostgreSQL `DATABASE_URL` / `DIRECT_URL` unset locally:** Next.js Prisma route `GET /api/scraped-news` returns `500` (read-only `/feed` is unaffected; `DELETE` in `app/feed/page.tsx` hits Prisma).
- **Interactive browser popup flow & Option B (`BHIV_AUTH_STRICT=true`) live check:** Pending manual/browser validation.
- **Security notes (external repo, unmodified):** `blackhole_auth` uses email-only login (no password check) and tracks `backend/.env` with a literal `JWT_SECRET`; `LoginPage.jsx` does not auto-redirect on `?redirect=...` in full-page mode.
- **All other external items unchanged:** `BUCKET_URL`, `CYBER_KAVACH_URL`, `MONGODB_URL`, `UNIGURU_URL`, IBM Cloud QPU (`live_qpu_available: false`), unwired `TANTRA`/`VAJRA`/`InsightFlow`/`MASTERDB`, and `BHIV_Tanishka_Intelligence_Validation_Task.pdf`.
- **PR #12 integration update (21 Dec 2026):** `audit/samachar-qcg-p0-fixes` (`df4c199`) has been **merged into `origin/main` (`954bd10`)** and integrated into this branch via merge with `origin/main` (`625abed`), preserving upstream PR #12 live-hardware provenance/503 fixes alongside **DEF-SEC-01/02/03/04**. The separate `bhiv-News-Ai-quantum-audit/` worktree remains untouched.

## 8. Exact Reproduction Commands

```powershell
# 1. Pytest suite (142 tests across 15 files)
$env:PYTHONPATH="unified_tools_backend"
$env:JWT_SECRET="synthetic-local-test-secret-only"
$env:SAMACHAR_ENABLE_DEMO_LOGIN="true"
.\.venv\Scripts\python.exe -m pytest -q unified_tools_backend/tests/test_governance_and_telemetry.py unified_tools_backend/tests/test_guptachar_boundary.py unified_tools_backend/tests/test_bhiv_auth.py unified_tools_backend/tests/test_quantum_bridge.py unified_tools_backend/tests/test_quantum_bridge_qcg.py unified_tools_backend/tests/test_intelligence_http_contract.py unified_tools_backend/tests/test_convergence_boundaries.py unified_tools_backend/tests/test_local_persistence_smoke.py unified_tools_backend/tests/test_api.py unified_tools_backend/tests/test_output_store.py unified_tools_backend/tests/contract_test.py unified_tools_backend/tests/contract_validation_test.py unified_tools_backend/tests/fields_validation_no_auth_test.py unified_tools_backend/tests/fields_validation_test.py intelligence_query/test_query_contract.py

# 2. Truth intelligence suite (7 checks)
.\.venv\Scripts\python.exe test_truth_intelligence.py

# 3. 100-case evaluation suite
.\.venv\Scripts\python.exe docs\intelligence_validation\run_evaluation.py

# 4. Frontend typecheck & build
Set-Location blackhole-frontend
npx tsc --noEmit
npm run build
```
