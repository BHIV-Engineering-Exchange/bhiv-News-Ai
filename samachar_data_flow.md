# Samachar Data Flow — Sprint 2 Validation

**Owner:** Tanishka Rajkiran Vinodiya
**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`
**Branch:** `tanishka/samachar-validation`
**Reviewed commit:** `b0933a1`
**Status:** Preliminary source review; end-to-end wiring is not yet proven.

## 1. Scope and evidence boundary

This report documents the code paths visible in the source-review excerpts. The repository contains multiple Samachar/news-intelligence/truth-ingestion paths. The excerpts do not establish that every path is wired into one single runtime workflow. Treat the paths below as distinct components until the runtime entry point and call graph are verified.

## 2. Identified paths

### A. Standalone Samachar text API
Source: `api/samachar_api.py`

1. Receives raw text through `POST /api/samachar/process`.
2. `process_text` derives a title from the first sentence and a summary input from the first two sentences.
3. Detects language and generates short/medium summaries.
4. Analyzes sentiment polarity and tone.
5. Assigns a category using title keyword matching.
6. Adds a UTC timestamp and random identifier.
7. Returns a structured response containing ID, title, summaries, category, language, polarity, tone and timestamp.

**Important boundary:** The reviewed `process_text` excerpt does not call `clean_text`, and its output does not include URL/source metadata. Do not assume this standalone API is the same as the unified backend endpoint.

### B. Unified backend news intelligence service
Source: `unified_tools_backend/analysis/news_intelligence_service.py`

1. Reads `title`, `content` and `publication_date` from scraped input.
2. Attempts to extract a publication date matching English month-name formats.
3. Removes possessive patterns and configured scraper-noise strings.
4. Calls entity extraction.
5. Validates extracted entities.
6. Classifies the document.
7. Generates evidence.
8. Calculates confidence.
9. Returns validated names, organizations, locations and dates; classification; evidence; confidence; processing trace; and rejected entities.

### C. Entity extraction
Source: `unified_tools_backend/analysis/entity_extractor.py`

- Attempts spaCy model loading in this order: `en_core_web_lg`, then `en_core_web_sm`.
- If neither is available, falls back to `spacy.blank("en")`.
- Normalizes line endings and removes control characters before NLP.
- Extracts supported named-entity labels when a trained model is available and applies additional heuristics/filters.
- The reviewed return path exposes names, organizations, locations and dates. Skills/email/phone helpers or detection logic should not be treated as delivered output unless confirmed in the complete return schema.

### D. Classification
Source: `unified_tools_backend/analysis/classification_engine.py`

- Uses configured domain keyword rules.
- Counts keyword matches and selects a primary category.
- Returns `Unclassified` if no category matches.
- The reviewed implementation assigns confidence from fixed score buckets. This is not evidence of a calibrated ML probability.

### E. Structured file ingestion
Source: `unified_tools_backend/ingestion/adapters/structured_adapter.py`

- Supports JSON and CSV based on explicit format or file extension.
- Rejects empty/invalid content and unsupported formats.
- Preserves parsed structured data and metadata.
- Produces a normalized text representation for downstream processing.
- The reviewed CSV path does not demonstrate full schema validation, duplicate-header checks or consistent-row-length validation.

### F. Truth/event ingestion
Source: `unified_tools_backend/ingestion_pipeline.py`

Actual order visible in the reviewed method:
1. Validate required `source_url`, `raw_content` and `registry_reference_id`.
2. Generate source hash.
3. Normalize location.
4. Default missing sources to a non-institutional source.
5. Classify truth level.
6. Generate deterministic event ID from source hash and registry reference.
7. Add current UTC ingestion timestamp.
8. Detect conflicts against in-memory processed events sharing the registry reference.
9. Build event record.
10. Validate event schema.
11. Return standardized event fields and update in-memory state/monitoring.

The docstring's phase ordering differs from the execution order: schema validation occurs after classification, ID generation and conflict detection in the reviewed implementation. The event ID may be deterministic while the full record is not byte-identical because its ingestion timestamp is generated at runtime.

## 3. What is not yet demonstrated

- A single end-to-end trace from a real source through scraping, preprocessing, NLP, event creation, persistence and API/dashboard display.
- Whether the standalone API and unified backend are connected in production.
- Which pipeline is the authoritative Samachar path.
- Whether a quantum service is invoked by any of these paths, or whether a complete production workflow succeeds with quantum disabled.
- Persistent storage/retrieval behavior for the reviewed truth-ingestion class; its processed-event collection is in memory.

## 4. Next verification actions

1. Identify the actual application startup command and route used by the deployed Samachar flow.
2. Trace one real input through the exact runtime entry point and record each intermediate output.
3. Confirm which service owns the final output schema.
4. Run the same workflow with quantum-related services disabled/unavailable and compare output.
5. Record dataset/source provenance and preserve raw input plus generated output as evidence.

## 5. Result

**Source review completed for the listed excerpts.** The repository shows several useful classical components, but integration and production execution remain unverified. Do not present this preliminary map as a fully proven end-to-end architecture.


## Vision route verification update ? 10 December 2026

Source inspection verified that the production image route creates an execution ID (`EXEC-...`) and trace ID (`SAM-...`), builds an execution context, and passes that context to `VisionIntelligenceService.process()`.

The service requires `execution_context`. Its runtime client also requires `VISION_RUNTIME_URL`. The repository `.env.example` contains a localhost example, but no local `.env` or running runtime was verified. Therefore image processing has not been demonstrated end-to-end.

This limitation does not establish that the classical text pipeline is unavailable; it applies to the external Vision Runtime path.

## Frontend response and article-body retention investigation — 10 December 2026

Source files reviewed:
- `unified_tools_backend/main.py`
- `blackhole-frontend/lib/api.ts`
- `blackhole-frontend/app/analyze/AnalyzeClient.tsx`
- `blackhole-frontend/lib/newsStorage.ts`
- `blackhole-frontend/app/api/scraped-news/route.ts`
- `blackhole-frontend/prisma/schema.prisma`

Findings:
1. The unified backend uses the full scraped article content internally for vetting, summarization and related processing.
2. The final `workflow_result.scraped_data` object contains title, content length, author, date and category, rather than the original article body.
3. The frontend `mapToWorkflowResult()` function reconstructs `scraped_data` using title, content_length, author and date. It does not retain a content field.
4. `AnalyzeClient.tsx` passes the mapped result to React state. Its inspected analysis handler does not call `saveScrapedNews()`.
5. `saveScrapedNews()` exists in `lib/newsStorage.ts`, but the repository-wide TypeScript search found only its function definition, not an invocation.
6. The scraped-news API route accepts the supplied `scrapedData` JSON and passes it to Prisma. The Prisma field is `Json?`; no explicit body truncation was identified in this storage layer.

Conclusion:
The reviewed analysis response does not preserve the original article body in its final workflow result. However, the exact persistence path that produced the BBC record has not been established. Do not attribute the stored record's missing body to a specific frontend caller without further evidence.
