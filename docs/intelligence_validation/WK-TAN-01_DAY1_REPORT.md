# WK-TAN-01 — Day 1 Report: Intelligence Quality Test Stabilization

## 1. Task Objective

Stabilize the `tests/intelligence_quality/` test suite in `bhiv-News-Ai` (`unified_tools_backend/`), addressing:

1. `tests/intelligence_quality/test_ingestion_and_normalization.py` — reported 15 setup errors (`_isolate_replay_store` fixture).
2. `tests/intelligence_quality/test_nlp_and_ner.py` — reported 2 spaCy-related failures (lines 93 and 104).

Acceptance criterion: `pytest tests/intelligence_quality/` passes with 100% success, zero skipped tests, and zero fixture/setup errors.

## 2. Initial Branch State and Baseline

- **Expected branch (task brief):** `tanishka/intelligence-validation-dec2026`
- **Actual current branch:** `tanishka/quantum-integration-gate-c` (HEAD `f94d6b3`) — kept unchanged per safety rules (no branch switch performed).
- **Pre-existing untracked files preserved:**
  - `bhiv-News-Ai-quantum-audit/` (git worktree for `audit/samachar-qcg-p0-fixes`)
  - `quantum_bridge_callers.txt`
  - `sprint2_tests_after_async.txt`
  - `sprint2_tests_after_jwt.txt`
  - `sprint2_tests_after_multipart.txt`
  - `sprint2_tests_after_pymongo.txt`
  - `sprint2_tests_after_setup.txt`
- **Python environment:** `.venv/Scripts/python.exe` — Python `3.12.10`, pytest `9.2.0`, spaCy `3.8.11` with `en_core_web_sm` installed.
- **Baseline execution (`tests/intelligence_quality/`):** `65 collected, 65 passed, 0 failed, 0 skipped, 0 errors, 1 warning (32.34s)`.
  - Note: Although all 65 tests passed on this machine and branch, baseline execution **did reproduce the real isolation bug**: `unified_tools_backend/output/replay_store.db` was written/updated during the run (`LastWriteTime` updated to `2026-12-28T11:45:49.3621442+05:30`).

## 3. Root Causes Identified

### A. Replay Store Environment Isolation (`_isolate_replay_store`)

In `unified_tools_backend/tests/intelligence_quality/test_ingestion_and_normalization.py`, the `autouse=True` fixture `_isolate_replay_store` attempted to redirect `ReplayStore` by patching non-existent class attributes `_STORAGE_PATH` and `_FILE_PATH` (with `raising=False`).

`unified_tools_backend/runtime/replay_store.py` does not use `_STORAGE_PATH` or `_FILE_PATH`. It resolves storage via environment variables:
- `REPLAY_STORE_PATH` (JSON-file store when set)
- `SAMACHAR_REPLAY_DB_PATH` (explicit SQLite DB path)
- `OUTPUT_STORAGE_ROOT` (default parent directory for `replay_store.db`)

It also caches loaded state in class attributes `ReplayStore._records` and `ReplayStore._loaded_path`. As a result, all 15 tests in `test_ingestion_and_normalization.py` invoked `ReplayStore.clear()` against the real local database (`unified_tools_backend/output/replay_store.db`) instead of `tmp_path`, which causes setup errors whenever the local DB path is read-only/locked and risks mutating local/production replay state.

### B. spaCy Blank English Fallback & `pipe_names` Handling

In `HEAD` (`f94d6b3`), commit `92c64e3` had already updated `test_nlp_and_ner.py` lines 93, 104, and 200 from direct `.pipe_names` access to `getattr(..., "pipe_names", ())` (fixing the prior `AttributeError` when `spacy` was absent), and added `spacy.blank("en")` fallback in `EntityExtractor._load_nlp_model()`.

Remaining gaps identified:
1. `"ner" in getattr(nlp, "pipe_names", ())` raises `TypeError` if a stub/object exposes `pipe_names = None`.
2. `test_entity_extractor_preserves_genuine_textual_date_and_rejects_metadata_labels` did not assert empty `dates` in the no-NER branch.
3. No deterministic regression test directly covered the `spacy.blank("en")` fallback path (when `spacy.load(...)` raises `OSError`, `pipe_names == []`, `has_ner is False`, and empty entity output).

## 4. Files Modified

- `unified_tools_backend/tests/intelligence_quality/test_ingestion_and_normalization.py`
- `unified_tools_backend/analysis/entity_extractor.py`
- `unified_tools_backend/tests/intelligence_quality/test_nlp_and_ner.py`
- `docs/intelligence_validation/WK-TAN-01_DAY1_REPORT.md` (this report)

## 5. Technical Explanation of Each Fix

1. **`_isolate_replay_store` (`test_ingestion_and_normalization.py`):**
   - Removed ineffective monkeypatches of `_STORAGE_PATH` and `_FILE_PATH`.
   - Isolated `REPLAY_STORE_PATH`, `SAMACHAR_REPLAY_DB_PATH`, and `OUTPUT_STORAGE_ROOT` to `tmp_path` via `monkeypatch.setenv(...)`.
   - Isolated `ReplayStore._records` (`{}`) and `ReplayStore._loaded_path` (`None`) via `monkeypatch.setattr(...)`.
   - `monkeypatch` automatically restores all original environment variables and class-level cache attributes after teardown (`ReplayStore.clear()`).

2. **`EntityExtractor.__init__` (`entity_extractor.py`):**
   - Updated `self.has_ner` check to `"ner" in (getattr(self.nlp, "pipe_names", None) or ())` to safely handle missing, `None`, or empty `pipe_names` without changing trained-model behavior.

