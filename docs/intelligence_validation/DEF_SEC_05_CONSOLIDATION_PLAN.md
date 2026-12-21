# DEF-SEC-05 Architecture Consolidation Plan & Live Integration Checklist

- **Assignment:** BHIV-SAM-GUP-AIML-01
- **Branch:** `tanishka/intelligence-validation-dec2026` (base `31382ba`)
- **Date:** 19 December 2026
- **Status:** **PROPOSAL FOR GANESH & ISHAN APPROVAL** *(no blind production rewrite performed)*

---

## Dated Local Environment Update — 21 December 2026
- **Local `blackhole_auth` HS256 SSO (`:8080` backend, `:5173` launcher) is now VERIFIED LOCAL** with Samachar backend (`:8000`) and frontend (`:3000`): `test_bhiv_auth.py` **`6/6 passed`**, live E2E HTTP/cookie verification **`25/25 passed`**, `admin@blackholeinfiverse.com` email-only login verified, and `/feed` (`200`) / `/api/v1/telemetry` (`200`) / `/api/v1/guptachar/truth-query` (`200`) verified.
- Local gitignored `unified_tools_backend/.env` and `blackhole-frontend/.env.local` now exist (no secrets committed).
- **Remote production Pravesh (`*.blackholeinfiverse.com`)** and **RS256 Guptachar issuer verification** (`GUPTACHAR_JWT_PUBLIC_KEY` / `iss` / `aud` / permissions) remain **BLOCKED / PENDING**; the **DEF-SEC-05** target consolidation plan below is unchanged.

---

## 1. Dual Guptachar Stacks (Current State)

| Attribute | Path A (`governance/samachar_guptachar.py`) | Path B (`runtime/guptachar_boundary.py`) |
| --- | --- | --- |
| Public query route(s) | `POST /api/v1/samachar/query` (`main.py:8571`) | `POST`/`GET /api/v1/intelligence/query` (`:382`, `:389`) |
| Restricted ingest route | `POST /api/v1/guptachar/truth-ingest` (`main.py:8589`) | `POST /api/v1/guptachar/ingest` (`:405`) |
| Restricted query route | `POST /api/v1/guptachar/truth-query` (`main.py:8616`) | `POST /api/v1/guptachar/query` (`:462`) |
| Restricted retrieve route | `GET /api/v1/guptachar/records/{trace_id}` (`main.py:8634`) | `GET /api/v1/guptachar/intelligence/{trace_id}` (`:486`) |
| Auth algorithm & claims | **`HS256`** JWT via `auth/bhiv_auth.py` (`DEFAULT_GUPTACHAR_ROLES`) | **`RS256`** issuer JWT (`GUPTACHAR_JWT_PUBLIC_KEY` + `iss`/`aud`/`permissions`) |
| Storage root | `output_guptachar/` + `guptachar_records.json` | `OutputStore().root / "guptachar"` |
| Audit log | None in service class | Append-only `guptachar_audit.jsonl` (metadata only) |
| Enrichment | `TruthIntelligenceLayer` | `ManualIntelligenceService` |
| Access scope checks | Role intersection (`require_guptachar_clearance`) | Permission claim + owner/`guptachar:read:any` check |

### Recommended Target (Zero-Breakage Consolidation)

1. **Single Authoritative Auth Policy:** Use **RS256 asymmetric issuer verification with explicit permission claims** (`guptachar:ingest`, `guptachar:query`, `guptachar:retrieve`, `guptachar:read:any`) for all `/api/v1/guptachar/*` routes. Deprecate shared-secret `HS256` role checks on restricted routes once Pravesh/GC confirms issuer keys and role-to-permission mapping.
2. **Single Isolated Storage Root:** Consolidate restricted artifacts into `OutputStore().root / "guptachar"` (respecting `GUPTACHAR_STORAGE_ROOT`) with **append-only `guptachar_audit.jsonl`** logging on every allowed and denied call.
3. **Backward-Compatible Route Transition:**
   - **Phase 1 (PR-A — Decision):** Ganesh & Ishan ratify canonical auth + storage root + permission names.
   - **Phase 2 (PR-B — Audit & Storage Unification):** Keep `/truth-ingest`, `/truth-query`, `/records/{trace_id}` mounted as thin wrappers invoking the canonical audit logger and single storage adapter.
   - **Phase 3 (PR-C — Auth Consolidation):** Switch `/truth-*` and `/records/{trace_id}` to the ratified RS256 permission dependency (keeping existing HTTP contracts and `401`/`403` error codes).
   - **Phase 4 (PR-D — Cleanup):** Deprecate duplicate ledger once staging migration & Ishan's allowed/denied matrix sign off.

