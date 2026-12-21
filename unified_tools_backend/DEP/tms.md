# TMS Alignment - Strategy, Architecture & Placement

## Architecture Convergence Summary

Samachar + Guptachar preserves the deterministic classical-computing core as default and adds two strictly gated extensions:

1. **Public/Sensitive Split (`Samachar` vs. `Guptachar`):**
   - **Samachar (Open/Public):** `/api/v1/samachar/query`, `/api/v1/live-feed`, `/api/v1/telemetry`, `/api/scraped-news`, `/api/v1/intelligence/*`, `/api/v1/quantum/bridge`. Enforces `public_only=True` server-side and filters out sensitive/Guptachar records.
   - **Guptachar (Sensitive/Strategic):** `/api/v1/guptachar/ingest`, `/api/v1/guptachar/query`, `/api/v1/guptachar/records/{trace_id}`. Enforces `require_guptachar_clearance` (`roles` allowlist) and stores records inside an isolated root (`GUPTACHAR_STORAGE_ROOT`, separate from public `OUTPUT_STORAGE_ROOT`).

2. **Optional Quantum Bridge v1 (`Samachar -> BHIV QCG`):**
   - Server-to-server integration from `unified_tools_backend/quantum_bridge/` to `QCG_BASE_URL` (`https://qsutra.blackholeinfiverse.com`), rather than duplicating a quantum circuit simulator or Merkle ledger inside Samachar.
   - **Classical-first invariant:** If `QCG_ENABLE_QUANTUM_BRIDGE=false`, the workload is unsupported/oversized (`> 4` qubits), or QCG times out / is unreachable, Samachar stays on or falls back cleanly to deterministic classical execution without failing ordinary news/intelligence pipelines.

---

## Interface Placement Classification (Observed 2026-12-10)

| Component / External Link | Classification | Evidence / Notes |
| --- | --- | --- |
| Classical SQLite / `ReplayStore` / `OutputStore` | **VERIFIED LIVE** | Local restart persistence tested (`74/74` backend tests pass) |
| Samachar vs. Guptachar Isolation | **VERIFIED LOCAL** | `test_samachar_guptachar_boundary_isolation` + `intelligence_query/test_query_contract.py` (`3/3` pass) |
| BHIV QCG (`aer_simulator` / `qiskit-aer-local`) | **VERIFIED LIVE** | `GET /quantum/backends` + live `SAMACHAR_SIGNAL_RANKING` execute + ECDSA/Merkle cert verified against `https://qsutra.blackholeinfiverse.com` |
| BHIV QCG (IBM Cloud QPU `QUANTUM_LIVE`) | **BLOCKED (EXTERNAL)** | Live QCG reports `live_qpu_available: false`; `requires_live_hardware=True` fails closed (`503 QUANTUM_HARDWARE_BLOCKED`) |
| BHIV Auth (`blackhole_auth` HS256 local / Pravesh remote) | **LOCAL VERIFIED (21 Dec 2026) / REMOTE PENDING** | Local `:8080`/`:5173` + Samachar `:8000`/`:3000` verified (`6/6` `test_bhiv_auth.py`, `25/25` live E2E, `admin@blackholeinfiverse.com`, `/feed` `200`). Remote `*.blackholeinfiverse.com` TLS cookie E2E & RS256 Guptachar keys remain pending. |
| SVACS Mapper & Contract Validator | **VERIFIED UNIT/MOCK** | Passing SVACS boundary & validation tests (`test_svacs_*`, `test_convergence_boundaries.py`) |
| Bucket / Vision Runtime Clients | **IMPLEMENTED / BLOCKED ON URLS** | `BUCKET_URL` and `VISION_RUNTIME_URL` unset in standalone local `.env`; `BucketClient` stale `parent_hash` retry disabled |
| TANTRA / VAJRA / InsightFlow / MASTERDB | **MISSING IN REPO** | Zero runtime connectors in `bhiv-News-Ai` (verified standalone by Assurance outside Samachar caller) |
