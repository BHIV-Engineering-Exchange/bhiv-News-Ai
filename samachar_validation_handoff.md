# BHIV Samachar — Validation Handoff

**Owner:** Tanishka Rajkiran Vinodiya  
**Date:** 10 December 2026  
**Branch:** tanishka/samachar-validation

## DONE

- Reviewed the existing classical Samachar pipeline and documented its major processing stages.
- Inspected the available datasets and performed structural checks on the weekly CSV and JSON exports.
- Compared CSV and JSON records: all 10 IDs match; two title differences remain unexplained.
- Reviewed preprocessing, classification and entity-extraction implementations.
- Executed a controlled classical text-pipeline smoke test successfully.
- Executed a test using the available BBC article record. All six processing stages completed, but the stored title and 150-character description produced an Unclassified result.
- Traced full article content through the unified backend response and frontend mapping.
- Confirmed that the backend uses full content internally for vetting and summarization, while the final workflow response and frontend mapper do not preserve the original body in the inspected path.
- Reviewed the separate saved-news storage paths. The exact persistence path for the existing BBC record remains unverified.
- Documented findings and limitations in the six required validation reports.

## EVIDENCE

### Required reports
- `samachar_data_flow.md`
- `dataset_validation_report.md`
- `preprocessing_validation_report.md`
- `nlp_ml_validation_report.md`
- `classical_pipeline_test_results.md`
- `input_output_comparison.md`

### Additional evidence
- `classical_text_pipeline_smoke_test.txt`
- `real_article_pipeline_test.json`
- `sprint2_dataset_inventory.txt`
- `sprint2_csv_json_comparison.txt`
- Other sprint 2 source-review and test-output files in the repository.

### Test execution
Command:
`python -m pytest unified_tools_backend/tests -q`

Result:
- 71 passed
- 5 failed
- 2 warnings

The five failures concern:
1. Comprehensive news-analysis response shape.
2. Bucket client stale-parent-hash retry behavior.
3. Vision service configuration.
4. Vision replay test missing execution context.
5. Vision runtime configuration.

Latest documented commit:
`279c498 — Document frontend article retention validation`

## BLOCKED / NOT VERIFIED

- Full article body retention through the inspected unified response and frontend analysis path.
- Exact persistence path responsible for the existing BBC saved-news record.
- Vision processing end-to-end: `VISION_RUNTIME_URL` and a running runtime were not verified.
- Resolution of the five failing tests requires configuration, test/implementation contract clarification, or owner review.
- NLP/ML accuracy, precision, recall, F1 and entity-extraction quality have not been measured against labeled ground truth.
- Dataset provenance and semantic correctness remain unverified.
- The two CSV/JSON title mismatches have no confirmed authoritative source.

## NEXT

1. Ask the relevant owners to clarify the comprehensive endpoint response contract and bucket retry expectations.
2. Configure and verify the Vision Runtime before attempting end-to-end image processing.
3. Confirm the intended article-body retention and persistence behavior with the backend and frontend owners.
4. Run preprocessing edge-case tests and labeled NLP/entity evaluation.
5. Resolve or formally accept the outstanding test failures.
6. Review the reports with the mentor and push the validation branch once repository write permission is granted.

## OWNER

Tanishka Rajkiran Vinodiya
