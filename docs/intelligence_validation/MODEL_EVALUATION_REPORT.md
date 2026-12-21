# MODEL_EVALUATION_REPORT.md — Reproducible Evaluation Results

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Timestamp:** `2026-12-19T09:27:22Z`
- **Command:** `.\.venv\Scripts\python.exe docs\intelligence_validation\run_evaluation.py`
- **Dataset:** `docs/intelligence_validation/evaluation_dataset.jsonl` (`n=100` synthetic cases)
- **Full JSON:** `docs/intelligence_validation/evaluation_results.json`

## Summary Metrics

| Component | Sample Size | Accuracy | Macro F1 | Precision | Recall | Mean Latency | Type / Caveat |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `ClassificationEngine` | 25 | `1.0000` | `1.0000` | `1.0000` (all classes) | `1.0000` (all classes) | `1.862 ms` (full NIS) | **Rule-based**; controlled handcrafted English benchmark covering `DOMAIN_RULES` (not open-world ML) |
| `samachar_api.pick_category` | 0 | `null` | `null` | `null` | `null` | — | **BLOCKED** (`ModuleNotFoundError: No module named 'langdetect'`) |
| `sentiment.analyze` (polarity) | 25 | `0.8400` | `0.8419` | neg `0.8333`, neu `0.8333`, pos `0.8571` | neg `0.7143`, neu `0.8333`, pos `1.0000` | `0.012 ms` | Keyword substring matching (`w in t`) |
| `sentiment.analyze` (tone) | 25 | `0.9600` | `0.9589` | post-fix word-boundary regex (pre-fix was `0.9629`) | — | `0.012 ms` | Keyword word-boundary matching |
| `EntityExtractor` (all entities) | 25 | — | — | `0.0400` (`TP=1, FP=24`) | `0.0357` (`FN=27`) | `1.862 ms` (full NIS) | **F1 = `0.0377`**; loaded `spacy.blank("en")` (`has_ner=False`) |
| `EntityExtractor` (locations) | 25 | — | — | `null` (`TP=0, FP=0`) | `0.0000` (`FN=15`) | — | Undefined precision (`0` predicted) |
| `EntityExtractor` (organizations) | 25 | — | — | `null` (`TP=0, FP=0`) | `0.0000` (`FN=12`) | — | Undefined precision (`0` predicted) |
| `EntityExtractor` (dates) | 25 | — | — | `0.0400` (`TP=1, FP=24`) | `1.0000` (`FN=0`) | — | F1 = `0.0769`; NIS injects `publication_date` metadata even when text has no date |
| `summarizer.summarize_short` | 25 | — | — | — | — | `0.013 ms` | Lexical faithfulness `1.0000` (extractive fallback only — copies first 2 sentences verbatim) |

## Key Misclassifications & Root Causes

1. **`PUB-011` (`sentiment.py`):** `"Hyderabad"` matched substring `"bad"` → predicted `negative` instead of `neutral`.
2. **`PUB-014` (`sentiment.py`):** `"enterprise"` matched substring `"rise"` → predicted `positive` / `joyful` instead of `neutral` / `calm`.
3. **`PUB-008` (`sentiment.py`):** Crime headline (`arrest`, `fraud`, `illegal`, `crime`, `scam`, `violence`) predicted `neutral` (missing from `NEG`).
4. **All `PUB-*` locations/orgs:** `0/15` locations and `0/12` organizations extracted because `.venv` lacks `en_core_web_lg` / `en_core_web_sm`.
5. **Multilingual (`ML-001`–`ML-010`):** `7/10` fell to `Unclassified`; `0/10` entities extracted.

## Recorded Pytest Baselines (Commit `31382ba`)

- `intelligence_query/test_query_contract.py`: **3 passed** (`0.41s`).
- `test_truth_intelligence.py`: **1/7 reported PASS** (exit 1) — **false failure**: Phases 1–6 print `✓ Complete` and pass checks, but return `None` instead of `True`.
- `unified_tools_backend/tests` (full suite): **14 collection errors** (`ModuleNotFoundError: No module named 'pypdf'` via `main.py:42`).
- Non-`pypdf` backend subset (12 test files): **28 passed, 4 failed, 1 skipped, 1 warning** (`9.47s`). Failures: 2 import `main` (`pypdf`), 2 require `VISION_RUNTIME_URL`.

## Post-Fix Re-Evaluation Summary (Uncommitted Bounded Fixes + Installed Venv Dependencies)

- **Packages installed into `.venv`:** `pypdf==5.4.0`, `python-docx==1.2.0`, `langdetect==1.0.9`, `cryptography==51.0.1`, `en_core_web_sm==3.8.0`.
- **Security / Guptachar / Quantum / Governance / HTTP Contract / Persistence pytest (8 files, synthetic `JWT_SECRET`):** **`89 passed, 0 failed` (`22.19s`)**, including live FastAPI `TestClient` regression `test_patched_live_feed_and_quantum_bridge_block_restricted_records` covering **DEF-SEC-01**, **DEF-SEC-02**, and **DEF-SEC-04**.
- **`test_api.py` (synthetic `JWT_SECRET`):** **`16 passed, 0 failed` (`8.17s`)**.
- **`test_output_store.py` (with `pypdf`):** passed (previous 2 import failures resolved).
- **`test_truth_intelligence.py`:** `1/7 passed` (exit `1`) → **`7/7 passed` (exit `0`)**.
- **`intelligence_query/test_query_contract.py`:** `3 passed` → **`4 passed in 0.34s`** (`tz_bug=False`).
- **Real NER (`en_core_web_sm==3.8.0`, `has_ner=True`, `n=25`):**
  - Locations: **`P=0.9231, R=0.8000, F1=0.8571`** (`TP=12, FP=1, FN=3`)
  - Organizations: **`P=0.7500, R=0.5000, F1=0.6000`** (`TP=6, FP=2, FN=6`)
  - Dates: `P=0.0400, R=1.0000, F1=0.0769` (`TP=1, FP=24, FN=0`, metadata backfill)
  - All combined: **`P=0.4130, R=0.6786, F1=0.5135`** (mean latency **`11.904 ms`**, max `21.196 ms`)
