# TANISHKA FRONTEND INTEGRATION HANDOFF
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Work Package:** `WP-07` (Priority: **P1**)  
**Phase / Gate:** Phase G — Readiness & Backend Contract Handoff (**No Frontend UI Edits Performed — Ownership Unconfirmed**)  
**Date:** 2026-12-24  

---

## 1. Current Frontend Inspection Findings (`blackhole-frontend/`)

- **Quantum Bridge integration status:** **Not implemented (GAP-006 Verified)**.
- Repo-wide scan across `*.ts`, `*.tsx`, `*.js`, `*.jsx`, `*.json` (excluding `node_modules` / `.next`) found **zero** calls to `/api/v1/quantum/*`, `/api/v1/intelligence/quantum-bridge`, `qcg`, `qal`, `mqr`, or `qubo`.
- Single keyword match: `blackhole-frontend/lib/newsStorage.ts:166` (news category regex containing `quantum`).
- `blackhole-frontend/docs/integration_map.md` documents only Sankalp, Noopur, and Seeya integrations — **no Quantum Bridge owner or contract is currently defined in the frontend**.
- **Rule honored:** No files in `blackhole-frontend/` were edited because ownership has not been confirmed by Ganesh.

---

## 2. Backend Contract Specification for Frontend Integration

All requests use existing BHIV Auth (`blackhole_token` HttpOnly cookie or `Authorization: Bearer <jwt>`). Guest tokens are rejected with HTTP `403 {"code": "signin_required"}` on submission endpoints.

### 2.1 Backend Discovery (Optional Pre-Check)
- **Endpoint:** `GET /api/v1/quantum/backends` (`require_read_access`)
- **UI Rule:** Use `backends.aer_simulator_available` and `backends.live_qpu_available` to render truthful capability badges. **Never** show "Quantum Hardware Ready" when `live_qpu_available === false`.

### 2.2 Submit Quantum Workload (Canonical)
- **Endpoint:** `POST /api/v1/quantum/bridge` (`require_real_user`)
- **Legacy Alias:** `POST /api/v1/intelligence/quantum-bridge` (`require_real_user`, thin adapter)
- **Core Request Fields (Public Samachar Records Only):**
```json
{
  "workload_type": "CLAIM_CONFLICT_MAXCUT",
  "source_trace_id": "SAM-CLASSICAL-123456",
  "shots": 1024,
  "target_backend": "aer_simulator",
  "requires_live_hardware": false,
  "classical_fallback_acceptable": true
}
```
> **Guptachar Exclusion Invariant:** Restricted records (`GUP-*`, `route="guptachar"`, `sensitivity_level="restricted"`, `is_sensitive=true`, or `truth_level < 2`) **must never** be surfaced in public frontend views or submitted from public UI routes. The backend enforces HTTP `403 BLOCKED` on submission and HTTP `404` on retrieval.

### 2.3 Poll Execution Status *(Proposed Gate C Addition)*
- **Endpoint:** `GET /api/v1/quantum/bridge/{trace_id}/status` (`require_read_access`)
- **Response Fields:**
```json
{
  "trace_id": "SAM-QBG-a1b2c3d4e5f6",
  "source_trace_id": "SAM-CLASSICAL-123456",
  "parent_trace_id": "SAM-QBG-a1b2c3d4e5f6",
  "qcg_trace_id": "qcg-uuid-...",
  "lifecycle_state": "COMPLETED",
  "execution_state": "COMPLETED_SIMULATED",
  "is_simulator": true,
  "is_live_hardware": false,
  "updated_at": "2026-12-24T00:00:00Z"
}
```

### 2.4 Retrieve Full Result & Provenance
- **Endpoint:** `GET /api/v1/quantum/bridge/{trace_id}` (`require_read_access`)
- **Must Display Truthfully in UI:**
  1. **Trace IDs:** `trace_id`, `source_trace_id` (link back to original classical Samachar analysis), `qcg.invocation_id`, `evidence.trace_id`.
  2. **Execution Mode Badge (Exact Mapping):**
     - `COMPLETED_SIMULATED` → badge **"Simulator (Aer — not physical QPU)"**
     - `COMPLETED_HARDWARE` → badge **"IBM Quantum QPU (Verified)"** (only when `is_live_hardware === true` and `job_id` present)
     - `CLASSICAL_FALLBACK` → badge **"Classical Fallback (Exact)"**
     - `CLASSICAL_ONLY` → badge **"Classical Only (Ineligible for Quantum)"**
     - `BLOCKED` → badge **"Blocked"** + `blocked_reason`
  3. **Decoded Intelligence Panel (Never Raw Bitstrings Alone):**
     - Domain variable assignments (mapped after `bitstring[::-1]`)
     - Feasibility status (`feasible_solution_probability`)
     - Separate metrics: `exact_classical_optimum`, `best_sampled_feasible_solution`, `modal_bitstring` (clearly tagged feasible/infeasible), `expected_objective`, `approximation_ratio`
     - **Explicit UI warning:** *Never label raw shot frequency (`count / shots`) as "confidence %".*
  4. **Provenance Panel:**
     - `output_manifest.output_sha256`, `replay.status` (`MISS` / `HIT`), `evidence.merkle_root`, `evidence.certificate_fetched`, `evidence.certificate_error`
     - Honest caveat while `NEW-06` is open in QCG: certificate signature key is currently ephemeral per request on QCG.

### 2.5 Error Payload Handling

| HTTP Status | Meaning | Required UI Behavior |
| :---: | :--- | :--- |
| `401` | Unauthenticated | Redirect/prompt BHIV sign-in |
| `403` | Guest (`signin_required`) or restricted/invalid classification (`BLOCKED`) | Show permission notice; do not retry automatically |
| `404` | Result missing or restricted (`GUP-`) | Show "Not found" (never distinguish restricted vs missing) |
| `422` | Invalid workload / OpenQASM compilation failure | Display validation error detail; stay on form |
| `503` | `BLOCKED` (hardware unavailable, fallback forbidden, QCG error) | Display `blocked_reason` honestly; **never** render as success or simulator fallback |
