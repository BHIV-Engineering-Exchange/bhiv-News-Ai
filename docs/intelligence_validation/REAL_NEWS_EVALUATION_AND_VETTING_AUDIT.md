# BHIV-SAM-AIML-03 — Real-World News Dataset Evaluation, Vetting Quality Audit & NER Acronym Closure

- **Task ID:** BHIV-SAM-AIML-03
- **Owner:** Tanishka Rajkiran Vinodiya
- **Reviewer:** Kanishk Singh (Platform/API)
- **Accountable Lead:** Ganesh
- **Date:** 2026-12-24
- **Branch:** `tanishka/intelligence-validation-dec2026` (base `90e8ee8`; note: AIML-02 commit `96f54b2` is on this branch and not yet merged into `origin/main` `daaecc1`; sandbox lacked `.git/FETCH_HEAD` write permission so no branch switch or fetch mutation was forced, and all pre-existing untracked files were preserved untouched).
- **Status:** **LOCAL** (uncommitted; verified with `pytest` and deterministic offline evaluators).

---

## 1. Deliverable A — Real-World News Evaluation Dataset (`n=30`)

- **Fixtures:** `unified_tools_backend/tests/intelligence_quality/real_news_benchmark/`
  - `real_news_articles.jsonl` (30 curated real public articles, `synthetic: false`, collected 2026-12-24 from HTTP 200 public RSS feeds + non-restricted public HTML)
  - `collection_manifest.json` (full feed log, restricted/CAPTCHA exclusion, duplicate exclusions, cleaning methodology)
  - `llm_vetting_benchmark.jsonl` (30 ground-truth rubrics for upcoming LLM-vetting integration)
  - `evaluate_real_news.py` (deterministic, offline evaluator — zero live network required)
- **Full JSON Output:** `docs/intelligence_validation/real_news_evaluation_results.json`

### Publisher & Category Coverage
- **Publishers:** The Hindu (`7`), The Indian Express (`6`), BBC News (`10`), BBC Sport (`1`), TechCrunch (`3`), The Guardian (`3`).
- **Categories (independently manually reviewed):** Politics (`5`), Business (`5`), Sports (`3`), Technology (`6`), Health (`3`), Environment (`3`), Education (`2`), World (`2`), Entertainment (`1`).
- **Collection Limitations (Honest Log):**
  - `1` article hit a restricted/CAPTCHA page and was excluded without bypass (recorded in `collection_manifest.json`: The Indian Express Parliament Winter Session Live Updates).
  - `2` cross-feed BBC duplicates were excluded (indices `32` and `50` duplicating `29` and `28`).
  - Publisher login/comment boilerplate lines (e.g., The Hindu subscription notice, BBC `, external` badges, TechCrunch newsletter prompt) were stripped during fixture curation with per-article stripped counts logged in `collection_manifest.json`.

### Measured Performance — Synthetic vs. Real Public News (`n=30`, Post-Fix)

| Metric | Synthetic AIML-02 (`n=25`) | Synthetic Post-Fix (`n=25`) | Real News Post-Fix (`n=30`) | Notes |
| --- | ---: | ---: | ---: | --- |
| `ClassificationEngine` accuracy | `1.0000` | `1.0000` | **`0.6667` (`20/30`)** | Major open-world gap |
| `ClassificationEngine` macro-F1 | `1.0000` | `1.0000` | **`0.6677`** | `Unclassified rate = 0.0` |
| `EntityExtractor` combined F1 | `0.7600` | **`0.8302`** | **`0.6512`** | Real `P=0.6417, R=0.6611` (`TP=197, FP=110, FN=101`) |
| `EntityExtractor` organizations F1 | `0.6000` | **`0.6667`** | **`0.5050`** | Real `P=0.4474, R=0.5795` (`TP=51, FP=63, FN=37`) |
| `EntityExtractor` locations F1 | `0.8571` | **`0.9333`** | **`0.8434`** | Real `P=0.8434, R=0.8434` (`TP=70, FP=13, FN=13`) |
| `EntityExtractor` names F1 | — | — | **`0.7089`** | Real `P=0.6588, R=0.7671` (`TP=56, FP=29, FN=17`) |
| `EntityExtractor` dates F1 | `1.0000` | **`1.0000`** | **`0.5063`** | Real `P=0.8000, R=0.3704` (`TP=20, FP=5, FN=34`) |
| Tracked acronyms recognized | — | — | **`20/25 (0.8000)`** | Up from `18/25 (0.7200)` after adding `NMC`/`FAA` |
| HTML noise / duplicate / malformed entities | — | — | **`0 / 0 / 0`** | Clean across all 30 real articles |
| `sankalp` sentiment polarity acc / macro-F1 | `0.8400` / `0.8312` | `0.8400` / `0.8312` | **`0.5000` / `0.5158`** | Tone acc `0.7000` (`macro_f1=0.5286`) |

