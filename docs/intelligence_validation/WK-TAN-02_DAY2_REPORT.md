# WK-TAN-02 — Day 2 Report: Truth Intelligence Pipeline Integration (P1)

- **Requirement:** `SAM-REQ-03`
- **Reviewer:** Ganesh
- **Branch:** `tanishka/intelligence-validation-dec2026`
- **Base Commit:** `30ab1cb` (`fix: complete WK-TAN-01 Day 1 intelligence quality fixes`)
- **Date (UTC):** `2026-12-29`

---

## 1. Objective & Implementation Summary

Integrated the existing root-level `truth_intelligence` pipeline into both public Samachar workflows:

1. `POST /api/v1/intelligence/manual` (manual intelligence intake)
2. `POST /api/ingest` (multimodal file ingestion)

Both public responses now expose three normalized, schema-stable, fail-closed intelligence outputs without duplicating pipeline execution:

- `source_reliability`
- `event_match`
- `conflict_flags`

On `POST /api/ingest`, these three outputs are exposed both at the top level of `IngestionResponse` (as backward-compatible optional fields) and inside `canonical_intelligence` (and persisted in `OutputStore` `result.json` before returning). On `POST /api/v1/intelligence/manual`, they are exposed at the top level of the canonical intelligence response alongside the existing `truth_intelligence` signal block.

> **Path Note:** `truth_intelligence/pipeline_integration.py` lives at repository root (`truth_intelligence/`), not under `unified_tools_backend/truth_intelligence/`. No duplicate package was created.

---

## 2. Initial Repository State

- **Branch:** `tanishka/intelligence-validation-dec2026` (up to date with `origin/tanishka/intelligence-validation-dec2026`)
- **HEAD commit:** `30ab1cb` (`fix: complete WK-TAN-01 Day 1 intelligence quality fixes`)
- **Pre-existing untracked files preserved (untouched):**
  - `bhiv-News-Ai-quantum-audit/`
  - `quantum_bridge_callers.txt`
  - `sprint2_tests_after_async.txt`
  - `sprint2_tests_after_jwt.txt`
  - `sprint2_tests_after_multipart.txt`
  - `sprint2_tests_after_pymongo.txt`
  - `sprint2_tests_after_setup.txt`
- **Baseline `test_truth_intelligence.py`:** `7/7 passed` (exit `0`).
- **Dataset integrity:** `docs/intelligence_validation/evaluation_dataset.jsonl` (n=100) was **not** modified.

---

## 3. Existing Components Reused

- `truth_intelligence/pipeline_integration.py` (`TruthIntelligenceLayer`, `TruthIntelligenceConfig`)
- `truth_intelligence/truth_classifier.py` (`TruthLevel`, `classify_truth_level`, `get_event_truth_metadata`)
- `truth_intelligence/source_reliability.py` (`SourceReliabilityScorer`, `get_source_metadata`, `get_source_reliability_score`)
- `truth_intelligence/event_matcher.py` (`EventMatcher`, `match_events`, `get_matched_event_groups`)
- `truth_intelligence/conflict_detector.py` (`ConflictDetector`, `detect_conflicts`, `get_event_conflict_metadata`)
- `truth_intelligence/truth_state_engine.py` (`TruthStateEngine`, `resolve_truth_state`)
- `unified_tools_backend/analysis/manual_intelligence_service.py` (`ManualIntelligenceService`)
- `unified_tools_backend/runtime/guptachar_boundary.py` rules (mirrored in `truth_intelligence/pipeline_integration.py` to avoid circular imports with FastAPI)
- `unified_tools_backend/runtime/replay_store.py` & `unified_tools_backend/runtime/output_store.py`

---

## 4. Root Causes, Integration Gaps & Changes Made

### Gaps Found

