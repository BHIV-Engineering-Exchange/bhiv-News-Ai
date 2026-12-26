# TANISHKA GAP VALIDATION AND NEW FINDINGS
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Phase / Gate:** Phase A — Gate A  
**Date:** 2026-12-24  

---

## 1. Validation of Assigned Gaps (GAP-001 through GAP-008)

| Gap ID | Title | Status | Verified Root Cause & Exact Code Evidence | Owner |
| :--- | :--- | :--- | :--- | :--- |
| **GAP-001** | Two competing Quantum Bridge implementations | **Verified** | Both `unified_tools_backend/quantum_bridge/` (mounted at `/api/v1/quantum/*`, `main.py:7519-7697`) and `unified_tools_backend/runtime/quantum_bridge_client.py` (mounted at `/api/v1/intelligence/quantum-bridge`, `main.py:8061`) are live simultaneously with incompatible schemas, QASM dialects (3.0 vs 2.0), HTTP libraries (`httpx` vs `requests`), bounds (`2–4` vs `2–6`), auth/classification gates, and persistence. | Tanishka (`bhiv-News-Ai`) |
| **GAP-002** | Samachar–QCG request/response contract incompatibility | **Verified** | Verified against `bhiv-QCG-audit/web_server.py:816-850,934-1002` and `hybrid_runtime_orchestrator.py:195-209`:<br>• Real `/hybrid/submit` sets `invocation_id == result.trace_id == evidence.trace_id` and echoes `parent_trace_id` only when supplied in `payload.parent_trace_id` or `workload.trace_id`.<br>• **Impl B (`runtime/quantum_bridge_client.py:406-433`) rejects valid `QUANTUM_LOCAL` & `QUANTUM_SIMULATED` executions**, returning 503 BLOCKED or silently discarding simulator counts.<br>• **Impl B (`L333-343`) treats missing `parent_trace_id` as fatal**, while **Impl A (`qcg_client.py:285-299`) never sends `parent_trace_id` and never validates `invocation_id == evidence.trace_id`**. | Tanishka (`bhiv-News-Ai`) |
| **GAP-003** | Missing intelligence-to-quantum formulation & result decoding | **Verified** | Neither bridge converts Samachar classical intelligence (`news_intelligence_service.py`, `ConflictDetector`, `truth_signals`) into QUBO/graph workloads; both accept raw synthetic JSON. Neither bridge implements `decode_quantum_counts`, Qiskit little-endian reversal (`bitstring[::-1]`), constraint checking, independent objective recomputation, or quantum-vs-classical baseline comparison. | Tanishka (`bhiv-News-Ai`) |
| **GAP-004** | Live QCG bypasses QAL and MQR | **Verified** | In `bhiv-QCG-audit/hybrid_runtime_orchestrator.py:429-568`, `_invoke_quantum_provider()` directly invokes local `qiskit_aer.AerSimulator()` (`L464`) or `QiskitRuntimeHardwareAdapter` (`L480`). Zero calls are made to QAL or MQR during `/hybrid/submit` execution. | Ganesh / Dhiraj (`bhiv-QCG`, QAL, MQR) |
| **GAP-005** | Scientific correctness defects in QAL | **Dependency-blocked** | `BHIV_Quantum_Application_Layer` repo is **not checked out locally**, and `qiskit`/`qiskit-aer`/`scipy` are not installed in `bhiv-News-Ai/.venv`. Only historical report `bhiv-QCG-audit/BHIV_QAL_FINAL_FORENSIC_AUDIT_REPORT.md` (Oct 19, 2026) is present. Exact analytical baselines verified with `numpy 1.26.4` (Section 3 below); QAOA/VQE code audit and shot reproduction require QAL repo access and Qiskit environment. | Ganesh (QAL) |
| **GAP-006** | No frontend Quantum Bridge integration | **Verified** | Full scan of `blackhole-frontend/` returned zero references to `/api/v1/quantum/*`, `/api/v1/intelligence/quantum-bridge`, `qcg`, `qal`, `mqr`, or `qubo`. Only match for `quantum` is category regex in `blackhole-frontend/lib/newsStorage.ts:166`. Frontend ownership is not yet confirmed in `docs/integration_map.md` (lists Sankalp/Noopur/Seeya only). | Pending owner confirmation (Tanishka handoff doc) |
| **GAP-007** | VAJRA provenance & trust synchronization dependency | **Dependency-blocked** | `bhiv-QCG-audit/vajra_client.py:244-263` exists and fails closed with `REQUIRES_EXTERNAL_ACCESS` when `VAJRA_TANTRA_SECRET` is unset. `bhiv-News-Ai/unified_tools_backend/DEP/blockers.md` #4 confirms zero VAJRA/TANTRA/ICR runtime connectors exist in Samachar. Neither `bhiv-VAJRA_Blockchain` nor `Insight-Constitutional-Runtime` is checked out locally. | Pritesh / Ganesh (VAJRA, ICR) |
| **GAP-008** | Missing `IBM_QUANTUM_TOKEN` & physical QPU dependency | **Verified** | `bhiv-QCG-audit/ibmq_hardware_adapter.py:164` and `web_server.py:1160,1206` check env var **`QISKIT_IBM_TOKEN`** (not `IBM_QUANTUM_TOKEN` — see `NEW-05`), silently falling back to local `AerSimulator()` with `is_live_hardware=False` and `job_id="aer-sim-..."`. Per `DEP/blockers.md` #1, QCG reports `live_qpu_available: false`. | Dhiraj / Ops |

