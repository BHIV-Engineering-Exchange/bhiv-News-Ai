# TANISHKA REMAINING BLOCKERS AND LIMITATIONS
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Branch:** `tanishka/quantum-integration-gate-c`  
**Date:** 2026-12-24  

---

## 1. Closed Inside Authorized `bhiv-News-Ai` Scope (Gate C–E)

- **B-01** (branch strategy) — resolved (`tanishka/quantum-integration-gate-c` from `2625c29`).
- **B-02** (pilot use case) — resolved (claim-conflict resolution, 2–4 qubits).
- **B-03** (frontend ownership) — resolved (handoff-only, zero frontend edits).
- **E-01** (separate quantum venv) — resolved (`qiskit 2.6.3`, `qiskit-aer 0.18.4`, `qiskit-qasm3-import 0.6.0`, `scipy 1.18.1` installed in scratch `venv-quantum`; project `.venv` untouched).
- **GAP-001**, **GAP-002**, **GAP-003**, **NEW-01**, **NEW-02**, **NEW-03**, **NEW-04**, **NEW-08**, **NEW-09** — all fixed & verified by automated tests.

---

## 2. Remaining External Blockers & Open Items

| # | Blocker / Limitation | Owner | Status | Notes |
| :---: | :--- | :--- | :---: | :--- |
| **1** | **GAP-004: Live QCG bypasses QAL & MQR** | Ganesh / Dhiraj | **Dependency-blocked** | `bhiv-QCG-audit/hybrid_runtime_orchestrator.py:429-568` runs local `AerSimulator()` directly; MQR repo not local. |
| **2** | **GAP-005: QAL scientific defects & missing local repo** | Ganesh | **Dependency-blocked** | `BHIV_Quantum_Application_Layer` not checked out locally; cannot audit QAL source defects directly. |
| **3** | **GAP-006: Frontend UI not implemented** | Pending frontend owner | **Handoff complete** | Out of authorized scope; backend contract & status endpoint delivered. |
| **4** | **GAP-007: VAJRA & ICR provenance sync** | Pritesh / Ganesh | **Dependency-blocked** | `VAJRA_TANTRA_SECRET` unset in QCG; no VAJRA/ICR connectors in Samachar; repos not local. |
| **5** | **GAP-008 + NEW-05: No IBM QPU credentials (`QISKIT_IBM_TOKEN` vs `IBM_QUANTUM_TOKEN`)** | Dhiraj / Ops | **`BLOCKED_EXTERNAL_DEPENDENCY`** | Physical QPU execution unavailable; QCG checks `QISKIT_IBM_TOKEN`. |
| **6** | **NEW-06: QCG ephemeral cert keypair & mock Merkle proof** | Ganesh / Kanishk | **Open (External)** | Samachar honestly reports `certificate_key_pinning_verified: false`. |
| **7** | **NEW-07: QCG unseeded Aer, non-atomic `invocation_map.json`, mock `/quantum/jobs`** | Ganesh / Dhiraj | **Open (External)** | Samachar passes `seed` in `workload` and ignores `/quantum/jobs` mock endpoint. |
| **8** | **Live remote QCG (`qsutra.blackholeinfiverse.com`) smoke test** | Ops / Tanishka | **Not run in sandbox** | E2E proof executed real `qiskit_aer.AerSimulator` via local `httpx.MockTransport` envelope. |
| **9** | **DEP-10: External `BUCKET_URL` & stale `parent_hash` retry** | Ganesh / Bucket Owner | **Open (External)** | Unit-tested via mocks (`LOCAL_ONLY`, `PERSISTED`, `BUCKET_FAILED`). |
| **10** | **DEP-11: Formal security review** | Ishan | **Pending review** | Synthetic restricted tests passing; awaiting Ishan sign-off. |
| **11** | **Missing 19-page assignment PDF** | Ganesh / User | **Not attached** | All work grounded in prompt specification and live source code. |

---

## 3. Technical Observations (Non-Blocking)

1. **C4 QAOA shot count delta (`552/1024` vs `555/1024`):** Exact shot-level reproduction is **not** claimed; `-3` shot delta reflects Qiskit `2.6.3` / Aer `0.18.4` RNG vs reference version. Matching `expected_cut = 3.037109` and `approximation_ratio = 0.759277` retained at optimal `p=1` angles `(-pi/8, +pi/8)`.
2. **Unscaled QAOA weights in pilot:** Edge weight `3.8` (`factual_contradiction` + `opposing_claim`) multiplies `gamma` directly; normalizing edge weights by `max(w)` prior to QAOA is recommended as a follow-up optimization task.
3. **TFIM Aer finite-shot variance:** `1024`-shot Aer estimate (`-1.425781`) is a finite-shot variance estimate, not an exact ground-state energy (exact = `-1.4142135623730947` via matrix diagonalization).
4. **Resolved in final pre-push review:** `ReplayStore._connect()` SQLite handle cleanup on Windows fixed via `contextlib.closing(...)` (`WinError 32` eliminated; E2E proof exits `0`).