1. **Disconnected pipeline:** `ManualIntelligenceService` and `/api/ingest` only ran `NewsIntelligenceService`; `TruthIntelligenceLayer` was only wired into `GuptacharGovernanceService`.
2. **No public/restricted boundary in `TruthIntelligenceLayer`:** `all_events` was passed unfiltered into event matching, conflict detection, and truth resolution, and `event_matching.matched_groups[*].canonical_event` exposed full raw event dicts.
3. **Cross-boundary global mutable scorer state:** `TruthIntelligenceLayer.__init__` instantiated `self._source_scorer`, but `get_truth_signals()` ignored it and called module-level global functions mutating `_global_scorer` across both Guptachar and public Samachar callers.
4. **Double-processing and citation double-counting:** `get_event_truth_metadata` called `classify_truth_level` twice; `TruthStateEngine` called `detect_conflicts` and `detect_conflicts_with_details`; and scoring through `TruthStateEngine` incremented `citation_count` a second time per request.
5. **Malformed-input & domain-matching bugs:**
   - Non-dict entries, `None`/string/`NaN` `authority_score`, non-string `source_type`/`url` could raise runtime errors.
   - `EventMatcher.match_events` overwrote `match_result` on later non-matching loop iterations (reporting wrong `match_score`, e.g. `0.515` instead of `0.536`).
   - `EventMatcher._calculate_time_score` failed with `TypeError` when comparing naive and timezone-aware timestamps.
   - **Substring credibility inflation bug:** `SourceReliabilityScorer` matched short keys like `"ap"` as arbitrary substrings, inflating `"text_adapter"` to `0.68` (`LOW`) instead of honest `"unknown"` baseline `0.46` (`VERY_LOW`). Fixed using exact/registrable-host/token-boundary matching (also blocks phishing subdomains like `reuters.com.evil.example`).

### Changes Applied

- `truth_intelligence/pipeline_integration.py`
  - Added fail-closed boundary helpers: `is_restricted_event_for_public`, `filter_public_events`, `filter_public_sources`.
  - Added normalized public output helpers: `format_source_reliability_output`, `format_event_match_output`, `format_conflict_flags_output`, `normalize_public_truth_outputs`.
  - Added `public_only: bool = False` and `isolate_scorer: bool = False` to `TruthIntelligenceConfig`.
  - Enforced `PermissionError` when a restricted primary event enters `public_only=True` mode; filtered restricted/unclassified/low-truth siblings from `all_events`; projected `event_match.groups` to safe metadata keys only (`group_id`, `event_count`, `match_score`, `match_reasons`).
  - Added `_ReadOnlyScoreLookup` so `TruthStateEngine` uses precomputed scores without double-incrementing `citation_count`.
  - Preserved all 6 original keys inside `get_truth_signals()` for backward compatibility (`GuptacharGovernanceService` and `test_truth_intelligence.py`).
- `truth_intelligence/source_reliability.py`
  - Hardened against non-dict sources, malformed/`NaN`/out-of-range `authority_score`, non-string `source_type`/`url`.
  - Added `SourceReliabilityScorer.get_source_metadata()` and optional `scorer` parameter on module `get_source_metadata()`.
  - Replaced substring domain matching with `_match_known_domain()` (exact, multi-label suffix with `pib.gov.in` handling, registrable host label for domains, token-boundary split for non-dot IDs).
- `truth_intelligence/event_matcher.py`
  - Fixed `match_score` overwrite bug by averaging `matched_scores`.
  - Normalized naive and tz-aware timestamps to UTC before subtraction.
  - Guarded against non-list/non-dict inputs.
- `truth_intelligence/conflict_detector.py`
  - Guarded `detect_conflicts` and `detect_conflicts_with_details` against non-list/non-dict inputs and consistent `conflict_count`/`conflicting_event_count` fields.
- `truth_intelligence/truth_classifier.py`
  - Guarded against non-dict entries and non-numeric/`NaN` `authority_score`/`authority_level`; eliminated duplicate `classify_truth_level` call in `get_event_truth_metadata`.
