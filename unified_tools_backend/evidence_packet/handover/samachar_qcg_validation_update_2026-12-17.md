# Samachar–QCG Functional Validation Update

**Audit date:** 17 December 2026  
**Assignment:** Samachar Complete Functional Audit & QCG Quantum Integration Validation  
**Priority:** P0  
**Audit owner:** Ganesh Vishwakarma  
**Scope:** Closure status of `QB-02` (trace continuity), QCG `/hybrid/submit` HTTP/routing defects, `QB-03` (`QUANTUM_LIVE` acceptance), and `QB-04` (caller/downstream consumer inspection).

> This update supplements the 14 December handover and the 17 December trace/live-acceptance addendum. It records local code fixes, mocked contract tests, and local loopback HTTP integration checks. **Physical IBM QPU execution and end-to-end production downstream consumption remain unverified.**

---

## 1. Summary of Changes & Closure Status

| Item | Previous status | Current status (17 Dec 2026) | Verification scope |
| --- | --- | --- | --- |
| `QB-02`: Samachar → QCG parent/child trace continuity | Incomplete | **Fixed & locally verified** | Unit/API tests + local loopback HTTP |
| QCG 14 Dec HTTP/routing defects (live-only, blocked status, invalid backend) | Open | **Fixed & locally verified** | Unit/API tests + local loopback HTTP |
| `QB-03`: Verified `QUANTUM_LIVE` / `LIVE` acceptance & anti-spoofing | Missing | **Implemented & contract-tested** | Mocked hardware-adapter & envelope fixtures |
| QCG unified `/telemetry/traces`, `/replay/lineage` & `/evidence/trace` for `/hybrid/submit` | Open | **Fixed & locally verified** | Local FastAPI `TestClient` (`tests/test_web_server.py`) |
| Physical IBM QPU execution | Unverified | **Blocked / Unverified** | No IBM Quantum token configured |
| `QB-04`: Production caller & downstream result consumer | Unverified | **Confirmed un-wired (Open)** | Backend & frontend source search |

---

## 2. Implemented Fixes Verified Locally

### 2.1 Parent/Child Trace Correlation (`QB-02`)
- **QCG (`hybrid_runtime_orchestrator.py`, `observability.py`, `web_server.py`):**
  - `OrchestratorResult` now carries `parent_trace_id`. `submit_workload()` reads `workload.get("trace_id")` (or top-level `HybridSubmitRequest.parent_trace_id`) as `parent_trace_id` while continuing to generate QCG's child `trace_id`.
  - `parent_trace_id` is recorded in `OrchestratorResult.provenance`, `TraceStore` (`quantum_execution` JSON data), and both `response.parent_trace_id` and `evidence.parent_trace_id` in `_to_invocation_result()`.
  - `hybrid_submit()` records `mapping[parent_trace_id] = child_trace_id` in `invocation_map.json`.
  - Fixed `HybridRuntimeOrchestrator.__init__` to use explicit `is not None` checks (an empty `TraceStore(":memory:")` has `len == 0`, which previously evaluated falsy and fell back to `trace_store_persistent.db`).
- **Samachar (`runtime/quantum_bridge_client.py`):**
  - Sends `"parent_trace_id": trace_id` alongside `workload["trace_id"]`.
  - Strictly validates `evidence.parent_trace_id == trace_id` (and consistency with `response.parent_trace_id`) alongside `invocation_id == evidence.trace_id`, persisting `parent_trace_id`, `qcg_trace_id`, and `trace_correlation_verified` in `OutputStore`.

### 2.2 QCG HTTP & Routing Enforcement (14 Dec Defects)
- **`workload_router.py`:**
  - Rejects empty or unknown/unavailable explicit `target_backend` with a `BLOCKED` `RoutingDecision` instead of falling through to `get_best_provider()`.
  - Enforces `requires_live_hardware=True`: ignores simulator providers and returns `BLOCKED` when no `LIVE_HARDWARE` provider is available, regardless of `classical_fallback_acceptable`.
- **`hybrid_runtime_orchestrator.py`:**
  - Disables classical fallback in `_execute_quantum()` when `metadata.requires_live_hardware` is `True`.
- **`web_server.py`:**
  - `_to_invocation_result()` returns `"status": "FAILED"` and sets `"error"` when `execution_path == "BLOCKED"` or `is_blocked` is `True`.
  - `POST /hybrid/submit` returns HTTP `422` (invalid `target_backend`) or HTTP `503` (blocked/failed execution) with the `InvocationResult` JSON body.

### 2.3 `QUANTUM_LIVE` / `LIVE` Acceptance & Anti-Spoofing (`QB-03`)
- **QCG (`hybrid_runtime_orchestrator.py`, `web_server.py`):**
  - `_invoke_quantum_provider()` forwards `is_live_hardware`, `backend_device`, and `job_id` from `QiskitRuntimeHardwareAdapter`.
  - `_to_invocation_result()` surfaces `is_live_hardware`, `job_id`, and `backend_device` on `response`.
