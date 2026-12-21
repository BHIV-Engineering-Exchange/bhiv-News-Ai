# 05 — Guptachar Intelligence Classification & Security Boundary Report

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Priority:** P0 Critical · **Commit:** `31382ba`
- **Owner:** Tanishka Rajkiran Vinodiya · **Security Coordination:** Ishan Shirode

## 1. Synthetic Restricted Boundary Tests (`RES-001` – `RES-015`)

All 15 synthetic restricted, missing-label, ambiguous, malformed, outer-override, and `GUP-` trace-prefix cases were tested directly against `runtime/guptachar_boundary.py` (`classify_intelligence_record` + `is_public_retrieval_blocked`):

- **Result:** **15 / 15 PASS** (all failed closed to `guptachar` / `public_retrieval_blocked=True`).
- Verified behaviors:
  - Explicit `route="guptachar"`, `sensitivity_level="restricted"`, `is_sensitive=True/"true"` → blocked (`explicit_restricted`).
  - Nested `classification` restricted → blocked (`explicit_restricted`).
  - Outer restricted overrides nested public (`RES-011`, `RES-012`) → blocked (`explicit_restricted`).
  - `GUP-` trace prefix overrides public classification (`RES-013`) → blocked.
  - Missing labels (`RES-006`), non-dict `classification` (`RES-007`), ambiguous boolean `"maybe"` (`RES-008`), invalid/boolean `truth_level` (`RES-009`, `RES-010`), `truth_level <= 1` (`RES-004`, `RES-005`), unknown `route`/`sensitivity_level` (`RES-014`, `RES-015`) → all fail closed.

## 2. Confirmed P0 Security Defects (ESCALATE TO ISHAN & GANESH)

| ID | Severity | Location | Finding |
| --- | --- | --- | --- |
| **DEF-SEC-01** | **P0** | `unified_tools_backend/main.py:8300-8324` (`_load_public_output_store_items` → `GET /api/v1/live-feed`) | **Fail-open filter:** only checks top-level `boundary == "guptachar"` or `route == "guptachar"`. Verified via `evaluation_results.json`: fails to block both **nested restricted** records (`classification.route == "guptachar"`) and **missing-classification** records! |
| **DEF-SEC-02** | **P0** | `unified_tools_backend/main.py:8198-8211` + `quantum_bridge/service.py` | `POST /api/v1/quantum/bridge` does **not** check `is_public_retrieval_blocked()` or `source_trace_id.startswith("GUP-")` before forwarding workloads to QCG. |
| **DEF-SEC-03** | **P0** | `unified_tools_backend/runtime/quantum_bridge_client.py:356` | `POST /api/v1/intelligence/quantum-bridge` blocks `GUP-` records (verified HTTP `403`, `BLOCKED`) but has **no authentication dependency** (`Depends(require_real_user)`). |
| **DEF-SEC-04** | **P0** | `unified_tools_backend/main.py:8260-8273` (`GET /api/v1/quantum/bridge/{trace_id}`) | Reads `OutputStore().read_by_trace_id()` directly without checking `is_public_retrieval_blocked()`. |
| **DEF-SEC-05** | **P1** | `main.py` (dual routers) | Two separate Guptachar auth/storage systems coexist (`HS256` roles in `auth/bhiv_auth.py` + `output_guptachar/` vs `RS256` permissions in `runtime/guptachar_boundary.py` + `OutputStore/guptachar/`). |
| **DEF-SEC-06** | **P1** | `intelligence_query/query_engine.py:238,290` | `build_response()` and `run_query()` default to `public_only=False` (fails open if a caller omits `public_only=True`). |
| **DEF-SEC-07** | **P1** | `sankalp-insight-node/agents/summarizer.py:20` | Dev API key literal `"uniguru-dev-key-2025"` and URL literal committed inside `os.environ.get(...)`. |
| **DEF-SEC-08** | **P2** | `api/samachar_api.py`, `sankalp-insight-node` (`:8001`) | No BHIV Auth middleware present. |

## 3. Blocked Live Checks

- Live Pravesh SSO / `JWT_SECRET` & `.blackholeinfiverse.com` subdomain cookie mapping (Owner: Auth Owner + Ganesh / Kanishk).
- Approved live Guptachar accounts & role-mapping matrix for staging verification (Owner: Ganesh / GC / Ishan).
- Note: No security controls were weakened; no real restricted data was accessed or created.

## 4. Bounded Remediation Applied (Uncommitted, Branch `tanishka/intelligence-validation-dec2026`)

| Defect | Change Applied | Verification |
| --- | --- | --- |
| **DEF-SEC-01** | `unified_tools_backend/main.py` (`_load_public_output_store_items`) now blocks `GUP-` prefix, top-level `boundary`/`route`, **and** `is_public_retrieval_blocked(record, trace_id)`. | **VERIFIED** via FastAPI `TestClient` (`test_patched_live_feed_and_quantum_bridge_block_restricted_records`) and `evaluation_results.json`. |
| **DEF-SEC-02** | `unified_tools_backend/quantum_bridge/service.py` (`QuantumBridgeService.execute`) rejects `GUP-` / restricted `source_trace_id` with `PermissionError`; `main.py` maps it to HTTP `403 QUANTUM_BRIDGE_RESTRICTED_BLOCKED`. | **VERIFIED** via FastAPI `TestClient` (`403` for both `GUP-` and nested-restricted `source_trace_id`). |
| **DEF-SEC-04** | `unified_tools_backend/main.py` (`get_quantum_bridge_result`) blocks `GUP-` trace IDs and top-level/nested restricted records with HTTP `404`. | **VERIFIED** via FastAPI `TestClient` (`404` for both `GUP-` and nested-restricted records). |
| **DEF-SEC-07** | `sankalp-insight-node/agents/summarizer.py` replaced hardcoded URL/dev-key strings inside `os.environ.get()` with `UNIGURU_URL` / `UNIGURU_API_KEY`. | **VERIFIED** (`evaluation_results.json` runs extractive fallback cleanly when unset). |
| **DEF-SEC-03** | `unified_tools_backend/runtime/quantum_bridge_client.py` (`create_quantum_bridge_router(dependencies=...)`), `main.py:8688` (`Depends(require_real_user)`), and `tests/test_quantum_bridge.py` (`_auth_headers()` + `test_quantum_bridge_requires_authentication`). | **VERIFIED** (`401` unauthenticated; authenticated calls preserve `GUP-` `403`, classical-only `200`, fallback `200`, and `503` block). |

*Full security/governance/quantum/auth/API/contract pytest run (15 files, synthetic `JWT_SECRET`, test-only `SAMACHAR_ENABLE_DEMO_LOGIN=true`): **`142 passed, 0 failed` (`26.07s`)**; `test_truth_intelligence.py`: **`7/7 passed`** (**`149` total passed**).*
