# TANISHKA INDEPENDENT ARCHITECTURE RESEARCH
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Title:** Samachar–QCG Integration & Intelligence-to-Quantum-to-Intelligence Architecture Improvement  
**Assigned Engineer:** Tanishka  
**Accountable Build Lead:** Ganesh Vishwakarma  
**Phase / Gate:** Phase A — Gate A (**APPROVED** by Ganesh Vishwakarma on 2026-12-24; no external approval reference ID supplied)  
**Date:** 2026-12-24  
**Authoritative Spec Note:** The 19-page assignment PDF referenced in the prompt was not attached to this session and was not found in the workspace (depth ≤ 3) or `Downloads/`. Findings below are verified strictly against the live source code present on disk and the task prompt specification.

> **Gate A Approval Record (2026-12-24):** Approved by **Ganesh Vishwakarma** (Accountable Build Lead) via user continuation instruction on 2026-12-24. No formal ticket/PR approval reference ID was supplied (none invented). **Still unresolved before Gate C code edits:** (1) authoritative Git base/branch strategy (`origin/main` `608b6fc` vs `tanishka/intelligence-validation-dec2026` `2625c29` vs reconciling `audit/samachar-qcg-p0-fixes` `df4c199`), (2) approved pilot use case for WP-03, (3) `blackhole-frontend/` ownership confirmation.

---

## 1. Status Taxonomy Used Throughout This Report

Every finding is labeled strictly using the assignment taxonomy:
- **Verified** — directly confirmed against source code or runtime command output.
- **Implemented** — code exists in the inspected repo (not necessarily verified end-to-end).
- **Tested** — automated test executed in this session with recorded output.
- **Dependency-blocked** — cannot be verified/executed due to missing external repo, service, credentials, or package.
- **Awaiting approval** — requires Ganesh / stakeholder sign-off before execution.
- **Not implemented** — absent from inspected source code.

---

## 2. Repository & Environment Baseline

### 2.1 Primary Repository (`bhiv-News-Ai`)

| Attribute | Verified Value |
| :--- | :--- |
| **Workspace Path** | `C:\Users\Tanishka\Desktop\bhiv-News-Ai` |
| **Remote (`origin`)** | `https://github.com/BHIV-Engineering-Exchange/bhiv-News-Ai.git` |
| **Current Branch** | `tanishka/intelligence-validation-dec2026` |
| **HEAD Commit** | `2625c29` — `merge(aiml-03): reconcile origin/main (608b6fc) preserving vetting reasoning, trafilatura, and AIML-03 fixes` |
| **Remote Tracking** | `origin/tanishka/intelligence-validation-dec2026` (in sync — 0 ahead, 0 behind) |
| **Other Local Branches** | `main` (`b0933a1`, behind `origin/main` by 51), `tanishka/samachar-validation` (`435af73`), `audit/samachar-qcg-p0-fixes` (`df4c199`) |
| **Staged / Modified Tracked Files** | None (`git diff --stat` and `git diff --cached --stat` both empty) |
| **Untracked Root Entries (Preserved Untouched)** | `bhiv-News-Ai-quantum-audit/` (git worktree), `quantum_bridge_callers.txt`, `sprint2_tests_after_async.txt`, `sprint2_tests_after_jwt.txt`, `sprint2_tests_after_multipart.txt`, `sprint2_tests_after_pymongo.txt`, `sprint2_tests_after_setup.txt` |

> **Working Branch Note:** No branch switch was performed. All code remains unmodified. Before Gate C implementation begins, confirm with Ganesh whether WP-01–WP-08 should proceed on a new branch off `origin/main` (`608b6fc`), a new branch off `tanishka/intelligence-validation-dec2026` (`2625c29`), or after reconciling `audit/samachar-qcg-p0-fixes` (`df4c199`).

### 2.2 Git Worktrees

| Worktree Path | Branch / Ref | Commit | Status |
| :--- | :--- | :--- | :--- |
| `C:/Users/Tanishka/Desktop/bhiv-News-Ai` | `tanishka/intelligence-validation-dec2026` | `2625c29` | Active, clean tracked files |
| `C:/Users/Tanishka/Desktop/bhiv-News-Ai/bhiv-News-Ai-quantum-audit` | `audit/samachar-qcg-p0-fixes` | `df4c199` | Nested inside workspace; 102 files differ from `origin/main` (2,853 insertions, 9,444 deletions — branch predates AIML-02/03 & feed work) |
| `C:/Users/Tanishka/Desktop/bhiv-News-Ai-main-audit` | detached HEAD | `19ff0a3` | Marked `prunable` by `git worktree list` |

