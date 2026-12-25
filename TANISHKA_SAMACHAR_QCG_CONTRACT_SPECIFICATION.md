# TANISHKA SAMACHAR–QCG CONTRACT SPECIFICATION
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Work Package:** `WP-02` (Priority: **P0**)  
**Phase / Gate:** Phase B — Gate B (Contract Spec — **Awaiting Gate B Approval Before Gate C Code Changes**)  
**Date:** 2026-12-24  
**Verified Against:** `C:\Users\Tanishka\Desktop\bhiv-QCG-audit\web_server.py` (`L816-850`, `L934-1002`) & `hybrid_runtime_orchestrator.py` (`L195-209`, `L429-568`)

---

## 1. Authoritative QCG Endpoints Consumed

Base URL resolved from `QCG_BASE_URL` → `QCG_URL` → default `https://qsutra.blackholeinfiverse.com` (never defaults to `localhost:8000`).

| Endpoint | Purpose | Auth | Failure Behavior |
| :--- | :--- | :--- | :--- |
| `GET /quantum/backends` | Discover simulator vs live QPU availability honestly | None observed in `bhiv-QCG-audit` | Non-fatal warning if unavailable; `requires_live_hardware=True` fails closed (`503 BLOCKED`) |
| `POST /quantum/validate` | Pre-submit OpenQASM 3.0 / 2.0 syntax & depth validation | None observed in `bhiv-QCG-audit` | HTTP `422` or `valid=False` fails closed (`422 QCG_VALIDATION_FAILED`) — never submits |
| `POST /hybrid/submit` | Primary governed execution endpoint | Optional `Authorization: Bearer <token>` if configured | Strict envelope validation; see Sections 3–5 |
| `GET /evidence/certificate/{trace_id}` | Fetch Merkle / ECDSA execution certificate | None observed in `bhiv-QCG-audit` | Best-effort; errors recorded in `evidence.certificate_error` without discarding counts. **Note `NEW-06`:** QCG currently signs with an ephemeral key per call. |

> **Do NOT use `GET /quantum/jobs/{job_id}` as live hardware proof (`NEW-07`)** — when `QISKIT_IBM_TOKEN` is unset, QCG returns hardcoded mock counts `{"00": 512, "11": 512}` for `aer-`/`ibmjob-` prefixes (`web_server.py:1209-1215`).

---

## 2. Canonical Outbound Request Schema (`POST /hybrid/submit`)

Aligned with `HybridSubmitRequest` (`bhiv-QCG-audit/web_server.py:853-868`):

```json
{
  "workload": {
    "workload_id": "SAM-QBG-<12-hex>",
    "trace_id": "SAM-QBG-<12-hex>",
    "qasm_payload": "OPENQASM 3.0;\n...",
    "shots": 1024,
    "seed": 42
  },
  "workload_type": "QUANTUM",
  "problem_size": 4,
  "shots": 1024,
  "target_backend": "aer_simulator",
  "is_qubo_compatible": true,
  "requires_entanglement": true,
  "requires_live_hardware": false,
  "classical_fallback_acceptable": true,
  "parent_trace_id": "SAM-QBG-<12-hex>"
}
```

### Trace & Correlation Rules
- `samachar_trace_id`: Always generated uniquely per quantum execution (`SAM-QBG-<12-hex>`).
- `source_trace_id`: Immutable pointer to the verified public Samachar classical record in `OutputStore` (**never overwritten — fixes `NEW-04`**).
- `parent_trace_id`: Sent as `samachar_trace_id` (and mirrored into `workload.trace_id` per `web_server.py:949-950`).
- **Response correlation rules:**
  1. **Mandatory:** `invocation_id` is non-empty string, `evidence.trace_id` is non-empty string, and **`invocation_id == evidence.trace_id`**.
  2. **Optional unless present:** If `evidence.parent_trace_id` or `response.parent_trace_id` is present and non-null, it **must** equal `samachar_trace_id` (mismatch → reject as invalid contract). If absent/null (older deployed QCG), accept with `parent_trace_correlation = "ABSENT_OPTIONAL"` and `trace_correlation_verified = True` (matching `invocation_id == evidence.trace_id` verified).

---

