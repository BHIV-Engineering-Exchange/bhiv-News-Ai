# 03 — Data Quality Report

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Dataset:** `evaluation_dataset.jsonl` (100 synthetic cases)
- **Raw Output:** `docs/intelligence_validation/evaluation_results.json`

## 1. Duplicate Detection (`DUP-001` – `DUP-010`) — **6/10 PASS**

Tested SHA-256 of `.strip()`-normalized input (matching `ReplayStore` exact/trimmed behavior) and `query_engine._unique_records_by_event_id`:

| Case | Kind | Expected | Detected | Status |
| --- | --- | --- | --- | --- |
| `DUP-001` | `exact_url_match` | dup | dup | PASS |
| `DUP-002` | `trailing_slash_url` | dup | unique | **FAIL** |
| `DUP-003` | `case_url_match` | dup | unique | **FAIL** |
| `DUP-004` | `utm_query_url` | dup | unique | **FAIL** |
| `DUP-005` | `exact_text_replay` | dup | dup | PASS |
| `DUP-006` | `whitespace_trimmed_replay` | dup | dup | PASS |
| `DUP-007` | `internal_whitespace_text` | dup | unique | **FAIL** |
| `DUP-008` | `identical_event_id_identical_payload` | dup | dup | PASS |
| `DUP-009` | `distinct_articles` | unique | unique | PASS |
| `DUP-010` | `distinct_topics` | unique | unique | PASS |

**Defect DEF-DQ-01 (P1 — Helper Added):** Raw trimmed SHA-256 baseline scores **`6/10`**. Added non-breaking `normalize_dedup_key()` to `unified_tools_backend/source_hash_generator.py` (lowercases scheme/host, strips trailing slash & `utm_*`/`fbclid`/`gclid`/`mc_*` params, sorts query params, collapses internal whitespace) while leaving raw pre-parse `generate_source_hash()` untouched. Canonicalized score: **`9/10`** (verified in `evaluation_results.json`; `DUP-003` intentionally preserves case-sensitive URL paths per RFC 3986).

**Contract Test Root Cause (Verified):** `unified_tools_backend/tests/contract_validation_test.py` initially got `404` on `/api/login` because `main.py:7609` intentionally disables demo login unless `SAMACHAR_ENABLE_DEMO_LOGIN=true` (a working security default). With `SAMACHAR_ENABLE_DEMO_LOGIN=true` (test-only, matching `test_api.py`), `contract_validation_test.py` passed **`7/7` (`7.09s`)** — bringing the 4 contract/fields suites to **`19/19` PASS**.

## 2. Malformed Inputs (`MAL-001` – `MAL-010`) — **9/10 PASS**

- **PASS (9):** `MAL-001` empty TXT rejected; `MAL-002` whitespace-only TXT rejected (fixed); `MAL-004` invalid satellite TS rejected; `MAL-005` naive satellite TS rejected; `MAL-006` `GeoNormalizer.normalize_location("Mars Colony Sector 99") -> None` and `validate_geo_normalized(lat=120.5, lon=250.0) -> False`; `MAL-007` BeautifulSoup strips `<script>`/`<b>` cleanly; `MAL-008` control chars handled without crash; `MAL-009` malformed JSON rejected; `MAL-010` empty CSV rejected.
- **FAIL (1):**
  - `MAL-003`: Missing `title` and `source` silently processed by `NewsIntelligenceService.process()` with zero warning/error.

## 3. Conflicting Reports (`CON-001` – `CON-010`) — **7/10 PASS**

Evaluated `truth_intelligence.conflict_detector.ConflictDetector` + `query_engine._unique_records_by_event_id`:
- **PASS (7):** `CON-001` (`normal` vs `drought`, fixed), `CON-002` (`increase` vs `decrease`), `CON-003` (`casualties: 5` vs `50`, fixed), `CON-004` (`confirmed` vs `denied`), `CON-006` (conflicting duplicate `event_id` dropped cleanly → 0 remaining), `CON-009` & `CON-010` (no-conflict controls).
- **FAIL (3) — Remaining DEF-DQ-02 (P2):** `ConflictDetector` missed:
  - `CON-005`: `Delhi` vs `Mumbai` (location conflict)
  - `CON-007`: `normal` vs `above normal`
  - `CON-008`: `2026-12-10` vs `2026-12-18` (temporal conflict across different `event_id`s)

