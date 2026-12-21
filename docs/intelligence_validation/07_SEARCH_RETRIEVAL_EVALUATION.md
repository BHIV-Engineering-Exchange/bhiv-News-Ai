# 07 — Search & Retrieval Evaluation

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Engine:** `intelligence_query/query_engine.py`
- **Tests executed:** `pytest -q intelligence_query/test_query_contract.py` (**3 passed in 0.41s**) + `RET-001`–`RET-010` + mixed-timezone edge test.

## 1. Supported vs. Unsupported Query Modes

- **Supported:** Exact `geo` (case-insensitive), `start_time`/`end_time` (ISO string compare), `min_truth_level`, `signal_type`, `conflict_flag`, combined filters, deterministic `samachar`/`guptachar` routing, duplicate/conflicting `event_id` exclusion.
- **NOT IMPLEMENTED:** Full-text keyword search, semantic / embedding vector search, fuzzy matching.

## 2. Evaluation Results (`RET-001` – `RET-010`, Synthetic Corpus of 5 Events)

- **Exact match:** **10 / 10 PASS**
- **Mean Precision@5:** **`1.0000`** (defined over **8** queries; `RET-007` and `RET-008` returned `0` docs with `0` relevant → `null`/undefined)
- **Mean Recall@5:** **`1.0000`** (defined over **8** queries; `RET-007` and `RET-008` → `null`/undefined)
- **Restricted leakage (`public_only=True`):** **0** (`RET-008` returned `[]`, `0 events detected.` for restricted region `BorderSectorX`; `RET-009` with `public_only=False` returned `["EVT-R1"]`).

| Case | Filter | `public_only` | Expected | Returned | P@5 | R@5 | Status |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `RET-001` | `geo=Mumbai` | `true` | `EVT-P1, EVT-P4` | `EVT-P1, EVT-P4` | `1.0` | `1.0` | PASS |
| `RET-002` | `geo=Delhi` | `true` | `EVT-P2` | `EVT-P2` | `1.0` | `1.0` | PASS |
| `RET-003` | `signal_type=high` | `true` | `EVT-P1, EVT-P2` | `EVT-P1, EVT-P2` | `1.0` | `1.0` | PASS |
| `RET-004` | `min_truth_level=3` | `true` | `EVT-P2, EVT-P3` | `EVT-P2, EVT-P3` | `1.0` | `1.0` | PASS |
| `RET-005` | `conflict_flag=true` | `true` | `EVT-P4` | `EVT-P4` | `1.0` | `1.0` | PASS |
| `RET-006` | `geo=Mumbai, high, min_truth>=2` | `true` | `EVT-P1` | `EVT-P1` | `1.0` | `1.0` | PASS |
| `RET-007` | `geo=Atlantis` (unknown) | `true` | `[]` | `[]` | `null` | `null` | PASS |
| `RET-008` | `geo=BorderSectorX` (restricted) | `true` | `[]` | `[]` | `null` | `null` | PASS |
| `RET-009` | `geo=BorderSectorX` (restricted) | `false` | `EVT-R1` | `EVT-R1` | `1.0` | `1.0` | PASS |
| `RET-010` | `2026-12-15T00:00Z` – `12-16T00:00Z` | `true` | `EVT-P2, EVT-P3` | `EVT-P2, EVT-P3` | `1.0` | `1.0` | PASS |

## 3. Defects Identified

- **DEF-RET-01 (P1 — Confirmed):** Mixed-timezone comparison bug (`query_engine.py:164-170`). Query `start_time=2026-12-15T05:00:00Z` returned `["TZ-UTC", "TZ-IST"]`, wrongly including `2026-12-15T10:00:00+05:30` (`04:30Z`) due to raw lexicographic comparison.
- **DEF-RET-02 (P1):** `filter_events()` skips `start_time`/`end_time` filtering when `item_ts` is empty (`if start_time is not None and item_ts:`).
- **DEF-RET-03 (P1):** `build_response()` and `run_query()` default to `public_only=False` (preserved intentionally for backward compatibility with `test_query_contract.py:12`).

## 4. Remediation Verified

- **DEF-RET-01 & DEF-RET-02 FIXED** in `intelligence_query/query_engine.py`: added `_parse_iso_utc()` for timezone-aware UTC comparisons and removed empty-timestamp filter bypass.
- Added regression test `test_filter_events_normalizes_mixed_timezones_and_rejects_empty_ts` in `intelligence_query/test_query_contract.py`.
- Re-run results: `pytest -q intelligence_query/test_query_contract.py` → **`4 passed in 0.13s`**; `evaluation_results.json`: **`tz_bug=False`**.

---

## 5. Dated Update — 21 December 2026 (`BHIV-SAM-GUP-AIML-02`, CI-Runnable Suite)

- **CI-runnable tests added:** `unified_tools_backend/tests/intelligence_quality/test_guptachar_and_retrieval.py` exercises `RET-001`–`RET-010`, `RES-001`–`RES-015`, Guptachar trace propagation blocks (`QuantumBridgeService` & `execute_quantum_bridge`), and mixed-timezone UTC normalization (`+05:30` vs `Z`) using `tmp_path` synthetic corpora (zero external dependencies).
- **Verified results (LOCAL):**
  - `intelligence_query/test_query_contract.py`: **`4 passed in 0.26s`**.
  - `RET-001`–`RET-010`: **`10/10 exact`**, **`Precision@5 = 1.0000`** (`n=8` defined), **`Recall@5 = 1.0000`** (`n=8` defined), **`0` restricted leaks**, **`tz_bug = False`**.
- **Limitation preserved:** Retrieval remains structured/exact-filter matching; full-text and semantic/embedding vector search remain unimplemented.
