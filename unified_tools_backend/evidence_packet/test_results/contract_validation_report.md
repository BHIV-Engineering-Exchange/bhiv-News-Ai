# Contract validation report

9 December 2026 · Owner Ishan Shirode · [Implementation and test commit](https://github.com/blackholeinfiverse78-rgb/bhiv-News-Ai/commit/9678fec874f6969640ef115c80f6a5ff97ab757c)

- Manual replay now scopes the cache by normalized submission source while preserving the content fingerprint in the v1 response. A concurrent same-source submit reuses the trace of the recorded result. The `source` field is caller-supplied metadata. Replay remains process-local.
- Satellite intake rejects non-finite JSON numbers and metadata that cannot be serialized by the existing fingerprint encoder. It returns the existing `INVALID_SATELLITE_INPUT` response with downstream readiness `false`.
- Executable tests cover missing and `null` content, incorrect types, malformed JSON, blank content, valid canonical response, concurrent replay and source attribution. Existing SVACS producer tests exercise enum/type errors, trace consistency, publish gating and failure envelopes. [New HTTP contract tests](../../tests/test_intelligence_http_contract.py)

## Commands and results

Python 3.11.18 on Windows. Service dependencies are installed with `python -m pip install -r unified_tools_backend/requirements.txt -r unified_tools_backend/requirements-test.txt python-docx` from the repository root.

```text
python -m pytest -q intelligence_query/test_query_contract.py test_truth_intelligence.py
9 passed in 0.09s

python intelligence_query/validate_query_outputs.py
VALIDATION: PASS
deterministic hash: 409d36a3617ad3677cb3a7c4b97952bd19bde6b6cb2773381720c0dcba5bcb45

cd unified_tools_backend
python -m pytest -q tests/test_intelligence_http_contract.py tests/test_convergence_boundaries.py tests/test_svacs_contract_validator.py tests/test_svacs_contract_gate.py tests/test_svacs_intelligence_mapper.py tests/test_manual_intelligence_service.py tests/test_satellite_intelligence_service.py tests/test_output_store.py tests/test_replay_store.py tests/test_error_response.py
52 passed, 18 warnings in 9.77s
```

The two pytest commands had 61 passes, zero failures and zero skips. Warnings concern Starlette, AnyIO, HTTPX and pytest-asyncio deprecations. The image gateway tests inject stand-ins for Vision, mapped output and Bucket. The separate [live local HTTP run](integration_assurance_report.md) uses running service processes and records its own results.

| Live local request | Observed response |
| --- | --- |
| `POST /api/v1/intelligence/manual` with `{"content":" "}` | `400`, `FAILED`, `INVALID_MANUAL_INPUT`, `ready_for_processing=false`. Trace `SAM-dc899a05-13c0-46e5-aa72-ea7d7b6da3bf`, request `SAM-REQ-9c4c3fd9-0ace-4258-b554-16a70a50baaf`. |
| `POST /api/v1/intelligence/satellite` with `{"feed_id":"SYNTHETIC-ASSURANCE","timestamp_utc":"2026-12-09T00:00:00Z"}` | `200`; interface `AVAILABLE`, vision `NOT_INVOKED`, production feed adapter `PENDING_CONTRACT`. Trace `SAM-d918d37e-b375-4aee-b0fe-4099266c1a06`. |

The server logged `Samachar request completed endpoint=/api/v1/intelligence/manual request_id=SAM-REQ-a241245c-9672-4ac6-8f57-dc18161cdd74 status=400 processing_time_ms=890` in the preceding HTTP run, with `Trace ID: SAM-58a03e6a-eb1f-40bd-b01d-4854592dbad7` in the associated request block. Quantum state and version gaps are tracked in the [quantum report](quantum_contract_test_report.md).
