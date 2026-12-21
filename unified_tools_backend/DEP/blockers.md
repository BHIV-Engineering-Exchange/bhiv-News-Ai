# Blockers & Honest Limitations Register (2026-12-10)

Every external dependency or unverified format below is explicitly logged with an owner and closure action per the Sprint Truth Rule.

## Active Blockers

| # | Blocker / Limitation | Impact | Owner | Closure Plan |
| --- | --- | --- | --- | --- |
| 1 | **Live IBM Cloud QPU unavailable in QCG (`live_qpu_available: false`)** | `QuantumBridgeService` runs honestly on QCG `aer_simulator` (`qiskit-aer-local`); `requires_live_hardware=True` fails closed (`503 QUANTUM_HARDWARE_BLOCKED`). | QCG / Marine Owner with Ganesh | Provision IBM Runtime credentials in QCG backend and re-test `POST /api/v1/quantum/bridge` with `requires_live_hardware=true`. |
| 2 | **Remote Pravesh `JWT_SECRET`, `*.blackholeinfiverse.com` subdomain mapping & RS256 Guptachar keys** *(local `blackhole_auth` verified 21 Dec 2026)* | Remote `https://pravesh.blackholeinfiverse.com` issues `.blackholeinfiverse.com; Secure` cookies incompatible with `http://localhost:3000`; RS256 issuer verification (`DEF-SEC-05`) is not yet live. Local HS256 `blackhole_auth` (`:8080`/`:5173`) is verified (`6/6` unit + `25/25` E2E). | Auth Owner + Ganesh / Kanishk / Ishan | Share live `JWT_SECRET` & RS256 issuer keys via secure channel; map Samachar frontend/backend to `https://samachar.blackholeinfiverse.com` and run production browser E2E SSO test. |
| 3 | **External `BUCKET_URL` & `VISION_RUNTIME_URL` unconfigured locally + `BucketClient` stale `parent_hash` retry** | Live external Bucket storage & Vision Runtime OCR are unexercised from this workstation; `test_bucket_retries_stale_parent_hash` fails when enabled. | Ganesh & Bucket/Vision Owners | Enable stale `parent_hash` refresh retry in `analysis/bucket_client.py` and test against running Bucket + Vision Runtime instances. |
| 4 | **`TANTRA`, `VAJRA`, `InsightFlow`, and `MASTERDB/AKASHIC` connectors not wired in `bhiv-News-Ai`** | No runtime HTTP producer/consumer calls leave Samachar to those external services yet. | Ganesh + Ecosystem Owners (Ishan validating) | Register Samachar contracts against approved live TANTRA/VAJRA/InsightFlow/MASTERDB endpoints with auth tokens and trace verification. |
| 5 | **Multimodal RAM buffering & auxiliary service auth** *(update 21 Dec: `python-docx==1.2.0` is now installed in `.venv`)* | Non-PDF ingestion adapters read chunks into RAM; `sankalp-insight-node` (`:8001`) and `api/samachar_api.py` lack BHIV Auth middleware. | Ganesh / Kanishk | Stream non-PDF adapters, and proxy/protect port `8001` & `samachar_api.py`. |
| 6 | **Local port `8080` collision (`blackhole_auth` vs Vision Runtime) & PostgreSQL `DATABASE_URL` / `DIRECT_URL` unset** *(added 21 Dec 2026)* | Both `blackhole_auth` backend and default `VISION_RUNTIME_URL` target `:8080`. Missing Postgres `DATABASE_URL`/`DIRECT_URL` makes Next.js `/api/scraped-news` return `500` (read-only `/feed` works via FastAPI `/api/v1/live-feed`; `DELETE` hits Prisma). | Ganesh / Infra & Vision Owners | Assign Vision Runtime an alternate local port when running beside `blackhole_auth`; provide Postgres `DATABASE_URL`/`DIRECT_URL` if testing Next.js Prisma CRUD. |
| 7 | **External `blackhole_auth` security & redirect notes** *(observed 21 Dec 2026; external repo untouched)* | `blackhole_auth` uses email-only login (no password check) and tracks `backend/.env` with a literal `JWT_SECRET`; `LoginPage.jsx` handles `?embed=1` popup `postMessage` but does not auto-redirect on `?redirect=...` in full-page mode. | Auth Owner | Externalize/rotate `JWT_SECRET`, review password/SSO policy before production, and support `?redirect=...` in full-page login if required. |

## Recently Resolved (7–10 Dec 2026)

- SQLite `:memory:` wipe on restart -> resolved with persistent file fallback in `database.py`.
- In-memory-only `ReplayStore` -> resolved with atomic file-backed JSON + scoped key serialization (`replay_store.py`).
- Static hardcoded `/dashboard` stats, static `/live` feed, and fake `/api/fast-news-workflow` score `88` -> replaced with real telemetry (`GET /api/v1/telemetry`), `GET /api/v1/live-feed`, and real `VettingService`.
- Unwired `intelligence_query` / `truth_intelligence` & missing `Guptachar` boundary -> wired into `governance/samachar_guptachar.py` and role-gated `/api/v1/guptachar/*` routes.
- Missing Quantum Bridge -> implemented 6-layer `quantum_bridge/` client to BHIV QCG and verified live on `aer_simulator`.

## Local Auth Update (21 Dec 2026)

- Local `blackhole_auth` HS256 SSO (`:8080` backend, `:5173` launcher) integrated with Samachar backend (`:8000`) and frontend (`:3000`) using gitignored `.env`/`.env.local`: `test_bhiv_auth.py` `6/6` passed, live E2E HTTP/cookie verification `25/25` passed, `admin@blackholeinfiverse.com` login verified, and `GET /feed` returned `200`. Remote Pravesh (`*.blackholeinfiverse.com`) and RS256 Guptachar keys remain open under Blocker #2.
- `python-docx==1.2.0` verified installed in `.venv`.