- `truth_intelligence/truth_state_engine.py`
  - Added optional `source_scorer` and `conflict_detector` injection (and `engine` parameter on `resolve_truth_state`).
  - Single-pass conflict detection via `detect_conflicts_with_details`.
- `unified_tools_backend/analysis/manual_intelligence_service.py`
  - Added `_build_truth_event` and `_run_truth_intelligence` invoking `TruthIntelligenceLayer` once per cache MISS with `public_only=is_public_scope` and `isolate_scorer=True`.
  - Exposed `truth_intelligence`, `source_reliability`, `event_match`, and `conflict_flags` on `canonical_intelligence`; appended `"Truth Intelligence"` to `processing_trace["steps"]`.
  - Safely normalized legacy/incomplete replay records on HIT without re-running NLP or truth intelligence.
  - Safely handled non-dict/malformed `intelligence_result`.
- `unified_tools_backend/main.py`
  - Added optional `source_reliability`, `event_match`, `conflict_flags` fields to `IngestionResponse`.
  - Added fail-closed `is_restricted_event_for_public` HTTP `403` guards on both public `/api/v1/intelligence/manual` and `/api/ingest`.
  - Normalized and attached the three truth outputs directly from `canonical_intelligence` (zero duplicate processing) before `OutputStore().write_result()` on `/api/ingest`.
- `unified_tools_backend/tests/test_truth_intelligence_integration.py` (new, 17 tests)

---

## 5. Actual API Response Examples

### A. `POST /api/v1/intelligence/manual` (source: `"reuters"`)

```json
{
  "schema_version": "1.0.0",
  "trace_id": "SAM-6b4c4ed5-9606-4d28-94d5-9154785542d6",
  "source_reliability": {
    "source_id": "reuters",
    "reliability_score": 0.68,
    "average_reliability_score": 0.68,
    "reliability_tier": "LOW",
    "is_reliable": false,
    "citation_count": 1,
    "sources": {
      "reuters": {
        "source_id": "reuters",
        "reliability_score": 0.68,
        "citation_count": 1,
        "is_reliable": false,
        "reliability_tier": "LOW",
        "total_reports": 0,
        "verified_reports": 0,
        "false_reports": 0
      }
    }
  },
  "event_match": {
    "is_matched": false,
    "matched_group_count": 0,
    "matched_event_count": 0,
    "groups": []
  },
  "conflict_flags": {
    "conflict_flag": false,
    "has_conflict": false,
    "conflict_types": [],
    "conflicting_fields": [],
    "conflict_count": 0,
    "conflicting_event_count": 0
  },
  "processing_trace": {
    "status": "SUCCESS",
    "steps": [
      "Manual Ingestion",
      "Samachar Intelligence",
      "Truth Intelligence",
      "Canonical Mapping"
    ],
    "large_text_processing": {}
  },
  "replay": {
    "status": "MISS",
    "input_fingerprint": "sha256:b5a26110170657a0304620484b6d8da3caa369b732f89704f9834a54eaf76b85",
    "original_trace_id": "SAM-6b4c4ed5-9606-4d28-94d5-9154785542d6"
  }
}
```

### B. `POST /api/ingest` (file: `policy.txt`, post domain-boundary fix)

```json
{
  "status": "success",
  "filename": "policy.txt",
  "detected_format": "txt",
  "selected_route": "text_adapter",
  "trace_id": "SAM-TRACE-b5660480-69fd-48af-a843-59847d6ee19b",
  "source_reliability": {
    "source_id": "text_adapter",
    "reliability_score": 0.46,
    "average_reliability_score": 0.46,
    "reliability_tier": "VERY_LOW",
    "is_reliable": false,
    "citation_count": 1,
    "sources": {
      "text_adapter": {
        "source_id": "text_adapter",
        "reliability_score": 0.46,
        "citation_count": 1,
        "is_reliable": false,
        "reliability_tier": "VERY_LOW",
        "total_reports": 0,
        "verified_reports": 0,
        "false_reports": 0
      }
    }
  },
  "event_match": {
    "is_matched": false,
    "matched_group_count": 0,
    "matched_event_count": 0,
    "groups": []
  },
  "conflict_flags": {
    "conflict_flag": false,
    "has_conflict": false,
    "conflict_types": [],
    "conflicting_fields": [],
    "conflict_count": 0,
    "conflicting_event_count": 0
  }
}
```