## 3. Canonical Execution Mode & State Mapping

| QCG `classification` | QCG `execution_path` | Additional Proof Required | Canonical `execution_state` | HTTP Status | `is_simulator` | `is_live_hardware` |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: |
| `QUANTUM_LOCAL` | `LOCAL` (or `SIMULATED`) | Valid non-empty `counts` dict, non-negative ints, `sum(counts) > 0`, `invocation_id == evidence.trace_id` | **`COMPLETED_SIMULATED`** | `200` | `true` | `false` |
| `QUANTUM_SIMULATED` | `SIMULATED` (or `LOCAL`) | Valid non-empty `counts` dict, non-negative ints, `sum(counts) > 0`, `invocation_id == evidence.trace_id` | **`COMPLETED_SIMULATED`** | `200` | `true` | `false` |
| `QUANTUM_LIVE` | `LIVE` | **ALL** live provenance checks pass: `is_live_hardware is True`, non-empty `job_id` not starting with `aer-sim-`/`ibmsim-`, non-empty backend identity not matching `/(aer|simulator|emulated|mock|local|ibmsim|\bsim\b)/i`, valid `counts`, non-empty `result_hash`, `invocation_id == evidence.trace_id` | **`COMPLETED_HARDWARE`** | `200` | `false` | `true` |
| `QUANTUM_LIVE` | `LIVE` | **Fails** any live provenance check above | **`BLOCKED`** | `503` | `false` | `false` |
| Any | `BLOCKED` (HTTP 200 or 503) | Explicit QCG block (`execution_path=="BLOCKED"` or `classification=="BLOCKED"`) | **`BLOCKED`** | `503` | `false` | `false` |
| `CLASSICAL` | `FALLBACK` | Valid envelope, `requires_live_hardware=False` AND `classical_fallback_acceptable=True` | **`CLASSICAL_FALLBACK`** | `200` | `false` | `false` |
| `CLASSICAL` | `FALLBACK` | `requires_live_hardware=True` OR `classical_fallback_acceptable=False` | **`BLOCKED`** | `503` | `false` | `false` |
| `HYBRID` | `SIMULATED`/`LOCAL` | Valid counts & trace IDs | **`COMPLETED_SIMULATED`** (with `qcg.classification="HYBRID"`) | `200` | `true` | `false` |
| `HYBRID` | `LIVE` | Same full live provenance checks as `QUANTUM_LIVE` | **`COMPLETED_HARDWARE`** (with `qcg.classification="HYBRID"`) | `200` | `false` | `true` |
| Unknown / invalid / missing | Any | Fails allow-list validation | **Rejected** (`CLASSICAL_FALLBACK` if allowed & not live-required; else `503 BLOCKED`) | `200`/`503` | `false` | `false` |

> **Critical rule (`NEW-02`):** Explicit `BLOCKED` from QCG (whether HTTP 503 OR HTTP 200) **never** converts into `CLASSICAL_FALLBACK` or fabricated quantum success.

---

## 4. Canonical Lifecycle States (End-to-End Job Tracking)

Orthogonal to `execution_state`, every Samachar Quantum Bridge record carries a canonical `lifecycle_state`:
- `SUBMITTED` — request passed auth, Guptachar, and eligibility checks.
- `ACCEPTED` — workload formulated and QASM validated.
- `QUEUED` — awaiting remote/QCG scheduling (future async mode).
- `RUNNING` — QCG `/hybrid/submit` in flight.
- `COMPLETED` — finished truthfully (`COMPLETED_SIMULATED`, `COMPLETED_HARDWARE`, or `CLASSICAL_FALLBACK`).
- `FAILED` — malformed payload, validation error (`422`), or unrecoverable runtime error.
- `BLOCKED` — hardware unavailable, policy/classification block, or fallback forbidden (`503` / `403`).
- `CANCELLED` — explicitly cancelled before completion (reserved for async queue).

---

## 5. Mandatory 11 Contract Test Scenarios (WP-02)

