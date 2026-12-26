# TANISHKA ACTUAL VS IDEAL ARCHITECTURE
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Phase / Gate:** Phase A — Gate A  
**Date:** 2026-12-24  

---

## 1. Actual Verified Architecture (Current Codebase State)

```mermaid
flowchart TD
    UI["blackhole-frontend (Next.js)\nNO Quantum Bridge Integration (GAP-006)"]
    UI -->|"Classical routes only"| MAIN["unified_tools_backend/main.py"]

    subgraph Samachar["bhiv-News-Ai (unified_tools_backend)"]
        MAIN --> CLASSICAL["Classical NLP / Vetting / Truth\n(news_intelligence_service, ConflictDetector)"]
        CLASSICAL -->|"NOT connected to Quantum Bridge (GAP-003)"| NONE["No QUBO Formulator / No Result Decoder"]

        MAIN -->|"Route Family A:\n/api/v1/quantum/backends\n/api/v1/quantum/bridge\n/api/v1/quantum/bridge/{trace_id}"| IMPLA["Impl A: quantum_bridge/\n(OpenQASM 3.0, httpx, 2-4 q,\nReplayStore + OutputStore,\noptional GUP check gap)"]
        MAIN -->|"Route Family B:\n/api/v1/intelligence/quantum-bridge"| IMPLB["Impl B: runtime/quantum_bridge_client.py\n(OpenQASM 2.0, requests, 2-6 q,\nstrict GUP + OutputStore overwrite,\nno ReplayStore, rejects simulators!)"]
    end

    subgraph QCG["bhiv-QCG-audit (Read-Only Inspected)"]
        HYB["POST /hybrid/submit\n(web_server.py)"]
        ORCH["HybridRuntimeOrchestrator\n(direct Aer / IBM adapter)"]
        CERT["GET /evidence/certificate/{id}\n(ephemeral keypair per call!)"]
        LEDGER["EvidenceLedger + ReplayRegistry\n(JSON persistence)"]
        VAJRA_C["vajra_client.py\n(REQUIRES_EXTERNAL_ACCESS\nif secret unset)"]
    end

    IMPLA -->|"4 calls: backends, validate,\nhybrid/submit (no parent_trace_id),\ncertificate"| HYB
    IMPLB -->|"1 call: hybrid/submit\n(mandatory parent_trace_id;\nrejects QUANTUM_LOCAL/SIMULATED)"| HYB
    HYB --> ORCH
    ORCH -->|"GAP-004: bypasses QAL & MQR"| AER["Local Qiskit AerSimulator\n(seed unset)"]
    ORCH -.->|"GAP-008: QISKIT_IBM_TOKEN unset\nsilent fallback to Aer"| IBM["IBM Quantum Runtime"]
    ORCH --> LEDGER
    HYB --> CERT

    subgraph External_Missing["External Repos (Not Checked Out / Unwired)"]
        QAL["QAL (BHIV_Quantum_Application_Layer)\nGAP-004 / GAP-005"]
        MQR["MQR (Marine_Quantum_runtime-final)\nGAP-004"]
        ICR["ICR (Insight-Constitutional-Runtime)\nGAP-007"]
        VAJRA["VAJRA Blockchain\nGAP-007"]
    end

    VAJRA_C -.->|"blocked w/o VAJRA_TANTRA_SECRET"| VAJRA
    ORCH -.->|"not called by /hybrid/submit"| QAL
    ORCH -.->|"not called by /hybrid/submit"| MQR
    IMPLA -.->|"read/write"| OS["OutputStore & ReplayStore"]
    IMPLB -.->|"overwrites input trace_id!"| OS
    IMPLB -.->|"if BUCKET_URL set"| BKT["Bucket"]
```

---

## 2. Ideal Target Architecture (14-Step Lifecycle)

```mermaid
flowchart TD
    S1["1. Public Samachar Intelligence\n(verified route=samachar, public, truth_level>=2)"]
    S2["2. Classical NLP / ML Extraction\n(Entities, Claims, ConflictDetector, TruthSignals)"]
    S3["3. Eligibility Gate & Fail-Closed Guard\n(require_real_user, is_public_retrieval_blocked,\nN <= 6, finite weights)"]
    S4["4. Bounded Intelligence-to-QUBO/Graph Formulation\n(Claim-conflict / corroboration graph; approved pilot)"]
    S5["5. Reproducible Classical Baseline\n(Exact brute-force / MaxCut for N <= 6)"]
    S6["6. Single Canonical Quantum Bridge\n(Legacy routes = thin adapters;\nvalidates invocation_id == evidence.trace_id;\noptional parent_trace_id)"]
    S7["7. QCG Governance & Routing\n(POST /hybrid/submit, honest status/mode mapping,\nHTTP 503 BLOCKED preserved)"]
    S8["8. QAL Mathematical Formulation & Algorithms\n(Owner: Ganesh — QUBO-to-Ising, QAOA/VQE)"]
    S9["9. MQR Simulator / Authorized QPU Execution\n(Owner: Dhiraj/Ops — Aer seeded or authorized IBM QPU)"]
    S10["10. Quantum Result Decoder\n(decode_quantum_counts: reverse Qiskit little-endian\nbitstring[::-1], map to domain variables)"]
    S11["11. Independent Feasibility & Objective Verification\n(Reject infeasible states; recompute objective;\nnever treat frequency as confidence)"]
    S12["12. Quantum vs Classical Baseline Comparison\n(Exact opt, best sampled, modal, expected cut,\napprox ratio, feasible prob)"]
    S13["13. Durable Persistence\n(Preserve original Samachar record + separate\nquantum result in OutputStore, ReplayStore, Bucket)"]
    S14["14. Restart-Durable Retrieval & Provenance\n(GET result + canonical lifecycle states +\ntrace correlation + frontend-ready contract)"]

    S1 --> S2 --> S3
    S3 -->|"Ineligible / Classical-only"| CP["Classical Pipeline\n(Untouched & Always Works)"]
    S3 -->|"Eligible & Public"| S4 --> S5 --> S6 --> S7 --> S8 --> S9
    S9 -->|"Raw counts + mode + evidence"| S10 --> S11 --> S12 --> S13 --> S14
    S9 -.->|"No IBM QPU creds"| BLK["BLOCKED_EXTERNAL_DEPENDENCY\n(HTTP 503, never fabricated)"]
    S7 -.->|"QCG unavailable & fallback allowed"| S5
```