### 2.3 Cross-Repository Inspection Availability

| Repository / Component | Local Availability | Access Mode | Verification Basis |
| :--- | :--- | :--- | :--- |
| `bhiv-News-Ai` (`unified_tools_backend/`) | Present (`C:\Users\Tanishka\Desktop\bhiv-News-Ai`) | Read-only (Gate A) | Full code audit + pytest |
| `blackhole-frontend/` | Present (inside `bhiv-News-Ai`) | Read-only | Full text scan + `docs/integration_map.md` |
| `OutputStore` & `ReplayStore` | Present (`unified_tools_backend/runtime/`) | Read-only | Full source read |
| Bucket persistence client | Present (`analysis/bucket_client.py` referenced by `runtime/quantum_bridge_client.py:549`) | Read-only | Referenced + `DEP/blockers.md` #3 (no local `BUCKET_URL`) |
| `bhiv-QCG` (`bhiv-QCG-audit`) | Present (`C:\Users\Tanishka\Desktop\bhiv-QCG-audit`) | Read-only via file reads (`.git` unreadable in sandbox) | Direct source inspection of `web_server.py`, `hybrid_runtime_orchestrator.py`, `ibmq_hardware_adapter.py`, `quantum_provider_registry.py`, `workload_router.py`, `execution_classification.py`, `evidence_ledger.py`, `replay_registry.py`, `vajra_client.py`, `config.py`, `hybrid_gateway.py` |
| `BHIV_Quantum_Application_Layer` (QAL) | **Not checked out locally** | N/A | Only historical report `bhiv-QCG-audit/BHIV_QAL_FINAL_FORENSIC_AUDIT_REPORT.md` (dated Oct 19, 2026) and `QUANTUM_INTEGRATION_AUDIT_REPORT.md` exist |
| `Marine_Quantum_runtime-final` (MQR) | **Not checked out locally** | N/A | Referenced in historical reports only |
| `Insight-Constitutional-Runtime` (ICR) | **Not checked out locally** | N/A | Referenced in `bhiv-QCG-audit/config.py:143-147` & `web_server.py:1245-1517` |
| `bhiv-VAJRA_Blockchain` | **Not checked out locally** | N/A | Client inspected in `bhiv-QCG-audit/vajra_client.py` |
| `bhiv-cybersecurity` | **Not checked out locally** | N/A | Referenced via `cyber_kavach_client.py` in `runtime/quantum_bridge_client.py:568` |
| `BHIV-BIQOS` | **Not checked out locally** | N/A | Referenced in `bhiv-QCG-audit/web_server.py:201,220` |

### 2.4 Local Python Environment (`.venv`)

- Python `3.12.10` (`C:\Users\Tanishka\Desktop\bhiv-News-Ai\.venv\Scripts\python.exe`)
- Installed relevant packages: `fastapi 0.115.0`, `httpx 0.27.2`, `numpy 1.26.4`, `pydantic 2.14.4`, `pytest 9.2.0`, `pytest-asyncio 1.5.0`, `requests 2.32.3`, `spacy 3.8.11`
- **Not installed in `.venv`:** `qiskit`, `qiskit-aer`, `scipy` (prevents live local QAOA/VQE Aer shot reproduction inside this venv without adding packages or switching to a quantum venv).

---

## 3. Existing Quantum Bridge Inventory (GAP-001)

Two separate, incompatible Quantum Bridge implementations are mounted simultaneously in `unified_tools_backend/main.py`:

