# Classical Pipeline Test Results â€” Sprint 2



**Owner:** Tanishka Rajkiran Vinodiya

**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`

**Branch:** `tanishka/samachar-validation`

**Reviewed commit:** `b0933a1`

**Environment:** Windows PowerShell, Python 3.12.10, project virtual environment, pytest 9.2.0

**Status:** Test suite executed; 80 passed, 5 failed.



## 1. Test execution



Command used:



```powershell

python -m pytest -q --tb=short 2>&1 | Tee-Object sprint2_tests_after_async.txt

```



Latest recorded result:



```text

80 passed, 5 failed, 2 warnings in 37.37s

```



The run completed after installing the project's missing test/runtime dependencies and adding `pytest-asyncio`. The earlier Python 3.13 environment lacked compatible dependencies; the recorded final run used Python 3.12.



## 2. Failed tests



| Test | Observed failure | Initial classification |

|---|---|---|

| `unified_tools_backend/tests/test_api.py::test_comprehensive_news_analysis_endpoint` | Test expects `data["url"]`; response shown in log nests URL under `data` in a wrapper response and top-level `url` is absent | API response/test contract mismatch to investigate |

| `unified_tools_backend/tests/test_output_store.py::test_bucket_retries_stale_parent_hash` | `BucketClient.store_artifact` receives HTTP 400: `Invalid parent_hash`; log shows `parent_hash_sent=hash-before` | Retry/parent-hash handling failure |

| `unified_tools_backend/tests/test_vision_intelligence_service.py::test_vision_intelligence_service` | `VISION_RUNTIME_URL` is not configured | Environment/configuration blocker |

| `unified_tools_backend/tests/test_vision_intelligence_service.py::test_vision_intelligence_replay_preserves_canonical_provenance` | `VisionIntelligenceService.process()` missing required `execution_context` argument | Test/code interface mismatch or test setup gap |

| `unified_tools_backend/tests/test_vision_runtime_client.py::test_vision_runtime` | `VISION_RUNTIME_URL` is not configured | Environment/configuration blocker |



Do not change source code solely to make these tests pass until the expected API contract, runtime configuration and test intent have been confirmed with the reviewer.



## 3. Warnings



Two warnings were recorded:

- `pytest-asyncio`: `asyncio_default_fixture_loop_scope` is unset; future default behavior may change.

- Starlette/AnyIO-related deprecation warnings, including multipart import guidance and deprecated `BlockingPortal` alias.



Warnings did not prevent the suite from completing.



## 4. Classical-path assessment



The source review identifies classical components for:

- JSON/CSV parsing.

- Text preprocessing.

- spaCy-based entity extraction (subject to model availability).

- Rule-based news classification.

- Evidence/confidence processing.

- Truth-level classification, source hashing, geo normalization, event ID generation and conflict detection.



However, the available evidence does **not** prove that a complete production Samachar workflow runs independently with all quantum-related services disabled. The five failing tests include vision-runtime configuration/interface issues, but that alone does not prove whether vision is quantum-backed or required by the selected classical workflow.



## 5. Required follow-up tests



Run and capture explicit tests for:

- One real or approved sample input through the selected classical entry point.

- Missing/empty text and malformed structured input.

- Duplicate input and repeat processing.

- Invalid/missing timestamps and malformed location.

- Entity extraction with the actual configured spaCy model.

- Rule-based classification with known keyword and no-keyword examples.

- Output schema and API response contract.

- The same selected workflow with optional vision/quantum services disabled or unavailable.



Record commands, inputs, outputs and commit hash. Keep test fixtures and production-like data clearly separated.



## 6. Result



**Suite status: 80 passed / 5 failed / 2 warnings.** This is a partial test pass, not a clean build. The five failures are documented above. Classical components are present in source, but an end-to-end quantum-independent run remains unverified.





## Latest validation run ? 10 December 2026



Command: `python -m pytest unified_tools_backend/tests -q`



Result: **71 passed, 5 failed, 2 warnings in 24.32s.**



Failure classification:

1. `test_comprehensive_news_analysis_endpoint`: test expects top-level response fields, while the endpoint returns a UnifiedResponse envelope containing `data`. Contract confirmation is required.

2. `test_bucket_retries_stale_parent_hash`: test expects a retry and refreshed parent hash, while current implementation performs one POST and does not retry. Owner confirmation is required.

3. `test_vision_intelligence_service`: blocked by missing `VISION_RUNTIME_URL`.

4. `test_vision_intelligence_replay_preserves_canonical_provenance`: test does not provide the required `execution_context`.

5. `test_vision_runtime`: blocked by missing `VISION_RUNTIME_URL`.



The two Vision Runtime-dependent tests cannot establish end-to-end image processing without the external runtime configuration and service.


## Classical text pipeline smoke test — 10 December 2026

Evidence file: `classical_text_pipeline_smoke_test.txt`

A controlled sample article was processed using `NewsIntelligenceService.process()`.

Result: SUCCESS. All expected output sections were returned.

- Primary classification: Technology
- Secondary classification: Business
- Classification confidence: 0.95
- Matched keywords: artificial intelligence, ai, machine learning, microsoft
- Confidence engine score: 57.0
- Processing trace: SUCCESS
- Total reported processing time: 0.51 seconds

Limitations observed:
- Entity extraction returned empty names and organizations.
- Evidence generation returned an empty object.
- No real production dataset was used for this smoke test.

This verifies execution of the classical text-processing service with a controlled input. It does not establish production-data accuracy or complete end-to-end ingestion.

## Real repository article validation ? 10 December 2026

Evidence: `real_article_pipeline_test.json`
Source: BBC article record in `blackhole-frontend/data/news-articles.json`.
Record ID: `scraped_1770450108161_afgz7ifpg`.

All six classical pipeline stages executed successfully.

Observed results:
- Primary category: Unclassified
- Classification confidence: 0.0
- Extracted entities: none
- Evidence output: empty
- Confidence score: 0.0
- Processing trace: SUCCESS
- Processing time: 0.02 seconds

Limitation: The test used the stored title and 150-character description only. The record reports an original content length of 10,237 characters, but the full article text was unavailable. Full-article classification remains unverified.

## Frontend integration limitation — 10 December 2026

Additional source review found that the unified backend processes full article content internally but returns a `workflow_result.scraped_data` metadata object without the original body.

The frontend mapper in `blackhole-frontend/lib/api.ts` also reconstructs `scraped_data` without a content field. The inspected analysis handler stores the mapped result in component state and does not invoke `saveScrapedNews()`.

A repository-wide search found the `saveScrapedNews()` definition but no call site in the searched TypeScript files. Therefore, the persistence path for the BBC article record remains unverified.

This does not invalidate the successful controlled classical pipeline smoke test. It limits what can be claimed about full-article retention and frontend-to-storage integration.