- **`api/samachar_api.py`:** Unblocked (`langdetect` installed). **Positive smoke PASS, empty negative PASS**, new bug caught: `summary_short` duplicates the first sentence (`title + ". " + summary_src` at `samachar_api.py:44`). `pick_category` returned lowercase (`technology`, `general`, etc.), causing schema/case mismatch (`acc=0.0`) against capitalized `ClassificationEngine` labels.
- **`ConflictDetector` (`CON-001`–`CON-010`):** `5/10` → **`7/10` PASS** (`normal`/`drought` and `casualties: 5`/`50` now detected; `location`, `normal`/`above normal`, and cross-event `event_date` remain open).
- **`MAL-002` (`TextAdapter` whitespace-only TXT):** `8/10` → **`9/10` PASS**.
- **`MM-006` (PDF via `pypdf`):** Unblocked — invalid PDF bytes cleanly rejected (`PASS`). Multimodal now **`9 PASS, 1 BLOCKED (VISION_RUNTIME_URL), 0 FAIL`**.
- **`sentiment.py` word-boundary fix:** `Accuracy=0.8400`, `Macro F1=0.8312` (eliminated `"Hyderabad"`/`"bad"` and `"enterprise"`/`"rise"` substring false positives).
- **`summarizer.py` (`DEF-SEC-07`):** Replaced literal URL/key env-var names with `UNIGURU_URL` / `UNIGURU_API_KEY` (extractive fallback remains active when unset).

---

## BHIV-SAM-GUP-AIML-02 Re-Evaluation — 21 December 2026 (`50c52d1` + uncommitted local fixes, LOCAL)

- **CI Command:** `python -m pytest tests/intelligence_quality/ -v` (from `unified_tools_backend/`) → **`40 passed, 0 failed, 1 warning` (`13.06s`)**
- **Evaluation Script:** `.\.venv\Scripts\python.exe docs\intelligence_validation\run_evaluation.py` (`2026-12-21T10:09:49Z`)

| Metric | AIML-01 Baseline | AIML-02 Result | Status |
| --- | --- | --- | --- |
| `ClassificationEngine` (`n=25`) | `Acc=1.0000, Macro F1=1.0000` | `Acc=1.0000, Macro F1=1.0000` | LOCAL (rule-based) |
| `sentiment.analyze` polarity (`n=25`) | `Acc=0.8400, Macro F1=0.8312` | `Acc=0.8400, Macro F1=0.8312` | LOCAL (word-boundary regex) |
| `sentiment.analyze` tone (`n=25`) | `Acc=0.9600, Macro F1=0.9589` | `Acc=0.9600, Macro F1=0.9589` | LOCAL |
| `EntityExtractor` Locations (`n=25`, `en_core_web_sm`) | `P=0.9231, R=0.8000, F1=0.8571` | `P=0.9231, R=0.8000, F1=0.8571` | LOCAL |
| `EntityExtractor` Organizations (`n=25`) | `P=0.7500, R=0.5000, F1=0.6000` | `P=0.7500, R=0.5000, F1=0.6000` | LOCAL (`DEF-NER-02/03` open) |
| `EntityExtractor` **Dates** (`n=25`) | `P=0.0400, R=1.0000, F1=0.0769` (`TP=1, FP=24, FN=0`) | **`P=1.0000, R=1.0000, F1=1.0000` (`TP=1, FP=0, FN=0`)** | **FIXED** (backfill removed + year filter bug fixed) |
| `EntityExtractor` **All combined** (`n=25`) | `P=0.4130, R=0.6786, F1=0.5135` (`TP=19, FP=27, FN=9`) | **`P=0.8636, R=0.6786, F1=0.7600` (`TP=19, FP=3, FN=9`)** | **IMPROVED** |
| Malformed (`MAL-001`–`MAL-010`) | `9/10 PASS` (`MAL-003` open) | **`10/10 PASS`** | **FIXED** (`MAL-003`) |
| Conflicting (`CON-001`–`CON-010`) | `7/10 PASS` (`CON-005/007/008` open) | **`10/10 PASS`** | **FIXED** (`CON-005/007/008`) |
| Guptachar boundary (`RES-001`–`RES-015`) | `15/15 PASS` | **`15/15 PASS`** | LOCAL |
| Duplicates (`DUP-001`–`DUP-010`) | `6/10` raw · `9/10` canonical | `6/10` raw · **`9/10` canonical** (`DUP-003` RFC 3986) | LOCAL |
| Multimodal / Docs / Geo (`MM-001`–`MM-010`) | `9 PASS, 1 BLOCKED, 0 FAIL` | **`9 PASS, 1 BLOCKED` (`MM-010` `VISION_RUNTIME_URL`)** | LOCAL / BLOCKED |
| Search / Retrieval (`RET-001`–`RET-010`) | `10/10`, `P@5=1.0, R@5=1.0, tz_bug=False` | **`10/10`, `P@5=1.0, R@5=1.0, tz_bug=False`** | LOCAL |
| `DEF-ING-05` PDF bounded extraction | Open in baseline doc | **FIXED & VERIFIED** (`BoundedText()` + exact 1 MiB test) | LOCAL |
| `NewsIntelligenceService` latency (`n=25`) | `11.904 ms` mean, `21.196 ms` max | **`10.656 ms` mean, `19.934 ms` max** | LOCAL |