---

## 2. Dual Quantum Bridge Stacks (Current State)

| Attribute | Path A (`quantum_bridge/service.py`) | Path B (`runtime/quantum_bridge_client.py`) |
| --- | --- | --- |
| Routes | `GET /api/v1/quantum/backends`, `POST /api/v1/quantum/bridge`, `GET /api/v1/quantum/bridge/{trace_id}` | `POST /api/v1/intelligence/quantum-bridge` |
| Auth (after our **DEF-SEC-03** fix) | `Depends(require_real_user)` | `Depends(require_real_user)` (`main.py:8688`) |
| Guptachar block (after our **DEF-SEC-02/04** fixes) | Blocks `GUP-` & restricted stored `source_trace_id` *(caveat: missing `classification` still allowed for `test_quantum_bridge_qcg.py`)* | Blocks `GUP-` & unverified/missing stored classification |
| Qubit bounds | `2–4` (`eligibility.py`) | `2–6` (`quantum_bridge_client.py`) |
| Live-hardware validation | Checks `live_qpu_available` & `QUANTUM_LIVE` | Basic on `origin/main`; **strict `_validate_live_hardware_response()` + parent trace check in `audit/samachar-qcg-p0-fixes` (`df4c199`)** |
| Env var mismatch | `QCG_BASE_URL` | `QCG_URL` |

### Recommended Target

1. Reconcile `audit/samachar-qcg-p0-fixes` (`df4c199`) first so strict live-hardware provenance validation and parent-trace checks are in `main`.
2. Standardize on **one** env var (`QCG_BASE_URL` with fallback alias `QCG_URL`), **one** eligibility/boundary policy (fail-closed on missing classification once `test_quantum_bridge_qcg.py` fixtures include public classification metadata), and **one** shared qubit limit agreed with QCG.
3. Keep `POST /api/v1/intelligence/quantum-bridge` as a thin compatibility delegate calling the unified service.

---

## 3. Live External Integrations — Verified Blocked Status (19 Dec 2026)

All 13 required environment variables were **unset (`False`)** and no `.env` file existed in the workspace as of 19 December 2026 *(see 21 Dec 2026 update above: local gitignored `.env`/`.env.local` now configure local HS256 `blackhole_auth` SSO only; all other variables below remain unset)*:

| Integration | Unset Env Var(s) | Status | Owner | Verification Command Once Configured |
| --- | --- | --- | --- | --- |
| Vision Runtime (image OCR/CV) | `VISION_RUNTIME_URL` | **BLOCKED** *(port `8080` collides with local `blackhole_auth`)* | Vision Owner + Ganesh | Configure Vision Runtime on a non-`8080` port, then run `.\.venv\Scripts\python.exe -m pytest -q unified_tools_backend/tests/test_vision_intelligence_service.py unified_tools_backend/tests/test_vision_runtime_client.py` |
| Bucket Storage | `BUCKET_URL` | **BLOCKED** | Bucket Owner + Ganesh | Re-run live `BucketClient` write/read + stale `parent_hash` retry check |
| Cyber-Kavach | `CYBER_KAVACH_URL`, `CYBER_KAVACH_API_KEY` | **BLOCKED** | Cyber-Kavach Owner + Ishan | Call `CyberKavachClient().emit_events([sample_event])` and confirm `status == "DELIVERED"` |
| BHIV QCG / IBM QPU | `QCG_URL` / `QCG_BASE_URL` (`live_qpu_available: false` upstream) | **BLOCKED** | QCG / Marine Owner + Ganesh | `GET /api/v1/quantum/backends` then `POST /api/v1/quantum/bridge` (`requires_live_hardware=true` must fail closed until live QPU exists) |
| Local `blackhole_auth` HS256 SSO | `JWT_SECRET`, `BHIV_APP_KEY`, `BHIV_COOKIE_NAME`, `BHIV_AUTH_STRICT` *(gitignored local `.env` / `.env.local`)* | **VERIFIED LOCAL (21 Dec 2026)** | Tanishka / Auth Owner | `6/6` in `test_bhiv_auth.py` + `25/25` live E2E checks passed against `:8080` / `:5173` / `:8000` / `:3000` |
| Remote Pravesh SSO & Live RS256 Guptachar JWT | Remote `JWT_SECRET` / `*.blackholeinfiverse.com`, `GUPTACHAR_JWT_PUBLIC_KEY`, `GUPTACHAR_JWT_ISSUER`, `GUPTACHAR_JWT_AUDIENCE` | **BLOCKED** | Auth Owner + Ganesh + Kanishk + Ishan | Execute allowed/denied role matrix on staging with approved accounts and verify `guptachar_audit.jsonl` entries |
| Next.js Prisma News Storage | `DATABASE_URL`, `DIRECT_URL` (PostgreSQL) | **BLOCKED (LOCAL)** | Infra / Frontend Owner | Set Postgres URLs so `/api/scraped-news` CRUD returns `200` instead of `500` (`/feed` read-only works via FastAPI `/api/v1/live-feed`) |
| MongoDB Persistence | `MONGODB_URL` | **BLOCKED** | Infra / Ganesh | Start backend with `MONGODB_URL`, check `GET /api/v1/telemetry` reports `Persistence (MONGODB)` online |
| Uniguru Summarizer | `UNIGURU_URL` | **BLOCKED** | Uniguru Owner | Set `UNIGURU_URL` (+ optional `UNIGURU_API_KEY`) and test `summarize_short()` returns non-fallback summary |
| `TANTRA`, `VAJRA`, `InsightFlow`, `MASTERDB/AKASHIC` | — (no connectors in repo) | **NOT IMPLEMENTED** | Ganesh + Ecosystem Owners (Ishan validating) | Register approved endpoint contracts before wiring |