---

## 3. Lifecycle Gap Matrix (Steps 1–14)

| Step | Lifecycle Requirement | Current State | Status | Gap / Finding Ref |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Samachar receives public intelligence | Implemented & verified classically; Guptachar boundary exists | **Verified** | — |
| 2 | Classical NLP/ML extracts structured intelligence | `news_intelligence_service.py`, `entity_extractor.py`, `ConflictDetector` exist | **Verified** | — |
| 3 | Eligibility gate determines valid optimization problem | Exists in **both** Impl A (2–4 q) & Impl B (2–6 q) with divergent rules & Impl A auth/classification gap | **Implemented** | GAP-001, NEW-01 |
| 4 | Transform eligible intelligence into valid QUBO/graph | Manual JSON payloads only; no NLP/ConflictDetector → QUBO/graph transformer | **Not implemented** | GAP-003 |
| 5 | Reproducible classical baseline computed | Impl A: `range(1, 1<<n)` subset scorer (skips `0`); Impl B: exact MaxCut (fallback only, not baseline comparison) | **Implemented** | GAP-003, NEW-09 |
| 6 | Canonical Samachar Quantum Bridge submits to QCG | Two competing bridges; incompatible QASM dialects (3.0 vs 2.0), validators, trace rules | **Implemented** | GAP-001, GAP-002 |
| 7 | QCG governs execution | `POST /hybrid/submit` active in `bhiv-QCG-audit`, returns `invocation_id == evidence.trace_id` | **Verified** | GAP-002, NEW-06 |
| 8 | QAL owns quantum algorithms & math formulation | Live `/hybrid/submit` does not invoke QAL; QAL repo not checked out locally | **Dependency-blocked** | GAP-004, GAP-005 |
| 9 | MQR handles simulator or authorized QPU execution | Live `/hybrid/submit` runs local `AerSimulator()` directly; `QISKIT_IBM_TOKEN` missing | **Dependency-blocked** | GAP-004, GAP-008, NEW-05 |
| 10 | Quantum measurement counts decoded correctly | No `decode_quantum_counts`, no `bitstring[::-1]`, no `variable_map` | **Not implemented** | GAP-003 |
| 11 | Feasibility & objective values independently verified | No constraint validator or independent objective recomputation on returned counts | **Not implemented** | GAP-003 |
| 12 | Results compared against classical baseline | Neither bridge compares quantum counts against classical optimum | **Not implemented** | GAP-003 |
| 13 | Raw evidence & decoded intelligence persisted | Impl A: `OutputStore` + `ReplayStore`; Impl B: overwrites input `trace_id` in `OutputStore`, no `ReplayStore` | **Implemented** | NEW-10 |
| 14 | Results retrievable after service restart | Impl A supports restart retrieval via `GET /api/v1/quantum/bridge/{trace_id}` + `ReplayStore`; Impl B has no GET route and no `ReplayStore` | **Implemented** | GAP-001, GAP-006 |

---

## 4. Cross-Repository Ownership & Trust Boundaries

```mermaid
flowchart LR
    subgraph Tanishka["Tanishka — Primary Scope (bhiv-News-Ai)"]
        NB["unified_tools_backend/\nCanonical Bridge, Contract Validation,\nPilot Formulation, Decoder, Security Tests"]
        FE_H["blackhole-frontend/\nReadiness & Handoff Contract Only\n(until ownership confirmed)"]
    end

    subgraph Ganesh["Ganesh — Build Lead & QAL"]
        QAL_O["BHIV_Quantum_Application_Layer\nQUBO-to-Ising, QAOA/VQE Corrections"]
        QCG_J["QCG ↔ QAL Integration"]
    end

    subgraph Dhiraj["Dhiraj / Ops — Runtime & Credentials"]
        MQR_O["Marine_Quantum_runtime-final\nQCG ↔ MQR Routing"]
        QPU_O["Authorized IBM Quantum Credentials"]
    end

    subgraph Ishan["Ishan — Security Review"]
        SEC["Guptachar Boundary, JWT/RBAC,\nClassification Fail-Closed Review"]
    end

    subgraph Pritesh["Pritesh — Trust & Ledger"]
        VAJ_O["VAJRA Blockchain & ICR\nProvenance Sync"]
    end

    NB -->|"HTTP /hybrid/submit"| QCG_J
    QCG_J --> QAL_O
    QCG_J --> MQR_O
    MQR_O --> QPU_O
    QCG_J -.-> VAJ_O
    NB -.->|"Security Review"| SEC
```