---

## 6. Security Validation Evidence

- **Restricted dataset fixtures (`RES-001`..`RES-015`):** `15/15` blocked by `is_restricted_event_for_public` and `filter_public_events` (and `15/15` in `run_evaluation.py`).
- **Indirect leakage isolation:** Passing restricted Guptachar (`GUP-`) and unclassified records alongside a public event in `TruthIntelligenceLayer(public_only=True)` leaked zero restricted text, IDs, source IDs, or `ingested_by` values, triggered zero false matches, and triggered zero false conflicts.
- **Primary restricted rejection:** Passing a restricted primary event to `get_truth_signals(..., public_only=True)` raises `PermissionError`; public `/api/ingest` and `/api/v1/intelligence/manual` fail closed with HTTP `403` if a restricted record is ever returned from the service layer.
- **Projected `event_match` safety:** Contains only `{group_id, event_count, match_score, match_reasons}` — never `canonical_event`, raw `content`, `summary`, or `actor`.
- **Scorer state isolation:** Global mutations via `update_source_verification()` do not alter public `ManualIntelligenceService` `source_reliability` scores or `citation_count`.
- **Authentication preserved:** Unauthenticated `POST /api/v1/intelligence/manual` and `POST /api/ingest` return HTTP `401`.
- **Existing boundary suites:** `test_governance_and_telemetry.py` and `test_guptachar_boundary.py` both pass 100%.

---

## 7. Synthetic n=100 Evaluation Results (`docs/intelligence_validation/run_evaluation.py`)

Executed with isolated temp `SAMACHAR_REPLAY_DB_PATH`, `OUTPUT_STORAGE_ROOT`, and `GUPTACHAR_STORAGE_ROOT`:

- **spaCy model:** `core_web_sm` (`has_ner=True`)
- **ClassificationEngine:** `acc=1.0`, `macro_f1=1.0` (`n=25`)
- **samachar_api.pick_category:** `acc=0.0`, `macro_f1=None` (pre-existing baseline; unrelated to WK-TAN-02)
- **Sentiment polarity:** `acc=0.84`, `macro_f1=0.8312`
- **Entity F1 (all):** `TP=22, FP=3, FN=6, precision=0.88, recall=0.7857, f1=0.8302`
- **Guptachar boundary:** `15/15` passed
- **Duplicates:** `6/10` passed (pre-existing trimmed-SHA256 baseline)
- **Malformed:** `10/10` passed
- **Conflicting:** `10/10` passed
- **Multilingual:** `10/10` no-crash, `3/10` classified
- **Multimodal/Docs/Geo:** `9` pass, `1` blocked (`MM-010` `VISION_RUNTIME_URL` unconfigured), `0` fail
- **Search/Retrieval:** `10/10` exact, `P@5=1.0`, `R@5=1.0`, `tz_bug=False`

In addition, `test_synthetic_n100_dataset_truth_pipeline_validation` directly validated all 25 `public_news` cases, all 15 `synthetic_restricted` cases, all 9 detector-based `conflicting` cases (`CON-001..CON-005, CON-007..CON-010`), and all 4 valid `multimodal_docs_geo` file formats through `/api/ingest`.

---

## 8. Test Results