---

## 4. Official Assignment PDF Cross-Check

- **Status:** **BLOCKED** — verified 19 Dec 2026: **0 `.pdf` files** exist anywhere inside `c:\Users\Tanishka\Desktop\bhiv-News-Ai` (excluding `node_modules`/`.venv`/`.next`).
- **Action needed (Tanishka):** Drop `BHIV_Tanishka_Intelligence_Validation_Task.pdf` into the repository or provide its text so every PDF-specific acceptance criterion can be verified against `docs/intelligence_validation/`.

---

## 5. Mentor Sign-Off Request (Copy-Paste for Ganesh & Ishan)

> **Subject:** Sign-Off Request — BHIV-SAM-GUP-AIML-01 (`tanishka/intelligence-validation-dec2026`)
>
> Hi Ganesh, Ishan,
>
> All local validation, benchmarking, frontend build checks, and bounded P0 security fixes are ready for review on branch `tanishka/intelligence-validation-dec2026` (based on `origin/main` `31382ba`; **not yet committed/pushed**).
>
> **Summary of Verified Evidence**
> - **Tests:** `149 passed, 0 failed` (`142` pytest across 15 files + `7/7` `test_truth_intelligence.py`).
> - **100-case synthetic benchmark:** Real `en_core_web_sm` NER (`Loc F1=0.8571`, `Org F1=0.6000`), `Guptachar 15/15`, `Duplicates 6/10` raw / `9/10` canonical, `Malformed 9/10`, `Conflicting 7/10`, `Multimodal 9 PASS / 1 BLOCKED`, `Retrieval 10/10` (`P@5=1.0`, `R@5=1.0`, `tz_bug=False`).
> - **Adapters & Frontend:** `TXT`, `MD`, `JSON`, `CSV`, `PDF`, `DOCX`, live `api/samachar_api.py` HTTP (`200`/`400`/`404`), and `blackhole-frontend` (`prisma generate`, `tsc --noEmit`, `next build` — `25` app routes / `27/27` static pages).
> - **Security Fixes:** **DEF-SEC-01** (live-feed fail-closed), **DEF-SEC-02** (`QuantumBridgeService` `GUP-`/restricted guard), **DEF-SEC-03** (`Depends(require_real_user)` on `/api/v1/intelligence/quantum-bridge` + `401` test), **DEF-SEC-04** (`GET /api/v1/quantum/bridge/{trace_id}` guard), **DEF-SEC-07** (`summarizer.py` literal env-var/dev-key removal).
> - **Consolidation Plan:** `docs/intelligence_validation/DEF_SEC_05_CONSOLIDATION_PLAN.md` proposes a 4-phase zero-breakage plan to unify dual Guptachar (`HS256` vs `RS256`) and dual Quantum Bridge stacks (`df4c199` reconciled).
>
> **Decisions Requested**
> 1. Approve committing the `35` validated files (`16` modified + `docs/intelligence_validation/`) on `tanishka/intelligence-validation-dec2026`.
> 2. Ratify the canonical auth/storage target for **DEF-SEC-05** (RS256 permissions + single `OutputStore/guptachar` + `QCG_BASE_URL` + shared qubit limit).
> 3. Supply staging env/credentials/accounts (`VISION_RUNTIME_URL`, `BUCKET_URL`, `CYBER_KAVACH_URL`, `JWT_SECRET`/RS256 issuer, QCG/QPU access) to execute live E2E checks.
>
> Thanks,
> Tanishka
