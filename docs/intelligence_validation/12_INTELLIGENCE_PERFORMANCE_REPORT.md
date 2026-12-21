# 12 — Intelligence Performance Report

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Timestamp:** `2026-12-19T09:27:22Z`
- **Environment:** Python `3.12.10`, `Windows-11-10.0.26300-SP0`, local single-process CPU (`.venv`).

## 1. Measured In-Process Latencies (`n=25` `public_news` cases)

| Component | Mean Latency (ms) | Max Latency (ms) | Caveat |
| --- | ---: | ---: | --- |
| `NewsIntelligenceService.process()` (end-to-end text) | `1.862` | `8.695` | Uses `spacy.blank("en")` (`has_ner=False`); real `en_core_web_lg` NER will be substantially slower |
| `sankalp_sentiment.analyze()` | `0.012` | — | Pure substring keyword lookup |
| `sankalp_summarizer.summarize_short()` | `0.013` | — | Extractive fallback only (no network/LLM call) |
| `intelligence_query/test_query_contract.py` (3 tests) | `410 ms` total | — | Pytest startup + JSON fixture reads |
| Non-`pypdf` backend unit test subset (33 tests) | `9,470 ms` total | — | Local disk I/O + imports |

## 2. Memory & Scaling Notes

- `DocumentDocxAdapter` enforces an **8 MiB** expanded ZIP limit + `BoundedText()` (verified in code).
- `DocumentPdfAdapter.extract()` and `extract_from_path()` stream via `BoundedText()` (**DEF-ING-05 FIXED**: `extract_from_path()` in `942c917`, `extract()` in `8d640bc`, inter-page separator hardened 21 Dec 2026 to avoid spurious `DocumentLimitExceeded` at exact `1 MiB` boundary; regression-tested in `unified_tools_backend/tests/intelligence_quality/test_pdf_bounded_extraction.py`).
- `ReplayStore` and `OutputStore` are local-disk JSON/file-backed on `origin/main` (single-host durability only; not distributed).
- `latency_ms` does **not** include network latency, database writes, external LLM summarization, Vision Runtime inference, or QCG execution because those dependencies are unconfigured/blocked locally.
- `NewsIntelligenceService.process()` with real `en_core_web_sm==3.8.0` (`has_ner=True`, `n=25`):
  - AIML-01 (`2026-12-19`): **`11.904 ms` mean, `21.196 ms` max** (vs `1.862 ms` blank fallback).
  - AIML-02 (`2026-12-21`, post-backfill removal & `MAL-003` check): **`10.656 ms` mean, `19.934 ms` max** (`sentiment_mean=0.193 ms`, `summarizer_mean=0.020 ms`, LOCAL).
- Production throughput / load / concurrency SLOs (`100 → 500 → 1,000+` ramp) remain **BLOCKED / UNVERIFIED** pending staging provisioning (Owner: Ganesh Vishwakarma).
