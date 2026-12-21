# 06 — Entity & Event Extraction Report

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Dataset:** `PUB-001` – `PUB-025` (`n=25`)

## 1. Runtime Model State

- **File:** `unified_tools_backend/analysis/entity_extractor.py` (`EntityExtractor._load_nlp_model`, lines 41–47)
- Attempts `en_core_web_lg` → `en_core_web_sm` → `spacy.blank("en")` silently.
- **Actual loaded runtime in `.venv`:** `model_name="pipeline"`, `lang="en"`, `pipe_names=[]`, **`has_ner=False`**.

## 2. Measured Entity Performance (`n=25`)

| Entity Type | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Locations | 0 | 0 | 15 | `null` (undefined) | `0.0000` | `null` |
| Organizations | 0 | 0 | 12 | `null` (undefined) | `0.0000` | `null` |
| Dates | 1 | 24 | 0 | `0.0400` | `1.0000` | `0.0769` |
| **All combined** | **1** | **24** | **27** | **`0.0400`** | **`0.0357`** | **`0.0377`** |

### Re-Measurement After Installing `en_core_web_sm==3.8.0` (`has_ner=True`, `n=25`)

| Entity Type | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Locations | 12 | 1 | 3 | `0.9231` | `0.8000` | **`0.8571`** |
| Organizations | 6 | 2 | 6 | `0.7500` | `0.5000` | **`0.6000`** |
| Dates | 1 | 24 | 0 | `0.0400` | `1.0000` | `0.0769` |
| **All combined** | **19** | **27** | **9** | **`0.4130`** | **`0.6786`** | **`0.5135`** |

*Note:* Remaining `Organizations` misses (`FN=6`) align with `DEF-NER-02` (dropping uppercase acronyms `len <= 3` like `RBI`, `BCCI`, `ICC`, `IPL`) and `DEF-NER-03` (dropping camelCase like `OpenAI`).

*Note on Dates:* `NewsIntelligenceService.process()` (`news_intelligence_service.py:131-132`) injects `clean_publication_date` metadata into `validated_entities["dates"]` whenever no dates were extracted from text, which accounts for the 24 FPs against text-only expected dates.

## 3. Code-Level Defects in `EntityExtractor`

- **DEF-NER-01 (P0/P1):** Silent fallback to `spacy.blank("en")` with no warning, error, or telemetry flag indicating NER is disabled.
- **DEF-NER-02 (P1):** Line 113 drops all uppercase tokens with `len <= 3` — suppresses critical intelligence acronyms (`RBI`, `UN`, `WHO`, `IMD`, `BJP`, `ICC`, `IPL`, `USA`, `AI`).
- **DEF-NER-03 (P2):** Lines 100 and 119 duplicate `re.search(r"[a-z][A-Z]", value)` to reject OCR merges, which also drops valid camelCase names/orgs (`OpenAI`, `YouTube`, `McKinsey`).
- **DEF-NER-04 (P2):** Resume-specific heuristics (`_extract_resume_name`, `SKILLS`, `EMAIL_PATTERN`, `PHONE_PATTERN`) coexist inside the news entity extractor; skills/email/phone are not exposed in the return schema.

## 4. Event Extraction & Matching

- **File:** `truth_intelligence/event_matcher.py` + `unified_tools_backend/event_id_generator.py`
- Deterministic rule-based matching using time proximity and location/entity overlap (no learned event extraction model).
- In `test_truth_intelligence.py` Phase 3, 3 synthetic monsoon events grouped into 1 cluster (`match_score=0.515`, reasons `['time_proximity', 'location_match']`).

---

## 5. Dated Closure Update — 21 December 2026 (`BHIV-SAM-GUP-AIML-02`, Date-Backfill Removal)

> Preserves all 19 December 2026 baselines above unchanged.

### Root Causes Fixed
1. **Metadata injection & backfill (`unified_tools_backend/analysis/news_intelligence_service.py`):** Removed `Published:\n{clean_publication_date}` from the NER/classification `document` text and removed the `if not result.get("dates") and clean_publication_date: result["dates"] = [clean_publication_date]` backfill. Publication metadata is now preserved separately under `result["metadata"] = {"source": ..., "publication_date": ...}`.
2. **Hidden year-drop bug exposed once backfill was removed (`unified_tools_backend/analysis/entity_extractor.py:121`):** The noise filter `if re.search(r"\d{3,}", value): continue` ran before `elif entity.label_ == "DATE":`, silently dropping every genuine `DATE` entity containing a 4-digit year (including `PUB-001`'s `"December 12, 2026"`). Scoped the filter to `entity.label_ != "DATE"` so genuine dates pass through `_looks_like_phone()` and `_is_valid_date()`.
3. **Overly broad label regexes (`unified_tools_backend/analysis/entity_extractor.py`):** Removed `r"\bPublished\s*[:\-]?\s*.*"` and `r"\bUpdated\s*[:\-]?\s*.*"` from `_is_valid_date()` so metadata labels without real dates are rejected.

### Before vs. After Re-Evaluation (`en_core_web_sm==3.8.0`, `n=25` synthetic, LOCAL)

| Entity Type | AIML-01 (TP/FP/FN) | AIML-01 F1 | AIML-02 (TP/FP/FN) | AIML-02 Precision | AIML-02 Recall | AIML-02 F1 |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| Locations | `12 / 1 / 3` | `0.8571` | `12 / 1 / 3` | `0.9231` | `0.8000` | **`0.8571`** |
| Organizations | `6 / 2 / 6` | `0.6000` | `6 / 2 / 6` | `0.7500` | `0.5000` | **`0.6000`** |
| Dates | `1 / 24 / 0` | `0.0769` | **`1 / 0 / 0`** | **`1.0000`** | **`1.0000`** | **`1.0000`** |
| **All combined** | `19 / 27 / 9` | `0.5135` | **`19 / 3 / 9`** | **`0.8636`** | **`0.6786`** | **`0.7600`** |

- **Status:** **LOCAL** (verified in `docs/intelligence_validation/evaluation_results.json` and `unified_tools_backend/tests/intelligence_quality/test_nlp_and_ner.py`).
- **Remaining open policy items:** `DEF-NER-01` (silent blank fallback warning), `DEF-NER-02` (dropping acronyms `len <= 3` like `RBI`, `BCCI`, `ICC`, `IPL`), `DEF-NER-03` (camelCase filter dropping `OpenAI`), `DEF-NER-04` (resume heuristics inside news extractor).
