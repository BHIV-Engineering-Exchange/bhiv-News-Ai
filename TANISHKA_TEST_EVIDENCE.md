# TANISHKA TEST EVIDENCE
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Branch:** `tanishka/quantum-integration-gate-c`  
**Date:** 2026-12-24  

---

## 1. Test Suite Execution Logs

### 1.1 Quantum Bridge, Contract, Decoder & Pilot Suite (`.venv` — Python `3.12.10`)
- **Command:** `Push-Location unified_tools_backend; ..\.venv\Scripts\python.exe -m pytest tests/test_quantum_bridge.py tests/test_quantum_bridge_qcg.py tests/test_quantum_bridge_contract_and_pilot.py -v --tb=short; Pop-Location`
- **Result:** **`60 passed, 4 warnings in 21.86s`** (`0 failed`)
  - `test_quantum_bridge.py`: **30 passed**
  - `test_quantum_bridge_qcg.py`: **11 passed**
  - `test_quantum_bridge_contract_and_pilot.py`: **19 passed**

### 1.2 Auth, Database, Governance, Guptachar, OutputStore, ReplayStore & Durability Regressions
- **Initial run:** `79 passed, 1 failed, 1 skipped, 22 warnings in 48.21s`
  - Single failure caught by regression testing: `test_cyber_kavach_and_durability.py::test_quantum_bridge_bucket_persistence_and_honest_failure` patched deprecated `runtime.quantum_bridge_client.requests.post`.
- **Fix applied:** Updated patch target to `quantum_bridge.qcg_client.QCGClient.submit_hybrid` and preserved optional `bucket_artifact_id`/`bucket_hash`/`bucket_error` projection in `runtime/quantum_bridge_client.py`.
- **Re-run:** `tests/test_cyber_kavach_and_durability.py` → **`3 passed, 1 skipped, 1 warning in 5.15s`** *(1 skipped requires live Cyber-Kavach URL).*
- **Combined post-fix re-run:** `Push-Location unified_tools_backend; ..\.venv\Scripts\python.exe -m pytest tests/test_quantum_bridge.py tests/test_quantum_bridge_qcg.py tests/test_quantum_bridge_contract_and_pilot.py tests/test_cyber_kavach_and_durability.py -q --tb=short; Pop-Location` → **`63 passed, 1 skipped, 4 warnings in 21.15s`**.
- **Final pre-push 11-file regression (after `ReplayStore` `contextlib.closing` fix):**
  - Command: `Push-Location unified_tools_backend; ..\.venv\Scripts\python.exe -m pytest tests/test_quantum_bridge.py tests/test_quantum_bridge_qcg.py tests/test_quantum_bridge_contract_and_pilot.py tests/test_bhiv_auth.py tests/test_database_health.py tests/test_governance_and_telemetry.py tests/test_intelligence_http_contract.py tests/test_guptachar_boundary.py tests/test_output_store.py tests/test_replay_store.py tests/test_cyber_kavach_and_durability.py -q --tb=short; Pop-Location`
  - Result: **`140 passed, 1 skipped, 24 warnings in 52.72s`** (`0 failed`; `1 skipped`: `test_cyber_kavach_and_durability.py::test_samachar_to_cyber_kavach_real_http_e2e` — requires live Cyber-Kavach URL; `24 warnings`: Starlette `python_multipart` & `BlockingPortal`, httpx per-request `cookies`, PyJWT 16-byte test key).

---

## 2. Gate D Scientific Validation Results (Separate Quantum Venv)

- **Venv Path:** `C:\Users\Tanishka\.gemini\antigravity\brain\ccc667f0-9a71-40fc-a07a-cd631cd63a66\scratch\venv-quantum` *(project `.venv` untouched)*
- **Installed Versions:** `qiskit 2.6.3`, `qiskit-aer 0.18.4`, `qiskit-qasm3-import 0.6.0`, `scipy 1.18.1`, `numpy 2.5.5`
- **Script:** `C:\Users\Tanishka\.gemini\antigravity\brain\ccc667f0-9a71-40fc-a07a-cd631cd63a66\scratch\run_gate_d_scientific_validation.py`

### 2.1 C4 QUBO-to-Ising (All 16 States)
- **States checked:** `16`
- **Observed max energy difference:** **`0.000e+00`** *(expected `0.000e+00` — **EXACT MATCH**)*
- **Optimal bitstrings:** `["0101", "1010"]`, optimal cut `4.0`

### 2.2 C4 MaxCut QAOA (`p=1`, `shots=1024`, `seed=42`)
- **Angle-convention discovery (honest reproduction):**
  - At `rz(2*gamma)` with `gamma = ±pi/4, beta = pi/8`: `opt = 246/1024`, `expected_cut = 2.033203`, `ratio = 0.508301` (suboptimal because factor of 2 in `rz(2*gamma)` doubled the ZZ rotation!).
  - Exact statevector optimization finds optimal `p=1` angles: **`gamma = -pi/8 (-0.392699), beta = +pi/8 (+0.392699)`** (equivalently `+pi/8, -pi/8`), giving exact theoretical `E[Cut] = 3.000000`, `approx_ratio = 0.750000`.