---

## 2. New Findings Discovered During Independent Code Audit

| ID | Severity | Repo / File & Lines | Finding | Impact & Recommended Remediation |
| :--- | :---: | :--- | :--- | :--- |
| **NEW-01** | **P0 (Security)** | `bhiv-News-Ai`<br>`unified_tools_backend/quantum_bridge/service.py:103-123` | Impl A skips all Guptachar & `OutputStore` public-record verification when `request.source_trace_id` is `None`/omitted. Even when supplied, line 117 only calls `is_public_retrieval_blocked` if `"classification" in stored_source` — a malformed or legacy record without that key passes through! | Enforce strict fail-closed classification check & verified public `OutputStore` lookup in the canonical bridge (WP-01 / WP-08). |
| **NEW-02** | **P0 (Contract)** | `bhiv-News-Ai`<br>`unified_tools_backend/runtime/quantum_bridge_client.py:371-379` | When QCG returns HTTP **200** carrying `execution_path="BLOCKED"` and `allow_classical_fallback=True`, Impl B silently executes classical fallback and returns HTTP **200** `CLASSICAL_FALLBACK` instead of preserving `BLOCKED` semantics (unlike HTTP 503 `BLOCKED`). | Preserve `BLOCKED` semantics regardless of HTTP status code when QCG explicitly reports `execution_path="BLOCKED"` or `classification="BLOCKED"` (WP-02). |
| **NEW-03** | **P0 (Truthfulness)** | `bhiv-News-Ai`<br>`unified_tools_backend/quantum_bridge/models.py:148-161` | Impl A sets `bridge_status="QUANTUM_EXECUTED"` for any `classification.startswith("QUANTUM")` (conflating simulator with live QPU) and sets `physical_qpu_execution_verified = (classification == "QUANTUM_LIVE")` without checking `is_live_hardware`, non-sim `job_id`, backend identity, counts, or `result_hash`. | Adopt canonical state mapping (`COMPLETED_SIMULATED`, `COMPLETED_HARDWARE` only with full live provenance, `BLOCKED`, `CLASSICAL_FALLBACK`) and reuse Impl B's `_validate_live_hardware_response()` logic (WP-01 / WP-02). |
| **NEW-04** | **P1 (Data Integrity)** | `bhiv-News-Ai`<br>`unified_tools_backend/runtime/quantum_bridge_client.py:193,532-542` | Impl B uses `req.trace_id` both to **read** the verified public Samachar record from `OutputStore` AND as the `trace_id` to **write** the Quantum Bridge output — **overwriting the original classical Samachar `result.json` and `manifest.json`!** | Always generate a distinct Quantum Bridge execution `trace_id` (e.g. `SAM-QBG-*`) and link the input via `source_trace_id` / `parent_trace_id` so original classical records remain immutable (WP-01). |
| **NEW-05** | **P1 (Config)** | `bhiv-QCG-audit`<br>`ibmq_hardware_adapter.py:164`, `web_server.py:1160,1206`, `quantum_provider_registry.py:198` | QCG checks `QISKIT_IBM_TOKEN`, whereas programme specs/GAP-008 refer to `IBM_QUANTUM_TOKEN`. | Coordinate with Dhiraj/Ops so credential provisioning sets the actual env var QCG reads (and document the alias gap). |
| **NEW-06** | **P1 (Crypto/Provenance)** | `bhiv-QCG-audit`<br>`web_server.py:349-358, 402-418` | `GET /evidence/certificate/{execution_id}` generates a **fresh ephemeral ECDSA P-256 keypair on every call** (`provider.generate_key_pair()`) instead of signing with the persistent gateway key exposed by `/capabilities`. Also `GET /evidence/{hashed_trace}` returns a hardcoded mock Merkle proof (`["hash_1", "hash_2"]`). | Log as external QCG finding for Ganesh/Kanishk; do not rely on certificate signature matching `/capabilities` key until QCG fixes this. |
| **NEW-07** | **P2 (Reproducibility / Mock)** | `bhiv-QCG-audit`<br>`hybrid_runtime_orchestrator.py:463-476`, `web_server.py:984-987, 1209-1215` | (a) `AerSimulator().run(qc, shots=shots)` does not pass `seed_simulator`, preventing deterministic replay. (b) `invocation_map.json` is written non-atomically without locking. (c) `GET /quantum/jobs/{job_id}` returns hardcoded mock counts `{"00": 512, "11": 512}` for `aer-`/`ibmjob-` IDs when `QISKIT_IBM_TOKEN` is unset. | Log as external QCG finding; Samachar should pass/record `seed` metadata and never trust `/quantum/jobs/{id}` mock responses as live evidence. |
| **NEW-08** | **P1 (Tests)** | `unified_tools_backend/tests/test_quantum_bridge.py` & `test_quantum_bridge_qcg.py` | Existing passing tests (47/47) actively encode contradictory contracts: `test_quantum_bridge.py` asserts rejection of `QUANTUM_LOCAL` (`L427-446`), mandatory `parent_trace_id` (`L579-600`), and HTTP 200 fallback on `BLOCKED` (`L398-425`); `test_quantum_bridge_qcg.py` mocks mismatched `invocation_id="qcg-inv-001"` vs `evidence.trace_id="qcg-trace-001"` (`L164,182`). | Update both test suites atomically during Gate C alongside canonical bridge consolidation. |
| **NEW-09** | **P2 (Math / Edge Case)** | `unified_tools_backend/quantum_bridge/fallback.py:38` | `ClassicalFallbackRunner` iterates `range(1, 1 << n)`, excluding the empty set `0...0`. If all signal weights are negative, it fails to return the true optimum (`0...0`, score `0.0`). | Confirm whether non-empty constraint is intentional; otherwise include `0` or explicitly document cardinality constraint `∑x_i >= 1`. |
| **NEW-10** | **P2 (Git Hygiene)** | `bhiv-News-Ai` root | Worktree `bhiv-News-Ai-quantum-audit/` is nested inside the main repo root as an untracked directory (branch `audit/samachar-qcg-p0-fixes` @ `df4c199`, 102 files differing from `origin/main`), and `bhiv-News-Ai-main-audit` is a prunable detached worktree. | Do **not** delete or modify; confirm branch & worktree strategy with Ganesh before Gate C. |

