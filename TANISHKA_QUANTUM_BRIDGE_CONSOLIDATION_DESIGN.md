# TANISHKA QUANTUM BRIDGE CONSOLIDATION DESIGN
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Work Package:** `WP-01` (Priority: **P0**)  
**Phase / Gate:** Phase B — Gate B (Design Deliverable — **Awaiting Gate B Approval & Branch Confirmation Before Gate C Implementation**)  
**Date:** 2026-12-24  
**Gate A Approval Evidence:** Approved by Ganesh Vishwakarma on 2026-12-24 (no external approval ref ID supplied).

---

## 1. Objective

Eliminate **GAP-001** (two competing Quantum Bridge implementations) by establishing **one canonical internal Quantum Bridge service** in `unified_tools_backend/quantum_bridge/`, keeping both existing HTTP route families alive as **thin backward-compatible adapters** while preserving every existing security, classification, persistence, replay, and classical-intelligence guarantee.

---

## 2. Side-by-Side Comparison of Existing Implementations

| Capability | Impl A: `unified_tools_backend/quantum_bridge/` | Impl B: `unified_tools_backend/runtime/quantum_bridge_client.py` | Canonical Target (`quantum_bridge/` v2.0.0) |
| :--- | :--- | :--- | :--- |
| **HTTP Routes** | `GET /api/v1/quantum/backends`<br>`POST /api/v1/quantum/bridge`<br>`GET /api/v1/quantum/bridge/{trace_id}` | `POST /api/v1/intelligence/quantum-bridge` | Both route families preserved as **thin adapters** calling `QuantumBridgeService` |
| **Auth Middleware** | `require_real_user` (POST), `require_read_access` (GET) via `auth/bhiv_auth.py` | `require_real_user` (`main.py:8061`) | **Preserved verbatim** — never weakened |
| **Guptachar & Classification Guard** | Optional `source_trace_id` check; **bypassed when omitted or when stored record lacks `"classification"` key (`NEW-01`)** | Strict explicit public classification (`route=samachar`, `sensitivity_level=public`, `is_sensitive=False`, `truth_level>=2`) + mandatory `OutputStore` public record | **Unified fail-closed guard** using `is_public_retrieval_blocked()` on **all** eligible workloads (fixes `NEW-01`) |
| **HTTP Client** | `httpx` (`qcg_client.py`) | `requests` (`quantum_bridge_client.py`) | **Single `httpx`-based `QCGClient`** with injectable `httpx.Client` for deterministic contract tests |
| **QCG Endpoints Used** | `/quantum/backends`, `/quantum/validate`, `/hybrid/submit`, `/evidence/certificate/{trace_id}` | `/hybrid/submit` only | Configurable preflight (`backends`, `validate`), mandatory `/hybrid/submit`, best-effort `/evidence/certificate/{trace_id}` (with `NEW-06` caveat logged) |
| **OpenQASM Dialect** | OpenQASM 3.0 (`qubit[n] q;`) | OpenQASM 2.0 (`qreg q[n];`) | **Single canonical QASM dialect: OpenQASM 3.0** (`circuit_format="OPENQASM_3"`) for generated workloads; `EXPLICIT_OPENQASM` accepts both 3.0 and 2.0 |
| **Qubit & Shot Bounds** | `2–4` qubits, `1–8192` shots (default `1024`) | `2–6` qubits, `1–4096` shots (default `128`) | **`2–6` qubits** (pilot bounded to `2–4` or `6` per Ganesh approval), shots `1–4096` (default `1024`) |
| **Trace Correlation** | Omits `parent_trace_id`; skips `invocation_id == evidence.trace_id` | Sends `parent_trace_id`; rejects valid responses missing `parent_trace_id` | **Always sends `parent_trace_id = samachar_trace_id`**; **enforces `invocation_id == evidence.trace_id`**; treats returned `parent_trace_id` as **optional unless present** (must match if present) |
| **Accepted Quantum Modes** | Accepts `LOCAL`/`SIMULATED`/`LIVE` — **conflates all as `QUANTUM_EXECUTED` (`NEW-03`)** | **Rejects `QUANTUM_LOCAL` & `QUANTUM_SIMULATED` (`GAP-002`)** | Accepts `QUANTUM_LOCAL`/`QUANTUM_SIMULATED` → `COMPLETED_SIMULATED`; `QUANTUM_LIVE` → `COMPLETED_HARDWARE` **only** with full `_validate_live_hardware_response()` proof |
| **BLOCKED Semantics** | HTTP 503 `BLOCKED` → HTTP 503 `BLOCKED` | HTTP 200 `BLOCKED` silently falls back when `allow_classical_fallback=True` (`NEW-02`) | **HTTP 503 `BLOCKED` always preserved** whenever QCG reports `execution_path="BLOCKED"` or `classification="BLOCKED"` (regardless of HTTP status or fallback flag) |
| **Classical Fallback Solver** | Subset scorer over `range(1, 1<<n)` — **skips empty set `0` (`NEW-09`)** | Exact MaxCut over `range(1<<n)` | Canonical exact brute-force baseline over `range(1<<n)` matching the workload's objective & constraints |
| **OutputStore Key Safety** | Generates fresh `SAM-QBG-*` `trace_id` | **Reuses input `req.trace_id` — overwrites original classical record (`NEW-04`)** | **Always writes under new `SAM-QBG-*` `trace_id`**; links immutable source via `source_trace_id` / `parent_trace_id` |
| **ReplayStore Durability** | Scoped WAL SQLite (`("quantum_bridge", "2.0.0")`) / JSON override | **None** | **Mandatory scoped `ReplayStore`** + idempotent duplicate handling |
| **Bucket & Cyber-Kavach** | **Not wired** | Optional `BUCKET_URL` + `CYBER_KAVACH_URL` | **Both preserved** (non-sensitive metadata only, never mutating execution truth on failure) |
| **Result Decoding** | **Not implemented (`GAP-003`)** | **Not implemented (`GAP-003`)** | Canonical `decode_quantum_counts()` with `bitstring[::-1]`, feasibility check, objective recomputation, baseline comparison |

