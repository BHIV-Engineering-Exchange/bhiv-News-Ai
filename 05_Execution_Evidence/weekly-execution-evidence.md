# Weekly execution evidence

Period 2026-12-28 to 2027-01-03.

## Local loopback benchmark

The async HTTP client released one burst per stage against `GET /health` on a single Uvicorn worker per service. Each request used a fresh connection. Both client and service ran on the same Windows host. Latencies are client-observed, including connection setup and queueing. Error rate counts transport errors and non-200 responses. Each stage ran once.

| Service | Concurrent requests | p50 (ms) | p95 (ms) | p99 (ms) | HTTP errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| Samachar | 100 | 387.49 | 434.01 | 435.67 | 0 / 100 (0%) |
| Samachar | 500 | 882.68 | 937.09 | 941.31 | 0 / 500 (0%) |
| Samachar | 1,000 | 2,123.76 | 2,214.98 | 2,227.66 | 0 / 1,000 (0%) |
| QCG | 100 | 334.44 | 353.63 | 353.96 | 0 / 100 (0%) |
| QCG | 500 | 2,342.07 | 2,368.16 | 2,371.14 | 0 / 500 (0%) |
| QCG | 1,000 | 5,346.73 | 5,491.75 | 5,506.50 | 0 / 1,000 (0%) |

QCG batch completion time rose from 0.38 s at 100 to 5.70 s at 1,000. Samachar rose from 0.45 s to 2.48 s. The single worker, connection churn and QCG console span export can contribute to queueing in this setup. A component-level bottleneck would require profiling. The run measures loopback health traffic. The execution workload, staging capacity and 5,000 production concurrency remain unverified.

Inputs and results are in `weekly_loopback_benchmark.py` and `weekly-loopback-results.json`. Samachar used upstream base `32a0871` with the weekly changes. QCG used `b4e20ed`.

## Independent QA

- QCG downgrade rejection tests passed (2 selected). The HTTP test verifies the 403 mapping with a local rejecting PQC client fixture. A console span exporter emitted a shutdown warning.
- QAL shot checks passed (2 selected). Tests cover zero shots and a shot count above the executor capability limit.
- Cyber-Kavach passed 44 selected tests, including Samachar signal correlation, evidence tamper detection and API/reviewer key separation.
- Production Sarathi and the live TANTRA-to-Samachar call require the production JWKS and an authorized caller. Local tests use an isolated Sarathi keypair.
- Guptachar restricted records and registry entries need trusted tenant ownership metadata. Legacy records without that metadata are denied until their ownership can be established.

## Final local verification

Samachar passed 103 selected tests, including the Cyber-Kavach loopback integration, tenant isolation, upload handling and TANTRA contracts. The changes are on local branch ishan/weekly-execution-20261228 (a69e433, b63ef1d). The Cyber-Kavach changes are on local branch ishan/weekly-samachar-correlation (61f240d).
