# TANISHKA END-TO-END EXECUTION PROOF
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Branch:** `tanishka/quantum-integration-gate-c`  
**Execution Mode:** **`AerSimulator`-based simulated integration through a local `httpx.MockTransport` QCG envelope** (`qiskit 2.6.3`, `qiskit-aer 0.18.4`, `qiskit-qasm3-import 0.6.0`) executing Samachar's emitted `OPENQASM 3.0` circuit. **NOT a live QCG server execution and NOT an IBM hardware execution.**  
**Process Exit Code:** **`0`** *(clean exit — Windows SQLite `WinError 32` resolved via `contextlib.closing` in `runtime/replay_store.py`)*  
**Live QCG Server Called:** **`false`**  
**Live QPU Execution Claimed:** **`false`** (`BLOCKED_EXTERNAL_DEPENDENCY` — `GAP-008`)  
**Date:** 2026-12-24  

---

## 1. Execution Command

```powershell
.\.venv\Scripts\python.exe "C:\Users\Tanishka\.gemini\antigravity\brain\ccc667f0-9a71-40fc-a07a-cd631cd63a66\scratch\run_e2e_pilot_proof.py"
```

## 2. Verbatim Captured Output

```json
{
  "execution_mode": "REAL_QISKIT_AER_SIMULATOR_VIA_MOCKED_QCG_ENVELOPE",
  "live_qpu_claimed": false,
  "guptachar_blocked_403": true,
  "guptachar_qcg_calls": 0,
  "source_trace_id": "SAM-PILOT-REAL-001",
  "source_sha256_before": "sha256:1c2e9de0d6ced4bf17ca3156c097950c096a20c59800a50135cceba3ea4351f1",
  "source_sha256_after": "sha256:1c2e9de0d6ced4bf17ca3156c097950c096a20c59800a50135cceba3ea4351f1",
  "source_record_immutable": true,
  "quantum_trace_id": "SAM-QBG-11b94089358c",
  "parent_trace_id": "SAM-QBG-11b94089358c",
  "qcg_trace_id": "qcg-pilot-sim-001",
  "trace_correlation_verified": true,
  "execution_state": "COMPLETED_SIMULATED",
  "lifecycle_state": "COMPLETED",
  "lifecycle_history": [
    "SUBMITTED",
    "ACCEPTED",
    "RUNNING",
    "COMPLETED"
  ],
  "is_simulator": true,
  "is_live_hardware": false,
  "conflict_edges": [
    { "u": 0, "v": 1, "weight": 3.8 },
    { "u": 0, "v": 3, "weight": 3.8 },
    { "u": 1, "v": 2, "weight": 3.8 },
    { "u": 2, "v": 3, "weight": 3.8 }
  ],
  "classical_baseline": {
    "algorithm": "exact_brute_force_maxcut",
    "bit_order": "domain_order_x0_to_xn_minus_1",
    "optimal_objective": 15.2,
    "optimal_bitstrings": ["0101", "1010"],
    "best_bitstring": "0101",
    "cut_value": 15.2,
    "feasible_count": 14,
    "total_states": 16
  },
  "raw_counts": {
    "1011": 56, "0100": 57, "1101": 70, "0011": 52,
    "0000": 96, "1001": 71, "0111": 78, "1111": 97,
    "1100": 58, "1000": 62, "0110": 71, "0001": 69,
    "0010": 69, "0101": 34, "1110": 46, "1010": 38
  },
  "decoded_summary": {
    "bit_order_correction": "reversed_qiskit_little_endian",
    "exact_classical_optimum": 15.2,
    "best_sampled_feasible_solution": {
      "raw_bitstring": "1010",
      "domain_bitstring": "0101",
      "count": 38,
      "objective_value": 15.2,
      "is_feasible": true
    },
    "modal_bitstring": {
      "raw_bitstring": "1111",
      "domain_bitstring": "1111",
      "count": 97,
      "objective_value": 0.0,
      "is_feasible": false
    },
    "expected_objective": 6.701953,
    "approximation_ratio": 0.440918,
    "feasible_solution_probability": 0.811523,
    "optimal_solution_probability": 0.070312,
    "infeasible_candidate_count": 2,
    "frequency_is_calibrated_confidence": false
  },
  "intelligence_summary": {
    "partition_a_claims": [
      { "claim_id": "CLM-A", "label": "Channel A clear", "index": 0 },
      { "claim_id": "CLM-C", "label": "Vessel transit normal", "index": 2 }
    ],
    "partition_b_claims": [
      { "claim_id": "CLM-B", "label": "Channel A blocked", "index": 1 },
      { "claim_id": "CLM-D", "label": "Vessel transit halted", "index": 3 }
    ],
    "summary": "Separated 2 claim(s) in Partition A vs 2 claim(s) in Partition B to maximize contradiction separation.",
    "best_sampled_objective": 15.2,
    "exact_classical_optimum": 15.2,
    "matches_classical_optimum": true
  },
  "output_manifest_sha256": "sha256:170174aed03485333a3daa53dd1cd412143343c7bf016f91aa1e81ac52a0531c",
  "replay_status_after_restart": "HIT",
  "replay_trace_id_matches": true,
  "persisted_decoded_matches": true
}
```

## 3. Honest Scientific & Operational Observations

1. **Modal ≠ Optimal Demonstrated Live:** Because edge weight `3.8` (`factual_contradiction` `2.0` + `opposing_claim` `1.8`) was unscaled when multiplying `gamma = -pi/8`, the modal bitstring was **`1111`** (`97/1024` shots, objective `0.0`, **INFEASIBLE**). A naive decoder picking the modal string would fail completely. `decode_quantum_counts()` **rejected `1111` & `0000`**, reversed little-endian `1010` → `0101`, recomputed exact cut `15.2`, and separated `{CLM-A, CLM-C}` vs `{CLM-B, CLM-D}`.
2. **No Quantum Advantage Claimed:** For this unscaled angle setting, `expected_objective = 6.701953`, `approximation_ratio = 0.440918`, and `optimal_solution_probability = 0.070312` — far below the exact brute-force baseline (instant at `N = 4`).
3. **Teardown Fix Verified:** Windows SQLite `PermissionError: [WinError 32]` was traced to `ReplayStore._connect()` using `with sqlite3.connect(...)` without closing the OS handle on exit. Fixed with `contextlib.closing(cls._connect())` in `unified_tools_backend/runtime/replay_store.py`; re-run exited cleanly with code **`0`**.
4. **Simulation Scope Disclosure:** This proof is strictly **`AerSimulator`-based simulated integration through a local `httpx.MockTransport` QCG envelope**. It is **not** a live QCG server execution and **not** an IBM QPU execution.
