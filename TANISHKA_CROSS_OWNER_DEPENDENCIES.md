# TANISHKA CROSS-OWNER DEPENDENCIES
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Phase / Gate:** Gate B Complete — External & Cross-Owner Dependency Register  
**Date:** 2026-12-24  

No independently owned repository (`bhiv-QCG`, QAL, MQR, VAJRA, ICR, `bhiv-cybersecurity`, `BHIV-BIQOS`) or unapproved frontend (`blackhole-frontend/`) was modified.

---

## 1. Assigned Cross-Repository Dependencies

| ID | Gap / Finding | Component & Exact File / Line | Required Change | Reason | Responsible Owner(s) | Status | Evidence Needed to Close |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **DEP-01** | **GAP-004** | `bhiv-QCG-audit/hybrid_runtime_orchestrator.py:429-568` | Route `/hybrid/submit` quantum execution through QAL (math formulation/algorithms) and MQR (simulator/QPU runtime) instead of calling `AerSimulator()` and `QiskitRuntimeHardwareAdapter` directly. | Restores ecosystem separation of concerns so Samachar → QCG → QAL → MQR actually executes end-to-end. | **Ganesh / Dhiraj** | **Dependency-blocked** | Trace log & integration test showing `/hybrid/submit` invoking QAL & MQR with preserved `trace_id` / `parent_trace_id`. |
| **DEP-02** | **GAP-005** | `BHIV_Quantum_Application_Layer` (repo **not checked out locally**) | Audit & resolve scientific correctness defects (classical optimum leakage, approx-ratio calculation, missing bitstring reversal, discontinuous QAOA objective) and expose Asymmetric 4-qubit QUBO baseline. | Required for scientific correctness & Gate D reproduction. | **Ganesh** | **Dependency-blocked** | QAL repo access + commit/PR fixing defects + pytest log reproducing C4 QAOA (`555/1024`, cut `3.037109`, ratio `0.759277`) and TFIM VQE. |
| **DEP-03** | **GAP-007** | `bhiv-QCG-audit/vajra_client.py:244-263`; `bhiv-News-Ai/unified_tools_backend/DEP/blockers.md` #4; `Insight-Constitutional-Runtime` (not local) | Provision `VAJRA_TANTRA_SECRET`, confirm VAJRA/ICR contract endpoints & auth, and decide whether Samachar should emit provenance directly or transitively via QCG. | Currently `vajra_client.py` returns `REQUIRES_EXTERNAL_ACCESS` without secret; Samachar has zero VAJRA/ICR connectors. | **Pritesh / Ganesh** | **Dependency-blocked** | Authenticated VAJRA health & provenance write receipt linked to a QCG `trace_id`. |
| **DEP-04** | **GAP-008** + **NEW-05** | `bhiv-QCG-audit/ibmq_hardware_adapter.py:164`, `web_server.py:1160,1206`, `quantum_provider_registry.py:198` | Resolve env-var naming mismatch (**QCG reads `QISKIT_IBM_TOKEN`**, assignment references **`IBM_QUANTUM_TOKEN`**) and provision authorized IBM Quantum Runtime credentials on QCG/MQR. | Without credentials, QCG silently falls back to `AerSimulator` (`is_live_hardware=False`). Live QPU remains `BLOCKED_EXTERNAL_DEPENDENCY`. | **Dhiraj / Ops** | **Dependency-blocked** | `GET /quantum/backends` showing `live_qpu_available: true` + real IBM QPU `job_id` (non-`aer-sim-*` / non-`ibmsim-*`) with `is_live_hardware=True`. |

---

## 2. New Cross-Owner Technical Findings Identified in Gate A

| ID | Severity | Repo / File & Lines | Required Action | Responsible Owner(s) | Status |
| :--- | :---: | :--- | :--- | :--- | :---: |
| **DEP-05** | **P1 (Crypto)** | `bhiv-QCG-audit/web_server.py:349-358` (**NEW-06a**) | Sign `GET /evidence/certificate/{execution_id}` with the **persistent gateway signer** (`_get_gateway_signer()`) exposed by `/capabilities`, instead of generating a fresh ephemeral ECDSA P-256 keypair on every call. | **Ganesh / Kanishk** | Open — external |
| **DEP-06** | **P1 (Mock)** | `bhiv-QCG-audit/web_server.py:402-418` (**NEW-06b**) | Replace hardcoded mock Merkle proof (`["hash_1", "hash_2"]`, `"global_canonical_root"`) on `GET /evidence/{hashed_trace}` with real `EvidenceLedger` lookup or return `501`/`404`. | **Ganesh / Kanishk** | Open — external |
| **DEP-07** | **P2 (Repro)** | `bhiv-QCG-audit/hybrid_runtime_orchestrator.py:463-476` (**NEW-07a**) | Accept and pass `seed` (`seed_simulator`) to `AerSimulator` for deterministic replay across restarts. | **Ganesh / Dhiraj** | Open — external |
| **DEP-08** | **P2 (Concurrency)** | `bhiv-QCG-audit/web_server.py:984-987` (**NEW-07b**) | Make `invocation_map.json` writes atomic + lock-protected (temp file + `os.replace`) to prevent corruption under concurrent `/hybrid/submit` calls. | **Ganesh / Dhiraj** | Open — external |
| **DEP-09** | **P2 (Mock)** | `bhiv-QCG-audit/web_server.py:1209-1215` (**NEW-07c**) | Remove or clearly label hardcoded mock `{"00": 512, "11": 512}` returned by `GET /quantum/jobs/{job_id}` for `aer-`/`ibmjob-` prefixes when `QISKIT_IBM_TOKEN` is unset. | **Dhiraj / Ganesh** | Open — external |
| **DEP-10** | **P1 (Bucket)** | `bhiv-News-Ai/unified_tools_backend/analysis/bucket_client.py` (`DEP/blockers.md` #3) | Enable stale `parent_hash` retry and provide reachable `BUCKET_URL` for live persistence verification. | **Ganesh / Bucket Owner** | Open — external |
| **DEP-11** | **P0 (Security Review)** | `bhiv-News-Ai` Gate C Quantum Bridge & Guptachar guards | Review canonical bridge `NEW-01` fix, fail-closed classification, RBAC/JWT enforcement, and synthetic restricted-record test evidence. *(Acceptance scenario #27 remains `DEPENDENCY-BLOCKED` until signed off.)* | **Ishan** | Open — pending formal review |

---

## 3. Decisions Required from Build Lead (Ganesh) to Unlock Gate C / D

1. **Authoritative Branch & Worktree Strategy (`NEW-10`):**
   - Base: `origin/main` (`608b6fc`) vs `tanishka/intelligence-validation-dec2026` (`2625c29`).
   - Handling of nested worktree `audit/samachar-qcg-p0-fixes` (`df4c199`, 102 files diverging from `origin/main`).
   - Push/PR target branch authorization.
2. **Approved Pilot Use Case (WP-03):**
   - Option A *(recommended)*: Claim-conflict resolution (`ConflictDetector`)
   - Option B: Source-corroboration graph partitioning
   - Option C: QUBO-based intelligence selection
3. **Frontend Ownership (`blackhole-frontend/` — GAP-006):**
   - Confirm handoff-only vs authorized UI implementation by Tanishka.
4. **Scientific Environment & Authoritative Spec:**
   - Approve installing `qiskit`, `qiskit-aer`, and `scipy` in `.venv` (or provide quantum venv path) for Gate D C4 QAOA / TFIM VQE reproduction.
   - Provide the referenced 19-page assignment PDF if any constraints go beyond the prompt.