| Dimension | Implementation A: `unified_tools_backend/quantum_bridge/` | Implementation B: `unified_tools_backend/runtime/quantum_bridge_client.py` |
| :--- | :--- | :--- |
| **Files** | `__init__.py`, `models.py`, `eligibility.py`, `translator.py`, `qcg_client.py`, `service.py`, `fallback.py` | Single 598-line module `runtime/quantum_bridge_client.py` |
| **Mounted Routes (`main.py`)** | `GET /api/v1/quantum/backends` (`L7519`, `require_read_access`)<br>`POST /api/v1/quantum/bridge` (`L7554`, `require_real_user`)<br>`GET /api/v1/quantum/bridge/{trace_id}` (`L7633`, `require_read_access`) | `POST /api/v1/intelligence/quantum-bridge` (`L8061`, `require_real_user`) |
| **HTTP Client Library** | `httpx` (`qcg_client.py:3`) | `requests` (`quantum_bridge_client.py:23`) |
| **QCG Default Base URL** | `https://qsutra.blackholeinfiverse.com` (`QCG_BASE_URL`/`QCG_URL`) | `https://qsutra.blackholeinfiverse.com` (`QCG_BASE_URL`/`QCG_URL`) |
| **QCG Endpoints Called** | 4 calls: `GET /quantum/backends`, `POST /quantum/validate`, `POST /hybrid/submit`, `GET /evidence/certificate/{trace_id}` | 1 call: `POST /hybrid/submit` |
| **Input Model / Workload Type** | `SAMACHAR_SIGNAL_RANKING` (`signals`, `correlations`) or `EXPLICIT_OPENQASM` (`qasm_payload`) | `signal_correlation_maxcut` (`num_nodes`, `edges`, `gamma`, `beta`) |
| **Qubit & Shot Bounds** | `2–4` qubits; shots `1–8192` (default `1024`) | `2–6` qubits; shots `1–4096` (default `128`) |
| **OpenQASM Dialect** | **OpenQASM 3.0** (`qubit[n] q;`, `c = measure q;`, `signal_ranking_qubo_ansatz_v1`) | **OpenQASM 2.0** (`qreg q[n];`, `measure q -> c;`, 1-layer QAOA MaxCut) |
| **Guptachar / Classification Gate** | **WEAK / PARTIAL:** Only runs if `source_trace_id` is non-empty; skips `is_public_retrieval_blocked` if stored record lacks `"classification"` key (`service.py:103-123`) | **STRICT:** Blocks `GUP-`, requires explicit `classification={route:"samachar", sensitivity_level:"public", is_sensitive:False, truth_level>=2}` AND stored public record in `OutputStore` (`quantum_bridge_client.py:134-202`) |
| **Trace Correlation Sent** | Does **not** send `parent_trace_id` or `workload.trace_id` (`qcg_client.py:285-299`) | Sends `parent_trace_id` and `workload.trace_id` (`quantum_bridge_client.py:227-232`) |
| **Trace Validation on Response** | Does **not** validate `invocation_id == evidence.trace_id` | Strictly requires `invocation_id == evidence.trace_id` AND mandatory `evidence.parent_trace_id == trace_id` (`L326-343`) |
| **Accepted Quantum Classifications** | Accepts `QUANTUM_LOCAL`, `QUANTUM_SIMULATED`, `QUANTUM_LIVE` — **conflates all under `bridge_status="QUANTUM_EXECUTED"`** (`models.py:161`) | Accepts **only** `QUANTUM_LIVE` + `LIVE` with provenance checks; **rejects `QUANTUM_LOCAL` & `QUANTUM_SIMULATED`** (`L406-433`) |
| **Live Hardware Verification** | Weak: checks `classification == "QUANTUM_LIVE"` only (`models.py:148`) | Strong: checks `is_live_hardware=True`, non-empty non-sim `job_id`, non-mock identity, valid counts, non-empty `result_hash` (`L446-527`) |
| **Blocked / Error Semantics** | HTTP 503 with `BLOCKED` JSON → `QCGHardwareBlockedError` → HTTP 503 `BLOCKED` | HTTP 503 `BLOCKED` → HTTP 503 `BLOCKED`; **BUT** HTTP 200 with `execution_path="BLOCKED"` silently degrades to HTTP 200 `CLASSICAL_FALLBACK` when `allow_classical_fallback=True` (`L371-379`) |
| **Classical Fallback Solver** | Exact subset scoring over `range(1, 1 << n)` (omits empty set `0`) (`fallback.py:38`) | Exact MaxCut enumeration over `range(1 << n)` (`quantum_bridge_client.py:91`) |
| **Persistence** | `OutputStore` (new `SAM-QBG-*` trace ID) + `ReplayStore` (scoped `("quantum_bridge", "1.0.0")`) | `OutputStore` (**same `req.trace_id` — overwrites original Samachar record!**) + optional `BucketClient` + optional `CyberKavachClient`; **no `ReplayStore`** |
| **Consumers Found** | `main.py` (`L67-75`, `L7519-7697`, `L7803-7805`), `tests/test_quantum_bridge_qcg.py` | `main.py` (`L8058-8061`), `tests/test_quantum_bridge.py` |

> **Frontend Consumers:** None. A repo-wide scan of `blackhole-frontend/` found zero references to `/api/v1/quantum/*`, `/api/v1/intelligence/quantum-bridge`, `qcg`, `qal`, `mqr`, or `qubo`. The sole match for `quantum` is a category keyword regex in `blackhole-frontend/lib/newsStorage.ts:166`.

