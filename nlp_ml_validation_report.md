# NLP/ML Validation Report — Sprint 2

**Owner:** Tanishka Rajkiran Vinodiya  
**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`  
**Branch:** `tanishka/samachar-validation`  
**Reviewed commit:** `b0933a1`  
**Status:** Code-level review completed; no ground-truth evaluation or model accuracy measurement completed.

## 1. Components reviewed

- `unified_tools_backend/analysis/entity_extractor.py`
- `unified_tools_backend/analysis/classification_engine.py`
- `unified_tools_backend/analysis/news_intelligence_service.py`

## 2. Entity extraction

The extractor attempts to load spaCy models in this order:
1. `en_core_web_lg`
2. `en_core_web_sm`
3. `spacy.blank("en")` fallback

The reviewed extraction path handles names, organizations, locations and dates using spaCy entity labels plus additional heuristics and filtering.

### Validation observations
- The fallback to a blank English pipeline is a major quality dependency: without a trained NER model, standard spaCy named-entity extraction is not available from the blank pipeline alone.
- The code contains a skill keyword list and email/phone patterns, but the reviewed return path does not expose those fields as part of the final result. Treat them as unsupported output until verified.
- Entity filtering includes checks for malformed/control-character fragments and selected technology/noise terms.
- No manually labeled entity dataset or precision/recall measurement was provided.

## 3. News classification

The reviewed `ClassificationEngine` uses manually configured domain keyword rules, including Politics, Business, Sports, Technology, Health, Education, Entertainment, Crime, World and Environment.

- It counts matching terms.
- Multiword terms receive a higher weight than single-word terms in the reviewed implementation.
- It chooses the highest-scoring category.
- It returns `Unclassified` when no category matches.
- A secondary category may be selected from the next-ranked category even when its score is zero.
- Confidence is assigned using fixed score buckets.

**Interpretation:** This file demonstrates rule-based classification, not a trained ML classifier. The confidence bucket should not be described as a calibrated probability or measured model confidence without additional evidence.

## 4. News intelligence sequence

The reviewed service runs:
1. Entity extraction
2. Entity validation
3. Classification
4. Evidence generation
5. Confidence calculation
6. Processing trace construction

Its output includes validated entity groups, classification, evidence, confidence, processing trace and rejected entities.

## 5. What has not been evaluated

- Accuracy, precision, recall or F1.
- Entity extraction quality against labeled articles.
- Classification confusion matrix or category-wise performance.
- Calibration of confidence scores.
- Robustness across languages, publishers, short headlines, long articles and noisy OCR.
- Whether a trained spaCy model is installed in the target runtime.
- Whether downstream evidence/confidence logic is semantically correct.

No accuracy figure should be reported from the available evidence.

## 6. Recommended manual evaluation

Create a small reviewed set of at least 30–50 representative articles, with expected:
- People, organizations, locations and dates.
- Primary category.
- Polarity and tone, if those outputs are part of the selected runtime path.

For each item, compare expected and actual output. Record false positives, false negatives, missing entities and category mismatches. Keep rule-based classification metrics separate from any actual ML model metrics.

## 7. Result

The code review confirms a rule-based domain classifier and a spaCy-dependent entity extractor with a blank-model fallback. **NLP/ML quality is not yet validated** because there is no labeled ground truth, no runtime model-state evidence and no measured performance report.