---

## 3. Scientific Correctness Baselines (Phase F Preview / WP-06)

Because `BHIV_Quantum_Application_Layer` is not checked out locally and `qiskit`/`qiskit-aer`/`scipy` are not installed in `.venv`, below is the exact split between **independently reproduced now** and **dependency-blocked**:

| Benchmark | Metric | Spec Reference | Result in This Session | Status |
| :--- | :--- | :--- | :--- | :--- |
| **C4 QUBO-to-Ising** | Exhaustive check of all $2^4 = 16$ bitstrings ($E_{\text{QUBO}}(x)$ vs $\langle x\|H_C\|x\rangle$) | Max diff `0.000e+00` | `C4 states checked: 16`, `max_diff: 0.000e+00`, optimal cuts `0101` & `1010` (`cut = 4.0`) — verified via `.venv` Python | **Verified** |
| **2-qubit TFIM Exact** | $H = -J Z_0 Z_1 - h (X_0 + X_1)$, $J=1.0, h=0.5$ | Exact `-1.414213562373095` | Eigenvalues `[-1.41421356, -1.0, 1.0, 1.41421356]`, exact min `-1.4142135623730947` — verified via `numpy 1.26.4` | **Verified** |
| **2-qubit TFIM Variational Gap** | Reference VQE `-1.3499755859375` vs exact $-\sqrt{2}$ | Gap `4.542%` | Computed gap = `4.542%` (variational approximation gap, not automatically a code defect) | **Verified (arithmetic)** |
| **Asymmetric 4-qubit QUBO baseline** | QAL implementation check | Per QAL spec | Requires QAL repo checkout | **Dependency-blocked** |
| **C4 MaxCut QAOA (`p=1, shots=1024, seed=42`)** | Optimal counts `555/1024`, expected cut `3.037109`, approx ratio `0.759277` | Per assignment prompt | Requires `qiskit` + `qiskit-aer` + QAL source (not installed/present locally) | **Dependency-blocked** |
| **QAL Defect Checks** | Classical optimum leakage, approx-ratio formula, missing bitstring reversal, discontinuous QAOA objective | Per assignment prompt | Requires QAL source repo | **Dependency-blocked** |