---

## 4. Actual Execution Path in QCG (`bhiv-QCG-audit`, Read-Only)

Verified directly in `C:\Users\Tanishka\Desktop\bhiv-QCG-audit`:

1. **Ingress (`web_server.py:934-1002`):** `POST /hybrid/submit` accepts `HybridSubmitRequest`.
   - Copies `payload.parent_trace_id` into `workload["trace_id"]` only when `"trace_id" not in workload` (`L949-950`).
   - Infers `workload_type="QUANTUM"` when `"qasm_payload"` or `target_backend` is present and `workload_type == "GENERAL"`.
   - Calls `orchestrator.submit_workload(workload, metadata)`.
   - Persists `parent_trace_id -> result.trace_id` mapping via `load_invocation_map()` / `save_invocation_map()` (`invocation_map.json`).
   - Calls `_to_invocation_result(result, start_time=start)` **without passing `invocation_id`**, so `invocation_id` defaults to `result.trace_id` (`L834`), matching `evidence.trace_id` (`L844`).
   - Returns HTTP 422 if `target_backend` appears in `blocked_reason` or OpenQASM compile error appears in `fallback_reason`; otherwise returns HTTP 503 when `status != "SUCCESS"`.
2. **Orchestration (`hybrid_runtime_orchestrator.py:173-276`):**
   - Generates new `trace_id = str(uuid.uuid4())`.
   - Reads `parent_trace_id = workload.get("trace_id")`.
   - Calls `WorkloadRouter.route(metadata)`.
   - **Executes directly via `AerSimulator()` (`L464`) or `QiskitRuntimeHardwareAdapter` (`L480`)** — zero calls to QAL or MQR.
   - Applies `CanonicalReplayAuthority` (`replay_registry.json`), appends `ExecutionRecord` to `EvidenceLedger` (`evidence_ledger.json`), and records observability span in `TraceStore`.
3. **Hardware Adapter (`ibmq_hardware_adapter.py:155-293`):**
   - Checks `os.getenv("QISKIT_IBM_TOKEN")` (**not** `IBM_QUANTUM_TOKEN`).
   - When missing or failing, silently sets `_is_live = False` and executes locally on `AerSimulator()` returning `job_id = "aer-sim-..."`, `is_live_hardware = False`.
4. **Evidence Certificate (`web_server.py:308-368`):**
   - Searches `harness.ledger` and `_orchestrator.get_evidence_ledger()` by `execution_id` or `trace_id`.
   - **Defect observed:** On every call (`L349-351`), instantiates `ClassicalTrustProvider()` and calls `generate_key_pair()` — signing with a fresh ephemeral ECDSA P-256 key rather than the persistent gateway signer returned by `/capabilities`.
