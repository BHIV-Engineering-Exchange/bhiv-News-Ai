# Convergence contract assurance evidence

**Run date** 8 December 2026

**Environment** Python 3.11.18, Windows, synthetic inputs, local Uvicorn for the HTTP smoke. Vision and Bucket substitutions in pytest are identified below.

## Regression and interoperability

| Check | Observed result |
| --- | --- |
| Backend contract, routing, service, replay, and storage tests | 41 passed. The image route tests use stand-ins for Vision, the mapper output, and Bucket. The manual and satellite service tests and local output-store tests execute the repository implementations. |
| Query boundary, query validator, and truth intelligence tests | 9 passed. The public projection removed sensitive and low-truth rows before serialization. Identical duplicates collapsed and competing rows were dropped independently of source order. |
| Original mixed-scope query fixture | Exact SHA-256 match `409d36a3617ad3677cb3a7c4b97952bd19bde6b6cb2773381720c0dcba5bcb45`. |
| Public query CLI sample | The high-truth query returned `evt_demo_001`, the conflict query returned `evt_demo_002`, and the low-truth query returned an empty response. Each response routed to Samachar. |
| Local upload and result persistence | Bounded reads preserved size and digest. Size rejection and cancellation removed partial files. The existing 17 MiB result round trip passed and a fresh Python process verified the trace, execution ID, and output hash from a stored result. |
| Bucket stale-parent failure | The old regression failed at the audit baseline. The updated test stubs a 400 response and confirms exactly one attempted write and no change to the cached parent hash. |

## Local HTTP smoke

| Request | Observed result | Trace |
| --- | --- | --- |
| `POST /api/v1/intelligence/manual` with synthetic library text | `200`, replay `MISS`, `vision_runtime_invoked=false` | `SAM-919e1a42-b0df-40bd-8cca-f50af772622e` |
| Same request in the same process | `200`, replay `HIT`, original trace retained | `SAM-919e1a42-b0df-40bd-8cca-f50af772622e` |
| Manual request with empty content | `400`, `INVALID_MANUAL_INPUT` | `SAM-4dd0fbb2-a8bb-4dc9-a811-d8de38c52c5d` |
| `POST /api/v1/intelligence/satellite` with synthetic metadata | `200`, production adapter `PENDING_CONTRACT` | `SAM-08f6cd8e-3b7b-4eb3-b20d-4f0a466ab2e2` |
| `POST /api/ingest` with a DWG upload | `415`, unsupported format | — |
| Same valid manual request after server restart | `200`, replay `MISS`, new trace issued | `SAM-56db5fea-b79b-4c25-b68d-e8edb715d4e3` |

## Reproduction

Run the following from the repository root in a Python 3.11 environment.

```sh
python -m pip install -r unified_tools_backend/requirements.txt -r unified_tools_backend/requirements-test.txt python-docx
python -m pytest -q intelligence_query/test_query_contract.py test_truth_intelligence.py
python intelligence_query/validate_query_outputs.py
python intelligence_query/query_engine.py --public-only --output public-query-sample.json
cd unified_tools_backend
python -m pytest -q tests/test_convergence_boundaries.py tests/test_svacs_contract_validator.py tests/test_svacs_contract_gate.py tests/test_svacs_intelligence_mapper.py tests/test_manual_intelligence_service.py tests/test_satellite_intelligence_service.py tests/test_output_store.py tests/test_replay_store.py tests/test_error_response.py
python -m uvicorn main:app --host 127.0.0.1 --port 8001
```

Send the requests to the local server with no provider credentials. Restart Uvicorn and repeat the first request to observe the process-local replay limit.

```sh
curl -X POST http://127.0.0.1:8001/api/v1/intelligence/manual -H 'Content-Type: application/json' -d '{"content":"The public library in Pune will open a new reading room on Friday.","source":"assurance-synthetic"}'
curl -X POST http://127.0.0.1:8001/api/v1/intelligence/manual -H 'Content-Type: application/json' -d '{"content":"","source":"assurance-synthetic"}'
curl -X POST http://127.0.0.1:8001/api/v1/intelligence/satellite -H 'Content-Type: application/json' -d '{"feed_id":"ASSURANCE-LOCAL","timestamp_utc":"2026-12-08T00:00:00Z","image_reference":"satellite://sample/001","metadata":{"provider":"assurance-synthetic"}}'
curl -X POST http://127.0.0.1:8001/api/ingest -F 'file=@sample.dwg;type=application/octet-stream'
```

For the DWG request, `sample.dwg` can contain any synthetic non-empty content. The gateway rejects the extension before format-specific processing. The [DEP contribution](../../DEP/convergence_contract_assurance.md) lists remaining live integration and provider evidence.