3. **`test_nlp_and_ner.py`:**
   - Updated `pipe_names` guards at lines 93, 104, and 200 to `(getattr(..., "pipe_names", None) or ())`.
   - Added explicit `else` assertion in `test_entity_extractor_preserves_genuine_textual_date_and_rejects_metadata_labels` confirming `out["validated_entities"]["dates"] == []` when no NER component exists.
   - Added `test_entity_extractor_spacy_blank_english_fallback` verifying `OSError` from `spacy.load` falls back to blank English (`pipe_names == []`, `has_ner is False`, empty extracted entity lists). Uses real `spacy.blank("en")` when spaCy is installed, and a lightweight stub if spaCy is absent so the test never skips.

## 6. Commands Executed

1. Baseline full suite:
   ```powershell
   Push-Location unified_tools_backend; ..\.venv\Scripts\pytest.exe tests/intelligence_quality/ -v; Pop-Location
   ```
2. Pre-test local DB snapshot:
   ```powershell
   Get-FileHash "unified_tools_backend/output/replay_store.db" -Algorithm SHA256
   (Get-Item "unified_tools_backend/output/replay_store.db").LastWriteTime.ToString("o")
   ```
3. Post-fix targeted test runs:
   ```powershell
   Push-Location unified_tools_backend; ..\.venv\Scripts\pytest.exe tests/intelligence_quality/test_ingestion_and_normalization.py -v; Pop-Location
   Push-Location unified_tools_backend; ..\.venv\Scripts\pytest.exe tests/intelligence_quality/test_nlp_and_ner.py -v; Pop-Location
   ```
4. Post-fix full suite:
   ```powershell
   Push-Location unified_tools_backend; ..\.venv\Scripts\pytest.exe tests/intelligence_quality/ -v; Pop-Location
   ```
5. Post-test local DB integrity check (same SHA256/LastWriteTime commands as step 2).
6. Blank-English fallback check on date test:
   ```powershell
   Push-Location unified_tools_backend; ..\.venv\Scripts\python.exe -c "import os, tempfile; from pathlib import Path; import spacy; spacy.load = lambda m: (_ for _ in ()).throw(OSError('no model')); from tests.intelligence_quality import conftest, test_nlp_and_ner as t; t.test_entity_extractor_preserves_genuine_textual_date_and_rejects_metadata_labels(); print('BLANK_EN_DATE_TEST_OK')"; Pop-Location
   ```

## 7. Test Results

| Run | Collected | Passed | Failed | Skipped | Errors | Warnings | Duration |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline `tests/intelligence_quality/` | 65 | 65 | 0 | 0 | 0 | 1 | 32.34s |
| Post-fix `test_ingestion_and_normalization.py` | 15 | 15 | 0 | 0 | 0 | 1 | 13.74s |
| Post-fix `test_nlp_and_ner.py` | 16 | 16 | 0 | 0 | 0 | 0 | 6.61s |
| Post-fix `tests/intelligence_quality/` (on `tanishka/quantum-integration-gate-c`) | 66 | 66 | 0 | 0 | 0 | 1 | 25.38s |
| Final verification `tests/intelligence_quality/` (on `tanishka/intelligence-validation-dec2026` @ `c8e5c58`) | 66 | 66 | 0 | 0 | 0 | 1 | 25.67s |

- **Relevant warning:** `PendingDeprecationWarning: Please use 'import python_multipart' instead.` from `starlette/formparsers.py:12` (third-party dependency warning; unrelated to test code). Also `PytestDeprecationWarning` from `pytest_asyncio` (`asyncio_default_fixture_loop_scope` unset).
- **Replay store DB isolation proof (`unified_tools_backend/output/replay_store.db`):**
  - Before post-fix runs: `SHA256=8A0093503BE1D1F38642C85C44875BDCE6B1726FD4843E45F1F0D75CEE8BE3B0`, `LastWriteTime=2026-12-28T11:45:49.3621442+05:30`
  - After all post-fix runs: **identical** SHA256 and `LastWriteTime`.
- **Blank-English fallback check:** `BLANK_EN_DATE_TEST_OK`.

## 8. Finalization & Notes

- **Branch transfer:** Changes were safely transferred (all target files were byte-for-byte identical across `f94d6b3`, `2625c29`, and `c8e5c58`) to `tanishka/intelligence-validation-dec2026`, fast-forwarded to `origin/tanishka/intelligence-validation-dec2026` (`c8e5c58`), and re-verified (`66 passed, 0 failed, 0 skipped, 0 errors, 1 warning`).
- **Note on `origin/main` divergence:** `tanishka/intelligence-validation-dec2026` (`c8e5c58`) is behind `origin/main` (`32a0871`) due to PR #18, PR #19, and subsequent TANTRA/VAJRA/infra commits; no rebase or merge of `origin/main` was performed as part of WK-TAN-01 Day 1.
- **Note on non-model CI environments:** When `en_core_web_sm`/`en_core_web_lg` are absent, live NER metric tests (`test_ner_evaluation_metrics_on_public_news`, `test_def_ner_02_live_spacy_acronyms`) skip cleanly rather than failing or fabricating metrics. In the repository's `.venv` (with `en_core_web_sm` installed), zero tests skip.

## 9. Acceptance Criteria Status

- `tests/intelligence_quality/test_ingestion_and_normalization.py` passes with 0 setup errors: **PASS (15/15)**
- Replay store env isolation verified (local `replay_store.db` untouched): **PASS**
- `tests/intelligence_quality/test_nlp_and_ner.py` passes with `spacy.blank("en")` fallback tested: **PASS (16/16)**
- Full `tests/intelligence_quality/` suite passes with 100% success, 0 skipped, 0 errors: **PASS (66/66)**
- Implementation report created at `docs/intelligence_validation/WK-TAN-01_DAY1_REPORT.md`: **PASS**
- No unrelated modifications, force-push, rebase, or destructive git actions: **PASS**