| Suite | Passed | Failed | Skipped | Errors | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| `test_truth_intelligence.py` (root, post domain-boundary fix) | 7 | 0 | 0 | 0 | `Match Score: 0.536` (bug fix) |
| `tests/test_truth_intelligence_integration.py` (post domain-boundary fix) | 17 | 0 | 0 | 0 | 2 third-party warnings |
| Related 7-file pytest run (`test_truth_intelligence_integration`, `test_intelligence_http_contract`, `test_governance_and_telemetry`, `test_guptachar_boundary`, `test_manual_intelligence_service`, `test_samachar_svacs_integration`, `test_replay_store`) | 72 | 0 | 0 | 0 | Run prior to the 1-test domain-boundary addition (`72` = `16+56`; new test verified in 17/17 re-run) |
| `tests/intelligence_quality/` | 66 | 0 | 0 | 0 | 1 third-party warning (`python_multipart`) |

**Unique test total across all suites (latest run of each):** **146 passed, 0 failed, 0 skipped, 0 errors** (`7` root + `17` new integration + `56` existing 6-file API/boundary/contract/replay/SVACS + `66` `intelligence_quality`).

---

## 9. Files Modified / Added

Modified:
- `truth_intelligence/pipeline_integration.py`
- `truth_intelligence/source_reliability.py`
- `truth_intelligence/event_matcher.py`
- `truth_intelligence/conflict_detector.py`
- `truth_intelligence/truth_classifier.py`
- `truth_intelligence/truth_state_engine.py`
- `unified_tools_backend/analysis/manual_intelligence_service.py`
- `unified_tools_backend/main.py`
- `docs/intelligence_validation/evaluation_results.json` (regenerated by `run_evaluation.py`)

Added:
- `unified_tools_backend/tests/test_truth_intelligence_integration.py`
- `docs/intelligence_validation/WK-TAN-02_DAY2_REPORT.md`

---

## 10. Remaining Issues & Blockers

- **Single-record ingestion context:** Public `/api/ingest` and `/api/v1/intelligence/manual` currently evaluate `truth_intelligence` against the submitted event only (no persistent cross-request public event index is queried yet), so `event_match.is_matched` is `false` and `conflict_flags.conflict_flag` is `false` for standalone single-record submissions until a verified public-only corpus is explicitly supplied/wired.
- **External dependencies (unchanged from Day 1):** `VISION_RUNTIME_URL` unconfigured (`MM-010` blocked), `BUCKET_URL` unconfigured (tests use `FixtureBucket`).
- **Pre-existing non-blocking baselines:** `samachar_api.pick_category` (`acc=0.0`), trimmed-SHA256 duplicates (`6/10`), and third-party `PendingDeprecationWarning` (`python_multipart`) / `DeprecationWarning` (`BlockingPortal`) remain outside WK-TAN-02 scope.
- **Local `replay_store.db` note:** During the first run of `test_truth_intelligence_integration.py`, two direct service tests lacked `SAMACHAR_REPLAY_DB_PATH` isolation and wrote to local `unified_tools_backend/output/replay_store.db` (hash changed from `8A009350...` to `DDB035D3...`). An `autouse=True` isolation fixture was immediately added; the subsequent 72-test run verified `BEFORE_SHA256 == AFTER_SHA256` (`DDB035D3...`).

---

## 11. Acceptance Criteria Status

| Criterion | Status |
| --- | --- |
| Existing `truth_intelligence` pipeline integrated into `/api/ingest` and `/api/v1/intelligence/manual` | **PASS** |
| Both endpoints expose `source_reliability`, `event_match`, `conflict_flags` | **PASS** |
| No unnecessary duplicate processing (verified via spy: 1 call on MISS, 0 on HIT) | **PASS** |
| Backward compatibility preserved | **PASS** |
| Missing/malformed/incomplete inputs handled safely | **PASS** |
| Restricted Guptachar isolation (direct, indirect, scorer state, auth 401/403) | **PASS** |
| Synthetic n=100 evaluation script executed cleanly | **PASS** |
| `tests/intelligence_quality/` regression-free (`66/66`) | **PASS** |
| Day 2 report created (`docs/intelligence_validation/WK-TAN-02_DAY2_REPORT.md`) | **PASS** |
| No branch switch, reset, clean, commit, or push performed | **PASS** |