5. **VAJRA Client (`vajra_client.py:137-304`):**
   - Exists inside QCG and targets `https://vajra.blackholeinfiverse.com`.
   - Fails closed cleanly with `status="REQUIRES_EXTERNAL_ACCESS"` when `VAJRA_TANTRA_SECRET` is unset (`L256-263`).
   - `bhiv-News-Ai` itself has **zero** VAJRA/TANTRA/ICR runtime connectors (`unified_tools_backend/DEP/blockers.md` #4).

---

## 5. Baseline Test Execution Record

Executed read-only in `.venv` (`Python 3.12.10`, `pytest 9.2.0`):

```text
.\.venv\Scripts\python.exe -m pytest unified_tools_backend/tests/test_quantum_bridge.py unified_tools_backend/tests/test_quantum_bridge_qcg.py -v --tb=short
======================= 47 passed, 4 warnings in 22.83s =======================
```

- `test_quantum_bridge.py`: **36/36 passed** — **important caveat:** tests explicitly lock in GAP-002 bugs (`test_qcg_local_simulator_is_not_reported_as_verified_quantum`, `test_qcg_missing_or_mismatched_parent_trace_is_rejected`, `test_qcg_blocked_path_is_never_accepted_as_success[True-200]`).
- `test_quantum_bridge_qcg.py`: **11/11 passed** — **important caveat:** `test_end_to_end_qcg_execution_certificate_and_persistence` uses a mock where `invocation_id="qcg-inv-001"` != `evidence.trace_id="qcg-trace-001"`, which real QCG `/hybrid/submit` does not emit and strict validation must reject.

---

## 6. Classical Intelligence Components Available for Pilot (WP-03 Prep)

Inspected in `bhiv-News-Ai`:
- `unified_tools_backend/analysis/news_intelligence_service.py` & `entity_extractor.py` (spaCy-based extraction + classification).
- `truth_intelligence/conflict_detector.py` (`ConflictDetector` detecting 7 conflict types: `FACTUAL_CONTRADICTION`, `OPPOSING_CLAIM`, `NUMERIC_INCOMPATIBILITY`, `TIMELINE_INCONSISTENCY`, `LOCATION_INCONSISTENCY`, `POLICY_CONTRADICTION`, `SEMANTIC_CONTRADICTION` between events sharing `registry_reference_id`).
- `unified_tools_backend/governance/samachar_guptachar.py` & `runtime/guptachar_boundary.py` (public/restricted boundary + `is_public_retrieval_blocked` + append-only `guptachar_audit.jsonl`).
- These deterministic conflict/corroboration outputs provide an ideal bounded (`N = 2–4` or `6` nodes) candidate for **claim-conflict resolution** or **source-corroboration graph partitioning** once Ganesh approves the pilot use case at Gate B.

---

## 7. Implementation Plan Mapped to Gates A–F

| Gate | Phase / Work Packages | Scope & Key Deliverables | Entry / Exit Criteria |
| :--- | :--- | :--- | :--- |
| **Gate A** *(Current — STOP)* | Phase A | Read-only research, baseline, GAP-001–008 audit, new findings.<br>Deliverables: `TANISHKA_INDEPENDENT_ARCHITECTURE_RESEARCH.md`, `TANISHKA_ACTUAL_VS_IDEAL_ARCHITECTURE.md`, `TANISHKA_GAP_VALIDATION_AND_NEW_FINDINGS.md`. | **STOP for Ganesh architectural review & branch confirmation.** |
| **Gate B** | Phase B (`WP-01`), C design (`WP-02`), D design (`WP-03`) | Canonical bridge design, QCG `/hybrid/submit` contract spec, pilot use case proposal.<br>Deliverables: `TANISHKA_QUANTUM_BRIDGE_CONSOLIDATION_DESIGN.md`, `TANISHKA_SAMACHAR_QCG_CONTRACT_SPECIFICATION.md`, pilot proposal in `TANISHKA_WORKLOAD_FORMULATION_AND_RESULT_DECODING.md`. | Ganesh approves canonical bridge design, working branch, and pilot use case before code edits. |
| **Gate C** | Phase B (`WP-01`), C (`WP-02`), H (`WP-08`) | Implement single canonical Quantum Bridge + thin legacy route adapters, fix QCG contract + 11 contract tests, fix Guptachar gap (`NEW-01`), fix OutputStore overwrite (`NEW-10`), security & durability regressions. | All regression tests pass; no `require_real_user`, `is_public_retrieval_blocked`, `OutputStore`, `ReplayStore`, Bucket, or classical-path regressions; Ishan security review requested. |
| **Gate D** | Phase D (`WP-03`), E (`WP-04`), F (`WP-06`) | Implement approved bounded pilot formulation (`N ≤ 6`), exact classical baseline, `decode_quantum_counts` with `bitstring[::-1]`, canonical lifecycle states, persistence + restart replay; QAL scientific reproduction (when Qiskit/QAL available). | Asymmetric bit-order tests, infeasibility rejection, objective recomputation, restart durability verified; scientific verification logged honestly. |
| **Gate E** | Phase G (`WP-07`) + Cross-repo | Inspect/confirm `blackhole-frontend/` ownership; document submit/status/result/trace/error contracts; log GAP-004/005/007/008 owner dependencies.<br>Deliverables: `TANISHKA_FRONTEND_INTEGRATION_HANDOFF.md`, `TANISHKA_CROSS_OWNER_DEPENDENCIES.md`. | No unapproved frontend edits; all cross-owner blockers documented with reproduction evidence. |
| **Gate F** | Final QA & Proof | Execute full 27-scenario matrix, live/simulated E2E proof, final report set.<br>Deliverables: `TANISHKA_IMPLEMENTATION_REPORT.md`, `TANISHKA_TEST_EVIDENCE.md`, `TANISHKA_END_TO_END_EXECUTION_PROOF.md`, `TANISHKA_REMAINING_BLOCKERS_AND_LIMITATIONS.md`, `TANISHKA_FINAL_COMPLETION_REPORT.md`. | All 27 scenarios `PASS` or `DEPENDENCY-BLOCKED` with evidence; physical QPU honestly labeled `BLOCKED_EXTERNAL_DEPENDENCY`. |