---

## 3. Canonical Internal Architecture

```text
unified_tools_backend/quantum_bridge/
├── __init__.py          # Public exports for canonical service & models
├── models.py            # Canonical Pydantic v2 schemas, LifecycleState enum, ExecutionOutcome enum, response normalizer
├── eligibility.py       # Classical-first eligibility gate + fail-closed Guptachar/classification guard (NEW-01 fix)
├── formulation.py       # WP-03: Bounded intelligence-to-QUBO/graph formulation + exact classical baseline (post-pilot approval)
├── translator.py        # Deterministic OpenQASM 3.0 compiler (QASM 2.0 accepted for EXPLICIT_OPENQASM)
├── qcg_client.py        # Canonical httpx QCG client (/quantum/backends, /quantum/validate, /hybrid/submit, /evidence/certificate)
├── live_verifier.py     # Provenance verification for QUANTUM_LIVE (extracted from Impl B _validate_live_hardware_response)
├── decoder.py           # WP-04: decode_quantum_counts() with bitstring[::-1], constraint & objective verification
├── fallback.py          # Honest exact classical fallback (no fabricated counts, explicit range(1<<n))
├── persistence.py       # Atomic OutputStore (fresh SAM-QBG-* id) + ReplayStore + optional Bucket + optional Cyber-Kavach
└── service.py           # Canonical QuantumBridgeService orchestrating full lifecycle
```

### Thin Backward-Compatible Adapters

1. **Canonical Route Family (`main.py`):**
   - `GET /api/v1/quantum/backends` (`require_read_access`) → delegates to `QCGClient.get_backends()`.
   - `POST /api/v1/quantum/bridge` (`require_real_user`) → delegates to `QuantumBridgeService.execute()`.
   - `GET /api/v1/quantum/bridge/{trace_id}` (`require_read_access`) → reads canonical persisted record from `OutputStore` with strict `is_public_retrieval_blocked()` check.
   - `GET /api/v1/quantum/bridge/{trace_id}/status` *(new — WP-07 readiness)* (`require_read_access`) → returns canonical lifecycle state, `execution_state`, `trace_id`, `parent_trace_id`, `qcg_trace_id`, timestamps (never leaks restricted records).
2. **Legacy Adapter (`unified_tools_backend/runtime/quantum_bridge_client.py`):**
   - Preserves `create_quantum_bridge_router(dependencies=[Depends(require_real_user)])` for `POST /api/v1/intelligence/quantum-bridge`.
   - Converts legacy `signal_correlation_maxcut` payload (`num_nodes`, `edges`, `gamma`, `beta`, `allow_classical_fallback`, `require_live_hardware`, `classification`) into canonical `QuantumBridgeRequest`.
   - Calls `QuantumBridgeService.execute(canonical_request)`.
   - Projects canonical response back into legacy fields (`status`, `execution_state`, `trace_id`, `source_trace_id`, `parent_trace_id`, `qcg_trace_id`, `trace_correlation_verified`, `counts`, `classical_result`, `decoded_result`, `output_reference`, `bucket_status`, `cyber_kavach_status`) — keeping HTTP `503` for `BLOCKED`, `403` for restricted/unclassified, and `200` for `CLASSICAL_ONLY` / `CLASSICAL_FALLBACK` / `COMPLETED_SIMULATED` / `COMPLETED_HARDWARE`.
   - Also preserves import compatibility for `solve_maxcut_classical` and `translate_correlation_graph_to_qasm` (marked deprecated thin wrappers) so external scripts/tests do not break.

---

## 4. Non-Negotiable Preservation Checklist