### Per-Category `ClassificationEngine` Performance (Real News, `n=30`)

| Category | Support | TP | FP | FN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Business | 5 | 4 | 2 | 1 | `0.6667` | `0.8000` | `0.7273` |
| Crime | 0 | 0 | 1 | 0 | `0.0000` | `0.0000` | `0.0000` |
| Education | 2 | 2 | 1 | 0 | `0.6667` | `1.0000` | `0.8000` |
| Entertainment | 1 | 1 | 0 | 0 | `1.0000` | `1.0000` | `1.0000` |
| Environment | 3 | 0 | 0 | 3 | `0.0000` | `0.0000` | `0.0000` |
| Health | 3 | 2 | 0 | 1 | `1.0000` | `0.6667` | `0.8000` |
| Politics | 5 | 4 | 4 | 1 | `0.5000` | `0.8000` | `0.6154` |
| Sports | 3 | 3 | 0 | 0 | `1.0000` | `1.0000` | `1.0000` |
| Technology | 6 | 3 | 0 | 3 | `1.0000` | `0.5000` | `0.6667` |
| World | 2 | 1 | 2 | 1 | `0.3333` | `0.5000` | `0.4000` |

**Root causes of the 10 classification mismatches:** Single generic keywords (`delhi`, `president`, `government`, `governor`, `company`, `university`) win at `confidence=0.55`, and `DOMAIN_RULES` lacks weather/science/tech vocabulary (`fog`, `storm`, `blizzard`, `chip`, `semiconductor`, `robotaxi`, `satellite`, `geologists`). `ClassificationEngine` was intentionally NOT overfit to this benchmark.

---

## 2. Deliverable B — DEF-NER-02 Closure (`unified_tools_backend/analysis/entity_extractor.py`)

- **Problem:** Line 118 (`if len(value) <= 3 and value.isupper(): continue`) indiscriminately dropped short uppercase organizations (`RBI`, `ICC`, `UN`, `EU`, `IMF`, `WHO`, `PTI`, `NDA`, `NMC`, `FAA`) while letting noisy longer uppercase tokens (`URGENT`) pass.
- **Fix (bounded, label-aware):**
  - Added `ALLOWED_ORG_ACRONYMS`, `ALLOWED_GPE_ACRONYMS`, `REJECTED_UPPERCASE_NOISE`, `_is_allowed_short_acronym(value, label)`, and `self.has_ner`.
  - Requires `ORG` / `GPE` spaCy label match for short uppercase tokens (`<= 3` chars).
  - Explicitly rejects arbitrary uppercase tokens (`XYZ`, `ABC`, `FOO`, `BAR`) and news chrome/noise (`BREAKING`, `URGENT`, `LIVE`, etc.).
  - Preserves graceful degradation when `spacy` or trained NER models are unavailable (`has_ner=False`, empty lists, no crash).
