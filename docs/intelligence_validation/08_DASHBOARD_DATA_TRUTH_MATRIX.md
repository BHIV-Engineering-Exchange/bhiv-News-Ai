# 08 — Dashboard Data Truth Matrix

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba`
- **Important branch contrast:** On the older branch `tanishka/samachar-validation` (`435af73`), `/dashboard` had hardcoded demo metrics (`1,247`, `94.2%`, `2.3s`, `23`, static activity & uptimes). On `origin/main` (`31382ba`), `/dashboard`, `/live`, and `/feed` were rewired to real backend endpoints (`/api/v1/telemetry`, `/api/v1/live-feed`).

| Metric / Widget | Frontend Component | API Endpoint | Backend Calculation / Source | Classification | Notes |
| --- | --- | --- | --- | --- | --- |
| Recorded API Calls (7d) | `app/dashboard/page.tsx:57` | `GET /api/v1/telemetry` | `main.py:8351` → `db.get_api_usage_stats(days=7)["total_requests"]` | **REAL** (code-traced) | Unverified live (backend blocked by missing `pypdf`) |
| Success Rate | `app/dashboard/page.tsx:63` | `GET /api/v1/telemetry` | `main.py:8372` → `db_stats["success_rate"]` | **REAL** (code-traced) | Shows `—` when offline |
| Avg Response Time | `app/dashboard/page.tsx:69` | `GET /api/v1/telemetry` | `main.py:8373` → `db_stats["avg_response_time"]` | **REAL** (code-traced) | Shows `—` when offline |
| Stored Intelligence Traces | `app/dashboard/page.tsx:75` | `GET /api/v1/telemetry` | `main.py:8358` → counts dirs with `result.json` in `OutputStore().intelligence_root` | **REAL** (code-traced) | Counts *all* dirs in root (does not filter boundary) |
| Recent Activity | `app/dashboard/page.tsx:82` | `GET /api/v1/telemetry` | `main.py:8352` → `db.get_recent_api_usage(limit=10)` | **REAL** (code-traced) | Honest empty state when offline/no requests |
| Runtime Subsystems | `app/dashboard/page.tsx:83` | `GET /api/v1/telemetry` | `main.py:8381-8407` → DB readiness, OutputStore/ReplayStore counts, env checks | **REAL** (code-traced) | Accurately shows `unconfigured` when env vars absent |
| Live Feed Items | `app/live/page.tsx`, `app/feed/page.tsx` | `GET /api/v1/live-feed` | `main.py:8411` → DB scraped news + `_load_public_output_store_items()` + `weekly_report.json` | **PARTIAL** | **P0 DEF-SEC-01:** `_load_public_output_store_items` fails open on nested restricted/missing-label records |
| Live Item Timestamp Fallback | `app/live/page.tsx:23` | Client-side | `item.timestamp \|\| new Date().toISOString()` | **DEMO** (synthesized) | Masks missing timestamps as "now" |
| Live Item Feedback Counters | `app/live/page.tsx:30` | Client-side | Hardcoded `{ likes: 0, skips: 0, flags: 0 }` | **DEMO** | Not backed by API |
| Analyze Page Article Body | `app/analyze/AnalyzeClient.tsx`, `lib/api.ts` | `POST /api/unified-news-workflow` | `mapToWorkflowResult()` keeps `content_length` only | **PARTIAL** | Original article body not retained in final response |
| Document Ingest UI | `app/ingest/page.tsx` | Backend `/api/ingest` | `fetch()` upload | **UNVERIFIED** (live E2E blocked by `pypdf`) | — |
| STT / TTV Pages | `app/stt/page.tsx`, `app/ttv/page.tsx` | External/backend media routes | `fetch()` | **UNVERIFIED** | Live external keys/services absent |

## Key Warning

Never present `/api/v1/telemetry` or `/api/v1/live-feed` as live-verified until the backend server runs live against configured storage/auth *(19 Dec baseline note; superseded for local runtime by 21 Dec update below)*. Locally, `blackhole-frontend` build is now **VERIFIED** (`npm ci`, `npx prisma generate` v6.19.2, `npx tsc --noEmit` 0 errors, `npm run build` exit `0`, `25` app routes / `27/27` static pages generated; ESLint warnings only: `@next/next/no-img-element`, 3 `react-hooks/exhaustive-deps`). `/api/auth/verify` and `/api/auth/verify-email` logged `DYNAMIC_SERVER_USAGE` during static prerendering. **DEF-SEC-01** (`_load_public_output_store_items`) is patched and verified via FastAPI `TestClient`.

## Dated Local Runtime Verification Update — 21 December 2026

> Preserves the 19 December 2026 code-trace matrix above; records subsequent local live checks separately.

- **`pypdf==5.4.0` installed** in `.venv`; backend runs live at `http://127.0.0.1:8000` with SQLite (`output/samachar_auth_local.db`) and local HS256 `blackhole_auth` (`:8080` / `:5173`).
- **`GET /api/v1/telemetry`:** **Verified live locally (`200 OK`)** with `admin@blackholeinfiverse.com` cookie.
- **`GET /api/v1/live-feed` & `GET http://localhost:3000/feed`:** **Verified live locally (`200 OK`)**; `DEF-SEC-01` patch is active in `main.py` (`_load_public_output_store_items` fails closed on `GUP-`, top-level `boundary`/`route`, and `is_public_retrieval_blocked()`).
- **Next.js `/api/scraped-news` (Prisma):** **Blocked locally (`500`)** because `DATABASE_URL` and `DIRECT_URL` are unset — read-only `/feed` works via FastAPI `/api/v1/live-feed`, while `DELETE` in `app/feed/page.tsx:171` hits Prisma.
- **Still unverified / demo:** Client-side fallbacks in `app/live/page.tsx` (`timestamp`, feedback counters), live `/api/ingest` upload E2E, `app/analyze` body retention, STT/TTV routes, and remote production Pravesh / `*.blackholeinfiverse.com`.

