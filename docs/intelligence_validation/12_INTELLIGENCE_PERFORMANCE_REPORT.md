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
- `DocumentPdfAdapter.extract()` (`document_pdf_adapter.py:29-33`) concatenates `text += extracted + "\n"` in RAM rather than streaming via `BoundedText()` (**DEF-ING-05**).
- `ReplayStore` and `OutputStore` are local-disk JSON/file-backed on `origin/main` (single-host durability only; not distributed).
- `latency_ms` does **not** include network latency, database writes, external LLM summarization, Vision Runtime inference, or QCG execution because those dependencies are unconfigured/blocked locally.
- `NewsIntelligenceService.process()` with real `en_core_web_sm==3.8.0` (`has_ner=True`, `n=25`): **`11.904 ms` mean, `21.196 ms` max** (vs `1.862 ms` blank fallback).
- Production throughput / load / concurrency SLOs remain **UNVERIFIED**.