- **Remaining spaCy `en_core_web_sm` limitations (documented honestly):**
  - `REAL-004`: `('BSE Sensex', 'ORG')` merged with index name.
  - `REAL-006`: `('the ICC Code of Conduct', 'LAW')` merged with document title.
  - `REAL-007`: `('BCCI\n\nSkipper Smriti Mandhana', 'ORG')` spanned a double newline and was dropped by the multiline filter.
  - `REAL-004`: `NSE` and `FOMC` not tagged by `en_core_web_sm`.
- **Regression tests added:** `unified_tools_backend/tests/intelligence_quality/test_nlp_and_ner.py` (covers `RBI`, `BCCI`, `ICC`, `UN`, `EU`, `IMF` stubbed + live `en_core_web_sm`, arbitrary uppercase & wrong-label rejection, mixed-case orgs & deduplication, and `spacy=None` graceful fallback).

---

## 3. Deliverable C — VettingService Audit & Bounded Fixes (`unified_tools_backend/main.py`)

### Audit Findings (Pre-Fix Runtime Behavior)
1. **Duplicate `analyze_source_credibility`:**
   - First definition (line `3815`): **dead code** (shadowed at class definition time); returned key `"level"`, included `apnews.com`, `economist.com`, `bloomberg.com`, and a `questionable` list.
   - Second definition (line `4410`): **active at runtime**; returned key `"credibility"`, dropped those domains, promoted `cnn.com`/`abcnews.go.com`/`cbsnews.com` to `HIGH` and `foxnews.com`/`huffpost.com` to `MEDIUM`, and used unsafe substring matching (`"reuters.com" in domain`).
2. **Duplicate `detect_bias_and_sentiment`:**
   - First definition (line `4360`): **dead code** (shadowed at class definition time); used `"emotional"`/`"neutral"` buckets and returned `"neutral" | "biased"`.
   - Second definition (line `4779`): **active at runtime**; used substring matching (`"liberal"` inside `"illiberal"`) and **hardcoded `"sentiment": "neutral"` for 100% (`30/30`) of inputs**.
3. **Additional duplicate noted (out of scoped edits, documented only):** `enhanced_rule_based_analysis` had a shadowed duplicate at line `3929` overridden by line `4504`, plus unreachable lines `4648–4728` after `return result`.
4. **Severe domain coverage gaps:** On the 30 real articles, **`27/30 (90.0%)`** returned `UNKNOWN` (`score=55`) — `bbc.co.uk`, `thehindu.com`, `indianexpress.com`, and `techcrunch.com` were all missing; only `theguardian.com` (`3/30`) matched.
5. **Misleading offline `cross_verify_claims`:** When `SERPER_API_KEY` was unset and Google News RSS failed, `search_claim_verification` returned `confidence=50, provider="none"`, and `cross_verify_claims` classified `50.0 > 45` as **`"verification_status": "MIXED"`** instead of `"UNAVAILABLE"`.
6. **`assess_news_quality` bug:** Straight ASCII double quotes were triple-counted (`content.count('"') + content.count('"') + content.count('"')`).

### Bounded Fixes Applied & Before/After Verification

| Area | Before | After |
| --- | --- | --- |
| Duplicate audited methods (`VettingService`) | `2` `analyze_source_credibility`, `2` `detect_bias_and_sentiment` | **`1` each** (dead shadowed definitions removed; enforced by AST test) |
| Real-news source credibility (`n=30`) | `{'UNKNOWN': 27, 'HIGH': 3}`, mean **`58.5`** | **`{'HIGH': 27, 'MEDIUM': 3}`, mean `88.5`** (post-merge w/ `608b6fc`: `bbc.co.uk`, `thehindu.com`, `indianexpress.com`, `techcrunch.com`=`75`, scheme-less URLs, `_domain_matches` suffix safety) |
| `detect_bias_and_sentiment` (`n=30`) | `sentiments: {'neutral': 30}` (hardcoded) + substring matching | **`sentiments: {'neutral': 17, 'positive': 5, 'negative': 8}`**, bias `{'NEUTRAL': 19, 'LOW': 10, 'MODERATE': 1}` + word-boundary regex + `INSUFFICIENT_TEXT` empty guard |
| Offline `cross_verify_claims` | `status="MIXED"`, `score=50.0` | **`status="UNAVAILABLE"`**, `score=50`, `verified_claims=0` (preserves upstream `_reason_claims_with_llm` when providers respond) |
| `assess_news_quality` quote count | Triple-counted ASCII `"` | Counts `"`, `\u201c`, `\u201d` once each (mean `82.57 → 84.07` due to curly-quoted articles) |
| `analyze_news_authenticity` mean score | `71.02` | `78.25` (post-merge; `PYTEST_CURRENT_TEST` skip behavior documented) |

