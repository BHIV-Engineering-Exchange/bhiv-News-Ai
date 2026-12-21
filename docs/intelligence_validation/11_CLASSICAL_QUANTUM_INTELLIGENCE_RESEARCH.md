# 11 — Classical-First & Quantum Intelligence Assessment

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Related worktree:** `audit/samachar-qcg-p0-fixes` (`df4c199`, inspected read-only)
- **Honesty rule:** No quantum advantage and no physical QPU execution are claimed.

## 1. Existing Quantum Bridge Implementations

Two separate Quantum Bridge modules exist in `origin/main` (`31382ba`):

| Attribute | `quantum_bridge/service.py` | `runtime/quantum_bridge_client.py` |
| --- | --- | --- |
| FastAPI Route | `POST /api/v1/quantum/bridge` (`main.py:8198`) | `POST /api/v1/intelligence/quantum-bridge` (`main.py:8641`) |
| Auth Dependency | `Depends(require_real_user)` | `Depends(require_real_user)` via `main.py:8688` (**DEF-SEC-03 FIXED**) |
| Guptachar `GUP-` Block | **Missing** (**DEF-SEC-02**) | **Enforced** (verified HTTP `403`, `BLOCKED`) |
| Qubit Bounds | `2–4` (`eligibility.py:17-18`) | `2–6` (`quantum_bridge_client.py:32-33`) |
| Classical-First Gate | Yes (`CLASSICAL_PATH_ONLY`) | Yes (verified `news_summarization` → HTTP `200`, `CLASSICAL_ONLY`) |
| Classical Fallback | `ClassicalFallbackRunner` | `solve_maxcut_classical()` (verified exact 3-node cut `3.0`, bitstring `010`) |
| Simulator vs Live QPU | Checks `live_qpu_available`; rejects live request if false | Labels `is_simulator=not is_live`, `execution_state="SIMULATED"` vs `"HARDWARE"` |
| OutputStore / Evidence | Writes manifest + `ReplayStore` | Writes manifest + optional Bucket + Cyber-Kavach |

## 2. Verification Summary

- **Classical-first:** **VERIFIED** locally (`news_summarization` stays `CLASSICAL_ONLY`, HTTP `200`).
- **Classical MaxCut fallback:** **VERIFIED** locally (exact enumeration: 3-node graph edges `(0,1,w=1), (1,2,w=2)` → `best_bitstring="010"`, `cut_value=3.0`).
- **Guptachar export block:** **PARTIAL** — enforced on `runtime/quantum_bridge_client.py`, **missing** on `quantum_bridge/service.py` (**DEF-SEC-02**).
- **Simulator vs Physical QPU:** **BLOCKED** for live hardware. Per `DEP/blockers.md`, QCG reports `live_qpu_available: false` (`aer_simulator` only); `requires_live_hardware=True` fails closed (`503 QUANTUM_HARDWARE_BLOCKED`).
- **Audit worktree (`df4c199`):** Contains 4 commits ahead of `origin/main` adding strict parent-trace correlation (`parent_trace_valid`, `ids_valid`) and `_validate_live_hardware_response()` (rejects fake `aer-sim-`/`ibmsim-` job IDs claiming `QUANTUM_LIVE`, requires `result_hash` and live provenance booleans) to `runtime/quantum_bridge_client.py` (+359 lines), plus 449 lines of tests in `test_quantum_bridge.py` and 3 audit addenda. Read-only inspected; not merged into this branch.
- **Complementarity note:** `df4c199` does **not** touch `main.py` or `quantum_bridge/service.py`, so our **DEF-SEC-01**, **DEF-SEC-02**, **DEF-SEC-03** (auth wiring in `main.py` + optional `dependencies` param), and **DEF-SEC-04** fixes are complementary (reconcile the `create_quantum_bridge_router` / `test_quantum_bridge.py` edits cleanly during merge).