- **Samachar (`runtime/quantum_bridge_client.py`):**
  - `_validate_live_hardware_response()` accepts `QUANTUM_LIVE` / `LIVE` as HTTP `200`, `execution_state="HARDWARE"` only when:
    1. `invocation_id == evidence.trace_id` and `evidence.parent_trace_id == trace_id`.
    2. `is_live_hardware` is explicitly `True` (not `False` or omitted).
    3. `job_id` is non-empty and does not start with simulator prefixes (`aer-sim-`, `ibmsim-`).
    4. Backend/provider identity contains no simulator/mock markers (`aer`, `simulator`, `emulated`, `mock`, `local`, `ibmsim`, `sim`).
    5. Measurement `counts` are valid and non-empty (`sum > 0`) and `result_hash` is non-empty.
  - Verified results are persisted to `OutputStore` (`output/intelligence/{trace_id}/result.json` and `manifest.json`).

### 2.4 QCG GET Trace & Replay Lookup Alignment
- **`web_server.py`:**
  - Added `_resolve_mapped_trace_id()` and `_find_ledger_records()` helpers.
  - `GET /evidence/trace/{trace_id}` and `GET /telemetry/traces/{trace_id}` resolve `parent_trace_id` → child `trace_id` via `invocation_map.json` and search both `harness.ledger` and `_get_orchestrator().get_evidence_ledger()`.
  - `GET /replay/lineage/{trace_id}` falls back to `ReplayRegistry(qcg_config.REPLAY_REGISTRY_PATH)` when `harness.replay_auth` does not contain the `/hybrid/submit` record.

---

## 3. Executed Test & Integration Evidence (17 Dec 2026)

| Suite / Check | Environment & Isolation | Result | Scope & Limitations |
| --- | --- | --- | --- |
| Samachar `tests/test_quantum_bridge.py` | Python 3.12.10 (`bhiv-News-Ai\.venv`), pytest 9.2.0, `TestClient` + monkeypatched `requests.post` + `tmp_path` | **31 passed, 0 failed** (2 warnings) | Mocked QCG envelopes; includes `parent_trace_id` checks, `OutputStore` persistence, 1 positive `QUANTUM_LIVE` fixture test, and 8 anti-spoofing rejection cases |
| QCG `tests/test_web_server.py` + `tests/test_hybrid_runtime.py` | Python 3.12.10 (`bhiv-audit-venv`), pytest 9.0.3, isolated scratch `cwd`, `conftest.py` mocks `PlatformCapabilitySDK` | **54 passed, 0 failed** | Covers `/hybrid/submit` trace mapping, `/replay/lineage`, `/telemetry/traces`, and `/evidence/trace` parent-trace lookup, live-required/invalid-backend HTTP failures (`503`/`422`), `TraceStore` propagation, and mocked `QiskitRuntimeHardwareAdapter` live forwarding |
| Cross-repo local HTTP run (`verify_cross_repo_trace.py`) | Local QCG `uvicorn` on `127.0.0.1:18089` + Samachar `execute_quantum_bridge()` + `OutputStore` in temp dir | **3/3 PASS** | (1) Local simulator → Samachar `200 CLASSICAL_FALLBACK` with verified `parent_trace_id`/`qcg_trace_id` stored; (2) `require_live_hardware=True` + fallback allowed → `503 BLOCKED`; (3) invalid `target_backend` → `503 BLOCKED` |
| Physical IBM QPU run | Hardware | **Not run / Unverified** | No IBM Quantum token configured in inspected environment |

---

## 4. Confirmed Remaining Findings

### 4.1 `QB-04` — No Production Caller or Downstream Consumer Found
- Recursive inspection of non-test Python files in `unified_tools_backend/` and TS/JS files in `blackhole-frontend/` (excluding `node_modules`) confirmed:
  - `main.py` mounts `create_quantum_bridge_router()` (`/api/v1/intelligence/quantum-bridge`), but no Samachar route, service, or frontend component invokes it.
  - `quantum_bridge_client.py` writes only to local `OutputStore` and does not write to `BucketClient`. Public retrieval in `main.py` reads `OutputStore().read_by_trace_id(...)` only after a Bucket artifact lookup, and `guptachar_boundary.py` reads `OutputStore` only for Guptachar restricted records.
  - Therefore, end-to-end Samachar → QCG → downstream consumer consumption remains **UNVERIFIED**.

---

## 5. Outstanding Actions Required for P0 Closure

1. **Physical QPU Verification (QCG / Infra Owner):** Supply approved IBM Quantum credentials in an authorized environment and capture a genuine physical QPU job/backend receipt through Samachar → QCG `/hybrid/submit`.
2. **Ingress & Downstream Consumer Contract (Ganesh / Samachar Owner):** Identify the production Samachar caller, downstream consumer of `OutputStore` (or Bucket integration), schema, and acknowledgement contract, then run an end-to-end synthetic validation.