### Remaining Vetting Calibration & Heuristic Limitations
- Domain allowlists remain static tiers (`90`/`70`/`55`) and require periodic editorial governance.
- Word-list bias heuristics still conflate political *topic* words (`inequality`, `free market`, `traditional`) with editorial *bias*, and do not model negation, sarcasm, or attributed quotes (`REAL-030`).
- `assess_news_quality` still treats bare `'number'` in titles as a clickbait indicator.
- `cross_verify_claims` cannot verify factual truth offline; Google News RSS corroboration only measures headline overlap across outlets, not truth.
- The 30-item `llm_vetting_benchmark.jsonl` provides independent rubrics to validate the upcoming LLM-vetting integration against these exact failure modes.

---

## 4. Minimal CI Hardening & Verification

- Guarded optional top-level imports and `.pipe_names` access in `tests/intelligence_quality/`:
  - `test_nlp_and_ner.py`: fixed 2 unsafe `nis.extractor.nlp.pipe_names` checks (lines `93`, `104`) to `getattr(nis.extractor.nlp, "pipe_names", ())` after minimal-CI testing caught `AttributeError: 'function' object has no attribute 'pipe_names'` when `spacy` is absent.
  - `evaluate_real_news.py`: updated `has_spacy_ner` to `getattr(nis.extractor.nlp, "pipe_names", ())`.
  - `test_ingestion_and_normalization.py`: `bs4` and `DocumentPdfAdapter` (`pypdf`) degrade cleanly via `try/except ImportError`.
  - `test_pdf_bounded_extraction.py`: `pytest.importorskip("pypdf")` skips cleanly if `pypdf` is absent.
  - `test_vetting_and_real_news.py`: `fastapi` and `pypdf` guarded via `pytest.importorskip` inside runtime helper; AST, dataset integrity, and offline pipeline tests run with zero optional backend deps.
- **Verification commands & results (`LOCAL`):**
  - **Normal environment** (`python -m pytest tests/intelligence_quality/ -v`, from `unified_tools_backend/`): **`65 passed, 1 warning` (`28.54s`)**.
  - **Minimal environment (no `spacy`, `en_core_web_sm`, `en_core_web_lg`, via `MetaPathFinder` import blocker):**
    - Before `pipe_names` fix: `2 failed, 62 passed, 1 skipped, 1 warning` (`13.62s`).
    - After `pipe_names` fix: **`63 passed, 2 skipped, 1 warning` (`10.26s`)** (live spaCy NER tests skipped cleanly).
  - **Ultra-minimal environment (no `spacy`, `en_core_web_sm`, `en_core_web_lg`, `bs4`, `pypdf`):** **`47 passed, 15 skipped, 1 warning` (`4.93s`)**.
  - **Earlier combined run (`tests/intelligence_quality/` + `tests/test_news_analysis_pipeline.py`):** **`69 passed, 0 failed, 4 warnings` (`29.41s`)**.
  - `.\.venv\Scripts\python.exe unified_tools_backend\tests\intelligence_quality\real_news_benchmark\evaluate_real_news.py docs\intelligence_validation\real_news_evaluation_results.json` → exit `0`.
  - `.\.venv\Scripts\python.exe docs\intelligence_validation\run_evaluation.py` → exit `0` (`Entity F1: 0.7600 → 0.8302`).