## 4. Multilingual Robustness (`ML-001` – `ML-010`) — **10/10 no-crash, 3/10 classified**

- None crashed; all 10 produced summaries and sentiment outputs.
- Only **3/10** received non-`Unclassified` categories (`ML-006` German matched English `software`, `ML-009` Hinglish matched `election`/`budget`, `ML-010` Latinized Hindi matched `cricket`/`match`).
- **0/10** extracted any named entities (due to `spacy.blank("en")` + English-only rules).
- Non-Latin scripts (`hi`, `mr`, `ta`, `ar`, `ja`) plus `fr`/`es` all returned `Unclassified` and `neutral`.

## 5. Timestamp & Existing Export Findings

- **Defect DEF-DQ-03 (P1 — FIXED):** `intelligence_query/query_engine.py` now uses `_parse_iso_utc()` for timezone-aware UTC comparisons (`tz_bug=False`; verified in `test_filter_events_normalizes_mixed_timezones_and_rejects_empty_ts`).
- Prior Sprint 2 finding preserved: 2 unresolved title mismatches remain between `sankalp-insight-node/exports/weekly_report.csv` and `weekly_report.json` (provenance unverified).

---

## 6. Dated Closure Update — 21 December 2026 (`BHIV-SAM-GUP-AIML-02`, CI-Verified Locally)

> Preserves all 19 December 2026 baseline sections above unchanged.

- **Malformed Inputs (`MAL-001` – `MAL-010`): `9/10` → `10/10 PASS` (LOCAL / CI-RUNNABLE).**
  - **`MAL-003` CLOSED:** `unified_tools_backend/analysis/news_intelligence_service.py` now validates that at least one of `title` or `source` (`source`/`source_url`/`url`) is non-empty after stripping; records missing both raise `ValueError("Invalid record: missing both 'title' and 'source' metadata")`. Legitimate records with either `title` or `source` continue to pass.
  - Updated `ManualIntelligenceService` and `VisionIntelligenceService` to pass explicit `source` metadata into `NewsIntelligenceService.process()`, preserving existing callers without weakening validation.
  - Regression tests: `unified_tools_backend/tests/intelligence_quality/test_ingestion_and_normalization.py` (`test_malformed_cases_all_pass`, `test_mal_003_rejects_missing_both_title_and_source`, `test_mal_003_preserves_records_with_title_or_source`, `test_mal_003_manual_and_vision_services_supply_source`).
- **Conflicting Reports (`CON-001` – `CON-010`): `7/10` → `10/10 PASS` (LOCAL / CI-RUNNABLE).**
  - **`CON-005` CLOSED (Location conflict):** Added `LOCATION_FIELDS = ['location', 'geo']` and `ConflictType.LOCATION_INCONSISTENCY` in `truth_intelligence/conflict_detector.py`, normalizing whitespace/casing and ignoring empty/`None` values so legitimate missing or formatting-only differences never trigger false conflicts.
  - **`CON-007` CLOSED (Semantic prediction normalization):** Added `_normalize_term()` (normalizing spaces/hyphens/case to underscores) and added `("normal", "above_normal"): True` to `SEMANTIC_CONTRADICTION_PAIRS`. Handles `"above normal"`, `"above-normal"`, `"above_normal"`, `"below normal"` symmetrically without affecting corroborated `"normal"` vs `"normal"`.
  - **`CON-008` CLOSED (Cross-event temporal conflict):** Added cross-event comparison specifically for `EVENT_DATE_FIELDS = ['event_date', 'event_time']` (comparing normalized calendar dates for `event_date` and UTC-normalized datetimes for `event_time`). Does **not** compare `published_at`/`created_at`/`timestamp` across distinct events, preserving legitimate multi-source publication times. Also fixed pre-existing self-conflict bug in same-`event_id` checks by keying on `(event_id, field)` instead of `event_id` alone.
  - Regression tests: `unified_tools_backend/tests/intelligence_quality/test_conflict_detection.py`.
- **Verification note:** `DUP-001`–`DUP-010` remains `6/10` raw trimmed SHA-256 and `9/10` with `normalize_dedup_key()` (`DUP-003` intentionally preserves RFC 3986 case-sensitive URL paths). All offline assertions run via `python -m pytest tests/intelligence_quality/ -v` (from `unified_tools_backend/`).
