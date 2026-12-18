# Blockers & Honest Limitations Register (2026-12-10)

Every external dependency or unverified format below is explicitly logged with an owner and closure action per the Sprint Truth Rule.

## Active Blockers

| # | Blocker / Limitation | Impact | Owner | Closure Plan |
| --- | --- | --- | --- | --- |
| 1 | **Live IBM Cloud QPU unavailable in QCG (`live_qpu_available: false`)** | `QuantumBridgeService` runs honestly on QCG `aer_simulator` (`qiskit-aer-local`); `requires_live_hardware=True` fails closed (`503 QUANTUM_HARDWARE_BLOCKED`). | QCG / Marine Owner with Ganesh | Provision IBM Runtime credentials in QCG backend and re-test `POST /api/v1/quantum/bridge` with `requires_live_hardware=true`. |
| 2 | **Live Pravesh `JWT_SECRET` & `*.blackholeinfiverse.com` subdomain mapping** | Remote `https://pravesh.blackholeinfiverse.com` issues `.blackholeinfiverse.com; Secure` cookies incompatible with `http://localhost:3000`. | Auth Owner + Ganesh / Kanishk | Share live `JWT_SECRET` via secure channel; map Samachar frontend/backend to `https://samachar.blackholeinfiverse.com` and run 6-step browser E2E SSO test. |
| 3 | **External `BUCKET_URL` & `VISION_RUNTIME_URL` unconfigured locally + `BucketClient` stale `parent_hash` retry** | Live external Bucket storage & Vision Runtime OCR are unexercised from this workstation; `test_bucket_retries_stale_parent_hash` fails when enabled. | Ganesh & Bucket/Vision Owners | Enable stale `parent_hash` refresh retry in `analysis/bucket_client.py` and test against running Bucket + Vision Runtime instances. |
| 4 | **`TANTRA`, `VAJRA`, `InsightFlow`, and `MASTERDB/AKASHIC` connectors not wired in `bhiv-News-Ai`** | No runtime HTTP producer/consumer calls leave Samachar to those external services yet. | Ganesh + Ecosystem Owners (Ishan validating) | Register Samachar contracts against approved live TANTRA/VAJRA/InsightFlow/MASTERDB endpoints with auth tokens and trace verification. |
| 5 | **Multimodal `.docx` / RAM buffering & auxiliary service auth** | `python-docx` is absent from `.venv`; non-PDF ingestion adapters read chunks into RAM; `sankalp-insight-node` (`:8001`) and `api/samachar_api.py` lack BHIV Auth middleware. | Ganesh / Kanishk | Install `python-docx` in `.venv`, stream non-PDF adapters, and proxy/protect port `8001` & `samachar_api.py`. |

## Recently Resolved (7–10 Dec 2026)

- SQLite `:memory:` wipe on restart -> resolved with persistent file fallback in `database.py`.
- In-memory-only `ReplayStore` -> resolved with atomic file-backed JSON + scoped key serialization (`replay_store.py`).
- Static hardcoded `/dashboard` stats, static `/live` feed, and fake `/api/fast-news-workflow` score `88` -> replaced with real telemetry (`GET /api/v1/telemetry`), `GET /api/v1/live-feed`, and real `VettingService`.
- Unwired `intelligence_query` / `truth_intelligence` & missing `Guptachar` boundary -> wired into `governance/samachar_guptachar.py` and role-gated `/api/v1/guptachar/*` routes.
- Missing Quantum Bridge -> implemented 6-layer `quantum_bridge/` client to BHIV QCG and verified live on `aer_simulator`.