The following MUST remain intact during Gate C implementation:
- `require_real_user` on **both** `POST /api/v1/quantum/bridge` and `POST /api/v1/intelligence/quantum-bridge`.
- `require_read_access` on all `GET /api/v1/quantum/*` endpoints.
- `is_public_retrieval_blocked` fail-closed guard on input validation AND output retrieval.
- `OutputStore` atomic writes with SHA-256 manifest verification — **original classical Samachar record NEVER overwritten** (`NEW-04`).
- `ReplayStore` WAL SQLite default (`<OUTPUT_STORAGE_ROOT>/replay_store.db`) and `REPLAY_STORE_PATH` JSON override.
- Optional `BucketClient` persistence when `BUCKET_URL` is configured (does not break local-only mode).
- Optional `CyberKavachClient` emission when `CYBER_KAVACH_URL` + `CYBER_KAVACH_API_KEY` are configured (metadata only, never alters truth on error).
- Classical Samachar pipelines (`/api/v1/intelligence/manual`, live feed, vetting, `ConflictDetector`) functioning identically when QCG is disabled or unreachable.

---

## 5. Finding-by-Finding Resolution Map

| Finding ID | How This Design Resolves It | Owner |
| :--- | :--- | :--- |
| **GAP-001** | Single `QuantumBridgeService` + thin adapters for both route families | Tanishka (Gate C) |
| **GAP-002** | Strict `invocation_id == evidence.trace_id`, optional `parent_trace_id`, simulator modes accepted truthfully (`COMPLETED_SIMULATED`) | Tanishka (Gate C) |
| **GAP-003** | Adds `formulation.py` (post-pilot approval) and `decoder.py` (`decode_quantum_counts`, `bitstring[::-1]`, baseline comparison) | Tanishka (Gate D) |
| **GAP-004** | Documented external dependency — QCG bypasses QAL/MQR (`hybrid_runtime_orchestrator.py:429-568`) | Ganesh / Dhiraj |
| **GAP-005** | Documented external dependency — QAL scientific corrections (repo not local) | Ganesh |
| **GAP-006** | Backend exposes submit/status/result contracts; handoff documented in `TANISHKA_FRONTEND_INTEGRATION_HANDOFF.md` | Pending frontend owner |
| **GAP-007** | Documented external dependency — VAJRA/ICR provenance sync (`VAJRA_TANTRA_SECRET`) | Pritesh / Ganesh |
| **GAP-008** | Documented external dependency — IBM QPU credentials & `QISKIT_IBM_TOKEN` vs `IBM_QUANTUM_TOKEN` (`NEW-05`) | Dhiraj / Ops |
| **NEW-01** | Fail-closed classification & public `OutputStore` check mandatory for ALL eligible workloads; missing `"classification"` key = blocked (`403`) | Tanishka (Gate C) |
| **NEW-02** | Any explicit QCG `BLOCKED` response (HTTP 200 or 503) returns HTTP `503 BLOCKED` — never converted to `CLASSICAL_FALLBACK` | Tanishka (Gate C) |
| **NEW-03** | Eliminates conflated `QUANTUM_EXECUTED`; requires `_validate_live_hardware_response()` for `COMPLETED_HARDWARE` | Tanishka (Gate C) |
| **NEW-04** | Quantum execution always persists under fresh `SAM-QBG-*` `trace_id`, linking `source_trace_id` immutably | Tanishka (Gate C) |
| **NEW-06** | QCG ephemeral ECDSA keypair & mock Merkle proof tracked in `TANISHKA_CROSS_OWNER_DEPENDENCIES.md`; Samachar records `certificate_key_pinning_verified=False` honestly | Ganesh / Kanishk (QCG) |
| **NEW-07** | QCG unseeded `AerSimulator`, non-atomic `invocation_map.json`, mock `/quantum/jobs/{id}` tracked externally; Samachar records `seed` metadata and ignores `/quantum/jobs` mock | Ganesh / Dhiraj (QCG) |
| **NEW-08** | Both `test_quantum_bridge.py` and `test_quantum_bridge_qcg.py` updated atomically against canonical contract + 11 contract scenario tests | Tanishka (Gate C) |
| **NEW-09** | Classical fallback enumerates `range(1<<n)` (or explicitly declares constraint when `∑x_i >= 1` is required by pilot) | Tanishka (Gate C/D) |
| **NEW-10** | Branch/worktree strategy held at Gate B awaiting Ganesh decision before editing code | Ganesh |

---

## 6. Gate B Regression Test Plan (for Gate C)

1. Both `POST /api/v1/quantum/bridge` and `POST /api/v1/intelligence/quantum-bridge` produce identical canonical execution semantics for equivalent workloads.
2. Unauthenticated → `401`; Guest → `403 signin_required`; `GUP-` or missing/malformed/restricted classification → `403 BLOCKED` with zero QCG calls.
3. Original classical Samachar `OutputStore` record bytes & SHA-256 hash remain unchanged after Quantum Bridge runs referencing it as `source_trace_id`.
4. All 11 QCG contract scenarios pass (see `TANISHKA_SAMACHAR_QCG_CONTRACT_SPECIFICATION.md`).
5. Classical intelligence endpoints pass when `QCG_ENABLE_QUANTUM_BRIDGE=false` or QCG is unreachable.
