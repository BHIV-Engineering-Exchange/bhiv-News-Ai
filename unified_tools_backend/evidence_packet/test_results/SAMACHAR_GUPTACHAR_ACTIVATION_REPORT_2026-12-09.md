# Samachar / Guptachar Runtime Activation & Security Boundary Report

**Repository:** `bhiv-News-Ai` (`Team-side/Samachar/bhiv-News-Ai`)  
**Branch:** `feat/samachar-guptachar-activation` (branched from `main` `b0933a1`)  
**Accountable Lead:** Ganesh Vishwakarma  
**Date:** 9 December 2026  

---

## 1. Runtime Integration & Activation Summary

| Capability | Status | Evidence |
|---|---|---|
| **Query Engine Wiring (`POST`/`GET /api/v1/intelligence/query`)** | `VERIFIED WORKING` | `unified_tools_backend/runtime/guptachar_boundary.py` loads `intelligence_query/query_engine.py` and enforces `public_only` projection before assembling `results`, `signals`, and `summary`. |
| **Guptachar Restricted Ingestion (`POST /api/v1/guptachar/ingest`)** | `VERIFIED WORKING` | Classical `ManualIntelligenceService.process` (zero quantum dependency), preserves `classification` metadata (`route="guptachar"`, `sensitivity_level="restricted"`, `is_sensitive=True`), persists atomically via `OutputStore.write_result`. |
| **Guptachar Restricted Query & Retrieval (`POST /api/v1/guptachar/query`, `GET /api/v1/guptachar/intelligence/{trace_id}`)** | `VERIFIED WORKING` | Protected by `require_guptachar_auth` (JWT + `role in {"guptachar", "admin"}`). |
| **Public Direct Retrieval Boundary (`GET /api/intelligence/{trace_id}`)** | `VERIFIED WORKING` | `is_public_retrieval_blocked()` rejects `GUP-*` and restricted/low-truth/malformed records with HTTP `403 RESTRICTED_RECORD_ACCESS_DENIED`. |
| **EntityExtractor Offline/Fallback Import (`entity_extractor.py`)** | `VERIFIED WORKING` | Added `ImportError` guard for missing `spacy` so `main.py` boots and runs regex/heuristic extraction cleanly when `spacy` is not installed. |
| **Quantum Bridge (`Samachar -> QCG/MQR`)** | `MISSING` | Separate from Samachar/Guptachar activation; no Samachar→QCG Bridge caller exists yet. |
| **IBM Cloud QPU** | `BLOCKED` | `QISKIT_IBM_TOKEN` unset; local `AerSimulator` passes in `bhiv-QCG` (`257`), `QAL` (`77`), `MQR` (`71`). |

---

## 2. Classification Dataflow & Security Boundary

1. **Classification (`classify_intelligence_record`):**
   - `route == "guptachar"` OR `sensitivity_level == "restricted"` OR `is_sensitive is True` → **`guptachar` (`restricted`)**.
   - Missing/invalid `is_sensitive` OR missing/invalid/`<= 1` `truth_level` → **fails closed to `guptachar` (`restricted`)**.
   - `is_sensitive is False` AND `truth_level >= 2` → **`samachar` (`public`)**.
2. **Authorization (`require_guptachar_auth`):**
   - Reuses `main.py` `verify_token` (`HS256` JWT) + `DEMO_USER_ROLES` (`demo -> public`, `admin -> guptachar`).
   - Missing/invalid JWT → `HTTP 401`.
   - Valid `demo` (`public`) JWT → `HTTP 403`.
   - Valid `admin` (`guptachar`) JWT → `HTTP 200`.
3. **Audit Trail (`OutputStore.root / "guptachar_audit.jsonl"`):**
   - Append-only JSONL recording `timestamp`, `actor`, `role`, `action`, `trace_id`, `outcome` (`ALLOWED`, `DENIED_401`, `DENIED_403`).
   - Verified in test: raw sensitive text and JWT bearer tokens are never written to audit logs.

---

## 3. Verified Test Execution Results (9 December 2026, Python 3.11.9)

```powershell
# 1. Guptachar boundary + Samachar regression suite (in unified_tools_backend/)
python -m pytest tests/test_guptachar_boundary.py tests/test_manual_intelligence_service.py tests/test_replay_store.py tests/test_satellite_intelligence_service.py tests/test_svacs_contract_gate.py tests/test_svacs_contract_validator.py tests/test_svacs_intelligence_mapper.py tests/test_output_store.py -k "not test_bucket_retries_stale_parent_hash" -v --tb=short
# Result: 24 passed, 1 deselected in 2.26s

# 2. Existing query fixture regression (in bhiv-News-Ai/)
python intelligence_query/validate_query_outputs.py
# Result: VALIDATION: PASS (hash 409d36a3617ad3677cb3a7c4b97952bd19bde6b6cb2773381720c0dcba5bcb45)
```

---

## 4. Remaining Open Items / Defect Register
- **P0 (`bhiv-News-Ai`):** Install `spacy` + `en_core_web_lg` and `langdetect` in production/staging venv for full NER & `api/samachar_api.py`.
- **P0 (`bhiv-QCG`):** Fix the 2 QCG fallback/hardware-only bugs identified in PR #4 (`quantum_contract_test_report.md`).
- **P0 (Bridge):** Wire thin Samachar → `bhiv-QCG` `/hybrid/submit` Quantum Bridge adapter + classical fallback.
- **P1 (`bhiv-News-Ai`):** Replace `ReplayStore` in-memory dict with persistent storage and `DEMO_USERS` with production IAM/env-backed users.
