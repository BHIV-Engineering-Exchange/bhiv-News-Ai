# Sprint Review - Samachar + Guptachar Convergence & Quantum Bridge v1

## Assigned vs. Delivered

| Mandate Item | Delivered State | Verification Scope |
| --- | --- | --- |
| Classical SQLite + `ReplayStore` persistence | **Delivered & Verified** | `database.py` file SQLite + `replay_store.py` atomic JSON (`test_local_persistence_smoke.py`, `test_replay_store.py`) |
| BHIV Auth (`blackhole_auth` / Pravesh) integration | **Samachar-side Delivered; Remote Auth Hub Registered (`181225f`)** | `test_bhiv_auth.py` (6/6), `tsc --noEmit`, `npm run build`; live Pravesh `JWT_SECRET` & `*.blackholeinfiverse.com` cookie E2E pending |
| Replace static dashboard & live feed stubs | **Delivered & Verified** | `GET /api/v1/telemetry`, `GET /api/v1/live-feed`, real DB `api_usage` logging, updated `dashboard/page.tsx`, `live/page.tsx`, `feed/page.tsx`, real `/api/fast-news-workflow` |
| Samachar vs. Guptachar access/storage boundary | **Delivered & Verified** | `governance/samachar_guptachar.py`, `require_guptachar_clearance`, `/api/v1/samachar/query`, `/api/v1/guptachar/*`, `test_governance_and_telemetry.py` |
| Optional Classical-First Quantum Bridge v1 | **Delivered & Verified Live (Simulator)** | `quantum_bridge/*`, `/api/v1/quantum/*`, `test_quantum_bridge.py` (8/8) + live QCG smoke (`qiskit-aer-local` + ECDSA/Merkle cert) |
| PR #4 + API test auth alignment | **Delivered & Verified** | `test_api.py` (16/16), `test_convergence_boundaries.py` (19/19), `test_intelligence_http_contract.py` (11/11) |
| External `TANTRA` / `VAJRA` / `InsightFlow` / `MASTERDB` | **Not Wired in Samachar** | Logged honestly in `blockers.md` with owners |

---

## Remaining Defect & Test Coverage Notes

- **Verified Backend Suite (14 targeted test modules):** `74 passed in 55.12s` (`test_governance_and_telemetry.py`, `test_quantum_bridge.py`, `test_bhiv_auth.py`, `test_local_persistence_smoke.py`, `test_replay_store.py`, `test_manual_intelligence_service.py`, `test_satellite_intelligence_service.py`, `test_svacs_contract_gate.py`, `test_svacs_contract_validator.py`, `test_svacs_intelligence_mapper.py`, `test_error_response.py`, `test_api.py`, `test_convergence_boundaries.py`, `test_intelligence_http_contract.py`).
- **Root `intelligence_query`:** `validate_query_outputs.py` (`VALIDATION: PASS`) and `pytest intelligence_query/test_query_contract.py` (`3 passed`).
- **Frontend (`blackhole-frontend`):** `npx tsc --noEmit` (`0` errors) and `npm run build` (`27/27` pages built cleanly).
- **Known External / Environment Exclusions:** `test_output_store.py::test_bucket_retries_stale_parent_hash` (Bucket retry disabled in `BucketClient`) and `test_vision_runtime_client.py` (`VISION_RUNTIME_URL` unset in standalone local `.env`) remain excluded from the standalone pass until external URLs/fixes are active.