- **Actual AerSimulator output at `(gamma=-pi/8, beta=+pi/8, shots=1024, seed_simulator=42)`:**
  - `counts`: `{'0000': 7, '0001': 12, '0010': 12, '0011': 86, '0100': 16, '0101': 277, '0110': 96, '0111': 20, '1000': 11, '1001': 88, '1010': 275, '1011': 12, '1100': 75, '1101': 11, '1110': 12, '1111': 14}`
  - Exact classical optimum: `4.0` (`0101`, `1010`)
  - Best sampled quantum solution: `0101` (`277` shots, cut `4.0`) and `1010` (`275` shots, cut `4.0`)
  - Modal bitstring: `0101` (`277/1024`, cut `4.0`, feasible)
  - Combined optimal counts: **`552/1024`** *(spec reference: `555/1024` — delta of `-3` shots; **exact shot-level reproduction is NOT claimed**, attributed to Qiskit `2.6.3` / Aer `0.18.4` RNG vs reference version)*
  - Expected cut: **`3.037109`** *(spec reference: `3.037109` — matching)*
  - Approximation ratio: **`0.759277`** *(spec reference: `0.759277` — matching)*
  - Feasible solution probability (all 16 states valid unconstrained MaxCut): **`1.0`** (`0.539062` optimal)
  - *Raw sample frequency is empirical shot proportion, NOT calibrated confidence.*

### 2.3 2-Qubit TFIM VQE (`J=1.0`, `h=0.5`)
- **Exact diagonalization eigenvalues:** `[-1.4142135623730947, -1.0000000000000002, 0.9999999999999998, 1.4142135623730945]`
- **Exact ground-state energy:** **`-1.4142135623730947`** *(spec `-1.414213562373095` — machine precision match)*
- **Spec reference VQE energy `-1.3499755859375`:** variational gap = **`4.542%`** *(exact arithmetic match)*
- **Fresh COBYLA statevector VQE (`n_local` RY-CX-RY, `reps=1`):** **`-1.414213556026`** (gap `0.000000%` — confirms the 4.542% reference gap is variational/optimizer variance, not a Hamiltonian bug)
- **Fresh AerSimulator 1024-shot energy estimate (`seed=42`):** **`-1.425781`** — **finite-shot variance estimate (NOT an exact ground-state energy)**; sits `0.818%` below the exact eigenvalue `-1.4142135623730947` due to finite-shot sampling variance on `ZZ`/`XX` bases (`ZZ={'00': 436, '01': 90, '10': 75, '11': 423}`, `XX={'00': 895, '11': 129}`).

---

## 3. Full 27-Scenario Acceptance Matrix (Post-Gate C/D/E)