| # | Scenario | Input / Mocked QCG Response | Expected Samachar Outcome |
| :---: | :--- | :--- | :--- |
| 1 | **Classical execution** | HTTP 200, `status="SUCCESS"`, `classification="CLASSICAL"`, `execution_path="FALLBACK"`, matching IDs | `200`, `execution_state="CLASSICAL_FALLBACK"`, `counts=None`, real exact classical baseline (or `503 BLOCKED` if fallback forbidden) |
| 2 | **Simulator execution** | HTTP 200, `classification="QUANTUM_LOCAL"` or `"QUANTUM_SIMULATED"`, `execution_path="LOCAL"`/`"SIMULATED"`, valid `counts`, matching IDs | `200`, `execution_state="COMPLETED_SIMULATED"`, `is_simulator=True`, `is_live_hardware=False`, raw `counts` preserved & decoded |
| 3 | **Hybrid execution** | HTTP 200, `classification="HYBRID"`, `execution_path="SIMULATED"` (no live proof), valid `counts`, matching IDs | `200`, `execution_state="COMPLETED_SIMULATED"`, `qcg.classification="HYBRID"`, `is_simulator=True`, `is_live_hardware=False` |
| 4 | **Hardware metadata** | (a) Verified `QUANTUM_LIVE`+`LIVE` with `is_live_hardware=True`, non-sim `job_id`, real backend name, `counts`, `result_hash`; (b) Fake `QUANTUM_LIVE` with `aer-sim-*` / `ibm_brisbane_mock` / missing `result_hash` | (a) `200 COMPLETED_HARDWARE`, `is_live_hardware=True`; (b) `503 BLOCKED`, `is_live_hardware=False` |
| 5 | **Missing evidence** | HTTP 200 with `evidence={}` or missing `evidence.trace_id` or missing `invocation_id` | Rejected (never accepted as quantum): `503 BLOCKED` when fallback disallowed; `200 CLASSICAL_FALLBACK` with `fallback_reason` if allowed & not live-required |
| 6 | **Mismatched trace** | HTTP 200 with `invocation_id="QCG-A"`, `evidence.trace_id="QCG-B"`, OR present `parent_trace_id="OTHER"` | Rejected: `503 BLOCKED` (`trace_correlation_verified=False`) when fallback disallowed; honest fallback otherwise |
| 7 | **Invalid mode** | HTTP 200 with `classification="QUANTUM_MAGIC"` or `execution_path="WARP"` | Rejected (not in allow-list): `503 BLOCKED` or honest `CLASSICAL_FALLBACK` |
| 8 | **Malformed JSON** | HTTP 200 or 503 with invalid/HTML body or non-dict JSON (e.g., `[]`) | Never crashes with 500; `200 CLASSICAL_FALLBACK` (if non-live & fallback allowed) or `503 BLOCKED` |
| 9 | **Timeout** | `httpx.ReadTimeout` / `ConnectTimeout` on `/hybrid/submit` | `200 CLASSICAL_FALLBACK` (if non-live & fallback allowed, `counts=None`) or `503 BLOCKED` (if `requires_live_hardware=True` or fallback disallowed) |
| 10 | **Duplicate submission** | Identical eligible request submitted twice (including after simulated restart) | First run hits QCG (`replay.status="MISS"`); second run returns persisted record (`replay.status="HIT"`, same `trace_id`, zero duplicate QCG POSTs) |
| 11 | **Authentication failure** | (a) Inbound unauthenticated / guest request to Samachar; (b) QCG returns HTTP `401` / `403` | (a) `401` / `403 signin_required`, zero QCG calls; (b) Failed closed as `503 BLOCKED` (or `QCGAuthError` surfaced transparently — never fabricated success) |

---

## 6. Classification & Error Preservation

- Missing, null, malformed, or restricted classification (`route != "samachar"`, `sensitivity_level != "public"`, `is_sensitive is not False`, `truth_level < 2`, or `GUP-` prefix) → **HTTP `403 BLOCKED`**, zero outbound QCG calls.
- Output retrieval for any restricted/malformed record → **HTTP `404`** (prevents existence oracle).
- HTTP `503` `BLOCKED` payload includes: `status="BLOCKED"`, `bridge_status="BLOCKED"`, `execution_state="BLOCKED"`, `lifecycle_state="BLOCKED"`, `blocked_reason`, `trace_id`, `source_trace_id`, `is_simulator=False`, `is_live_hardware=False`.