---

## 4. Exact Reproduction Commands Executed (Gate A)

1. Git baseline & worktrees:
   ```powershell
   git status -sb; git branch -vv; git remote -v; git log -n 10 --oneline --decorate; git worktree list
   ```
2. Existing Quantum Bridge baseline tests (**47 passed, 4 warnings in 22.83s**):
   ```powershell
   .\.venv\Scripts\python.exe -m pytest unified_tools_backend/tests/test_quantum_bridge.py unified_tools_backend/tests/test_quantum_bridge_qcg.py -v --tb=short
   ```
3. C4 QUBO-to-Ising 16-state algebraic equivalence (**max_diff = `0.000e+00`**):
   ```powershell
   .\.venv\Scripts\python.exe -c "edges=[(0,1),(1,2),(2,3),(3,0)]; n=4; Q={(i,i):0.0 for i in range(n)}; [Q.__setitem__((u,u), Q[(u,u)]-1) or Q.__setitem__((v,v), Q[(v,v)]-1) or Q.__setitem__((u,v), Q.get((u,v),0)+2) for u,v in edges]; c_qubo=0.0; h={i:0.0 for i in range(n)}; J={}; c_ising=c_qubo; [([h.__setitem__(u, h[u]-val/2), c_ising:=c_ising+val/2] if u==v else [J.__setitem__((u,v), val/4), h.__setitem__(u, h[u]-val/4), h.__setitem__(v, h[v]-val/4), c_ising:=c_ising+val/4]) for (u,v),val in Q.items()]; diffs=[]; opt=[]; [((x:=[(m>>i)&1 for i in range(n)]), (z:=[1-2*xi for xi in x]), (eq:=c_qubo+sum(val*x[u]*x[v] for (u,v),val in Q.items())), (ei:=c_ising+sum(h[i]*z[i] for i in range(n))+sum(val*z[u]*z[v] for (u,v),val in J.items())), diffs.append(abs(eq-ei)), (opt.append((format(m,'04b'), -eq)) if eq==-4.0 else None)) for m in range(1<<n)]; print('C4 states checked:', len(diffs), 'max_diff:', f'{max(diffs):.3e}', 'optimal_cuts:', opt)"
   ```
4. 2-qubit TFIM exact eigenvalue & gap (**exact = `-1.4142135623730947`, gap = `4.542%`**):
   ```powershell
   .\.venv\Scripts\python.exe -c "import numpy as np; I=np.eye(2); X=np.array([[0,1],[1,0]]); Z=np.array([[1,0],[0,-1]]); J=1.0; h=0.5; H=-J*np.kron(Z,Z)-h*(np.kron(X,I)+np.kron(I,X)); vals=np.linalg.eigvalsh(H); print('eigvals:', vals); print('exact_min:', repr(float(vals[0]))); ref=-1.3499755859375; print('gap_%:', round(abs(ref-vals[0])/abs(vals[0])*100, 3))"
   ```