---

## Phase 4A — Joint Dashboard/UI Parity Coordination Matrix (21 December 2026, `BHIV-SAM-GUP-AIML-02`)

> **Co-Owner:** Kanishk Singh (Platform/UI) with Tanishka (Intelligence & Validation). Do **not** mark rendered UI parity complete until side-by-side browser captures against live API responses are recorded.

| Route | Expected Backend API | API Response (Verified Basis) | Rendered UI Value | Match / Mismatch | Evidence | Environment / Status | Remaining Blocker / Next Action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/dashboard` | `GET /api/v1/telemetry` | `200 OK` (21 Dec local run with `admin@blackholeinfiverse.com` cookie) | **PENDING** side-by-side screenshot | **PENDING** | 21 Dec API check in `FINAL_HANDOVER_REPORT.md` §9 | **LOCAL** (API only; UI parity **BLOCKED** pending Kanishk capture) | Capture live `/dashboard` DOM metrics side-by-side with JSON payload; confirm `Stored Intelligence Traces` boundary scoping |
| `/feed` | `GET /api/v1/live-feed` | `200 OK` (21 Dec local run; `DEF-SEC-01` fail-closed active) | HTTP `200` (read-only path confirmed 21 Dec); Prisma `DELETE` hits `500` | **PARTIAL** (read path OK; `DELETE` blocked) | 21 Dec local run + `test_guptachar_boundary.py` | **LOCAL** (`DATABASE_URL`/`DIRECT_URL` unset for Prisma) | Provision Postgres `DATABASE_URL`/`DIRECT_URL` and capture rendered feed card parity with Kanishk |
| `/live` | `GET /api/v1/live-feed` | `200 OK` (same endpoint as `/feed`) | **PENDING**; client synthesizes missing `timestamp` & `{likes:0, skips:0, flags:0}` | **MISMATCH** (client fallback/demo fields) | Code trace: `app/live/page.tsx:23,30` | **BLOCKED** (needs Kanishk UI parity run) | Remove/label synthetic fallbacks and capture side-by-side rendered vs API response |
| `/stt` | `/api/v1/stt/*` | Proxy unit-tested via `tests/test_stt_proxy.py` (no live STT backend running locally) | **UNVERIFIED** | **PENDING** | Code / unit tests only (no live STT response) | **BLOCKED** (live STT service unprovisioned locally) | Coordinate staging STT endpoint with Kanishk/Ishan and capture live API + rendered UI transcript parity |