| # | Acceptance Scenario | Status | Evidence |
| :---: | :--- | :---: | :--- |
| 1 | Classical intelligence with QCG unavailable | **PASS** | `test_http_endpoints_enforce_bhiv_auth_and_keep_classical_samachar_working` (`POST /api/v1/intelligence/manual` → 200) |
| 2 | Legacy and canonical route consistency | **PASS** | `runtime/quantum_bridge_client.py` delegates to `QuantumBridgeService`; both `test_quantum_bridge.py` (30) & `test_quantum_bridge_qcg.py` (11) pass |
| 3 | Valid QCG response acceptance | **PASS** | `test_contract_01`–`04`, `test_end_to_end_qcg_execution_certificate_and_persistence` |
| 4 | Missing/mismatched trace rejection | **PASS** | `test_contract_05_missing_evidence`, `test_contract_06_mismatched_trace`, `test_qcg_invalid_invocation_evidence_is_rejected`, `test_qcg_mismatched_parent_trace_rejected` |
| 5 | Valid simulator-mode acceptance | **PASS** | `test_contract_02_simulator_execution`, `test_qcg_local_simulator_accepted_as_completed_simulated`, `run_e2e_pilot_proof.py` |
| 6 | Invalid execution-mode rejection | **PASS** | `test_contract_07_invalid_execution_mode` |
| 7 | Unsupported workload rejection | **PASS** | `test_quantum_bridge_unsupported_workload_remains_classical_only`, `test_eligibility_gate_classical_first_rules` |
| 8 | Approved intelligence-to-workload formulation | **PASS** | `formulate_claim_conflict_graph()` (`ConflictDetector`, 2–4 qubits), `test_pilot_claim_conflict_resolution_end_to_end_and_restart_replay` |
| 9 | Objective and constraint correctness | **PASS** | `test_pilot_claim_conflict_resolution_end_to_end_and_restart_replay`, `run_e2e_pilot_proof.py` (`15.2` exact cut, `0000`/`1111` rejected) |
| 10 | Reproducible classical baseline | **PASS** | `solve_maxcut_baseline()`, `solve_signal_ranking_exact()` (`test_new09_all_negative_signal_ranking_returns_empty_set`) |
| 11 | Quantum-result decoding | **PASS** | `decode_quantum_counts()` in `decoder.py`, `test_pilot_claim_conflict_resolution_end_to_end_and_restart_replay` |
| 12 | Correct bit ordering (`bitstring[::-1]`) | **PASS** | `test_decoder_asymmetric_bit_order_reversal` (`"1000"` → `"0001"`, `x=(0,0,0,1)`, obj `100.0`) |
| 13 | Independent objective recomputation | **PASS** | `decoder.py` recomputes `objective_fn(x)` directly; verified in `run_e2e_pilot_proof.py` |
| 14 | Infeasible-solution rejection | **PASS** | `test_decoder_rejects_infeasible_modal_bitstring` & `run_e2e_pilot_proof.py` (rejected modal `1111` & `0000`) |
| 15 | Raw measurement-count preservation | **PASS** | `raw_counts` preserved verbatim in `decoded_result.raw_counts` and `qcg.raw_counts_preserved` |
| 16 | Decoded-result persistence | **PASS** | `test_pilot_claim_conflict_resolution_end_to_end_and_restart_replay`, `run_e2e_pilot_proof.py` (`OutputStore` SHA-256 manifest) |
| 17 | Restart and replay durability | **PASS** | `test_contract_10_duplicate_submission_and_restart_sqlite_replay`, `test_replay_store_persists_across_subprocess_restart`, `run_e2e_pilot_proof.py` (`HIT`) |
| 18 | Duplicate submission handling | **PASS** | `test_contract_10_duplicate_submission_and_restart_sqlite_replay` (4 QCG calls total across 2 submissions) |
| 19 | QCG timeout handling | **PASS** | `test_contract_09_timeout_fallback_vs_blocked`, `test_timeout_triggers_honest_classical_fallback_and_never_fabricates_counts` |
| 20 | QAL unavailability handling | **DEPENDENCY-BLOCKED** | `GAP-004` / `GAP-005` — QCG bypasses QAL; QAL repo not checked out locally (**Ganesh / Dhiraj**) |
| 21 | MQR unavailability handling | **DEPENDENCY-BLOCKED** | `GAP-004` — QCG bypasses MQR; MQR repo not checked out locally (**Dhiraj / Ganesh**) |
| 22 | Honest physical-hardware BLOCKED reporting | **DEPENDENCY-BLOCKED** *(mock pass; live QPU blocked)* | Mock `NEW-02` & spoofed-live tests **PASS** (`503 BLOCKED`); live IBM QPU blocked by `GAP-008` / `QISKIT_IBM_TOKEN` (**Dhiraj / Ops**) |
| 23 | Guptachar restricted-data protection | **PASS** | `NEW-01` fixed: `test_new01_*`, `test_quantum_bridge_rejects_guptachar_restricted_export`, `test_guptachar_boundary.py`, `run_e2e_pilot_proof.py` (`guptachar_qcg_calls: 0`) |
| 24 | Unauthorized-access rejection | **PASS** | `test_quantum_bridge_requires_authentication`, `test_contract_11_qcg_auth_failure_fails_closed`, `test_bhiv_auth.py` |
| 25 | Evidence and provenance correlation | **DEPENDENCY-BLOCKED** *(local IDs pass; external crypto/VAJRA blocked)* | Samachar `invocation_id == evidence.trace_id` & `source_trace_id` **PASS**; external QCG ephemeral cert key (`NEW-06`) & VAJRA/ICR (`GAP-007`, **Pritesh / Ganesh**) remain blocked |
| 26 | Frontend contract accuracy | **PASS** *(handoff-only)* | `TANISHKA_FRONTEND_INTEGRATION_HANDOFF.md` + `GET /api/v1/quantum/bridge/{trace_id}/status` tested; UI edits out of scope (**GAP-006**) |
| 27 | Full governance and security regression | **DEPENDENCY-BLOCKED** | Automated auth/DB/governance/Guptachar/OutputStore/ReplayStore/Bucket/Quantum-Bridge regressions executed & passing, **but Ishan's formal external security review (`DEP-11`) remains pending** — not marked `PASS` until signed off |

**Updated Tally (27 Scenarios — Review-Corrected):**
- **`PASS`: 22** *(scenarios #1–#19, #23, #24, and #26 handoff contract only; UI implementation out of scope per `GAP-006`)*
- **`FAIL`: 0** *(all 7 Gate A/B Samachar defects resolved)*
- **`DEPENDENCY-BLOCKED`: 5** (#20 `GAP-004`/`005`, #21 `GAP-004`, #22 live IBM QPU `GAP-008`, #25 external VAJRA/QCG `GAP-007`/`NEW-06`, #27 pending Ishan formal security review `DEP-11`)
