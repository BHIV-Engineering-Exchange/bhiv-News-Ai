# Integration assurance report

9 December 2026 · Owner Ishan Shirode

**Run outcome.** 61 in-process regression tests passed. The 16-case local HTTP suite recorded **14 passed, 2 failed, 0 skipped**. Both failures are QCG contract discrepancies. VAJRA's existing health/chain and client fail-closed checks had **2 passed, 0 failed, 0 skipped** with seven tests deselected. Local executions used synthetic records and loopback endpoints. VAJRA read checks contacted the published service.

## Revisions

| Service | Repository, branch and implementation revision |
| --- | --- |
| Samachar | `BHIV-Engineering-Exchange/bhiv-News-Ai`, `ishan/samachar-contract-assurance`, `9678fec874f6969640ef115c80f6a5ff97ab757c`. [PR #4](https://github.com/BHIV-Engineering-Exchange/bhiv-News-Ai/pull/4) |
| Marine Quantum Runtime | `blackholeinfiverse-dhirajworks/marine_quantum_runtime-final`, `main`, `2804974e798205183be4376a646716d17f34d254`. [Revision](https://github.com/blackholeinfiverse-dhirajworks/marine_quantum_runtime-final/commit/2804974e798205183be4376a646716d17f34d254) |
| QCG | `BHIV-Engineering-Exchange/bhiv-QCG`, `main`, `b4e20ed02ec137d5a98559d2e62978149dd038ee`. [Revision](https://github.com/BHIV-Engineering-Exchange/bhiv-QCG/commit/b4e20ed02ec137d5a98559d2e62978149dd038ee) |
| BHIV Bucket | `BHIV-Engineering-Exchange/bhiv-bucket`, `contract-api`, `d90f5b93a554febdd51287ac9d909bb8a11a6c49`. [Revision](https://github.com/BHIV-Engineering-Exchange/bhiv-bucket/commit/d90f5b93a554febdd51287ac9d909bb8a11a6c49) |
| TANTRA and local InsightFlow receiver | `BHIV-Engineering-Exchange/bhiv-main-TANTRA-Gated-Bridge-Infrastructure`, `master`, `a2b0c86ba0686ddf0453e56e5d8ada6246af28b9`. [Revision](https://github.com/BHIV-Engineering-Exchange/bhiv-main-TANTRA-Gated-Bridge-Infrastructure/commit/a2b0c86ba0686ddf0453e56e5d8ada6246af28b9) |

## Request and response evidence

| Path | Request → observed response |
| --- | --- |
| Samachar manual processing | `POST /api/v1/intelligence/manual`, synthetic reading-room text and unique source. `200`, `SUCCESS`, replay `MISS` then `HIT`, `vision_runtime_invoked=false`. Both replies had `SAM-ac5579d6-cff7-4920-93bc-e0e8f56e7d8b`. |
| Samachar → BHIV Bucket → Samachar | `POST /api/ingest`, multipart `reading-room.txt`, then Bucket `GET /bucket/artifact/12f8478b-374d-40ed-8007-7a8eddce1907` and Samachar `GET /api/intelligence/{trace_id}`. All returned `200`. Trace `SAM-TRACE-7f869ab3-92e6-4361-a1c6-431e5a5718e9`, execution `SAM-EXEC-0f612d4d-d33d-47fd-bd5a-73e1498e34ec`. Assertions matched result JSON, input fingerprint, trace, execution ID and output digest. |
| Fresh Samachar worker → same Bucket and output volume | `GET /api/intelligence/SAM-TRACE-05b03175-6d4c-4ee4-b793-517c10f3427e` returned `200` after starting a second process with an empty in-memory artifact cache. Request `SAM-REQ-18613903-d8f7-4c2b-9dc5-749392152790`, execution `SAM-EXEC-ecc163d2-68b5-4d55-ab1c-a648e440a7aa`, digest `sha256:73dc49f17a9f6cce4a24407c0d0181346f795bc87cb1186eef0dc92764325f53`. Storage was shared on one host. |
| TANTRA Core → Sarathi → Bridge → Execution → TANTRA Bucket | `POST /initiate` with `{"workload":"verify-test"}` returned `200 completed`. TANTRA Bucket `GET /retrieve/{trace_id}/{execution_id}` returned `200`, matched the artifact hash and included `Processed verify-test`. Trace `1d890076-8a0e-4e8c-9782-0ea41790dc28`, execution `a3c8c55f-8b5b-4907-b87c-6c8a7d1a588d`. A direct Bridge request without a token returned `401`, `Unauthorized: Missing token`. |
| TANTRA Execution → local InsightFlow | TANTRA `POST /initiate` with `{"workload":"verify-telemetry"}` returned `200`. `GET /telemetry/9a94eaff-fe92-4d00-88e9-da6c33e4dfb1` returned `200` and five events. All carried execution ID `90c3b7cd-f517-4b87-a749-1b93c03a833b`, including execution transitions and `telemetry:response_sent`. The dedicated receiver check also returned `201` for a synthetic event and `200` for reading it back. |
| VAJRA read-only validation | `GET /api/health` returned `200`, `status=healthy`, `success=true`. `GET /api/tantra/chain-integrity` returned `200`, `intact=true`, `success=true`. The QCG client test with no service secret took `REQUIRES_EXTERNAL_ACCESS`. No provenance writes were submitted. [VAJRA health](https://vajra.blackholeinfiverse.com/api/health) · [Chain integrity](https://vajra.blackholeinfiverse.com/api/tantra/chain-integrity) |
| QCG and Marine | Actual simulator, timeout, blocked IBM, failed execution and fallback cases are recorded with IDs in the [quantum report](quantum_contract_test_report.md). Samachar ingestion and result consumption across the Bridge are unverified. |

Relevant local logs recorded `Trace ID: SAM-f02ff86a-78a8-4b7d-8d98-301cabae9013` on both manual responses in the preceding run and `[BUCKET CHAIN] Bucket generated hash=eab9b00f468806b68fb3eef00c975ffaa437431a5308fd022a9f85223d84aa72` on the write subsequently read by the fresh worker. Bucket startup logged the append-only store initialization, unavailable local Redis/Mongo and file-based audit fallback. These dependencies were outside the exercised append-only path.

## Reproduction

Use the revisions above in separate checkouts. Use Python 3.11 and the dependencies in each repository. In the ecosystem environment this run installed `qiskit` and `qiskit-aer` for real simulation, plus QCG's OpenTelemetry packages. The Samachar dependency command is in the [contract report](contract_validation_report.md). Start each Uvicorn process from the service directory containing the specified module.

| Process | Command and notable local settings |
| --- | --- |
| BHIV Bucket | `python -m uvicorn main:app --host 127.0.0.1 --port 18102`. Set `BHIV_ARTIFACT_PATH` to a fresh isolated directory. Allow time for the local Redis connection attempts at startup. |
| Samachar | From `unified_tools_backend`, `python -m uvicorn main:app --host 127.0.0.1 --port 18111`. Set `BUCKET_URL=http://127.0.0.1:18102` and use a fresh local directory for `OUTPUT_STORAGE_ROOT`. A second instance can use port `18112` and the same storage settings. |
| Marine | `python -m uvicorn api_server:app --host 127.0.0.1 --port 18103`. Supply a local `RUNTIME_API_KEY` and leave hardware credentials unset. Start a second instance on `18113` with `QCG_ADAPTER_TIMEOUT_SECONDS=0.00001`. |
| QCG | `python -m uvicorn web_server:app --host 127.0.0.1 --port 18104`. Run without live quantum credentials and set `QCG_GANESH_ENABLED=false`. |
| TANTRA | Run `npm ci` in each `services/core`, `services/sarathi`, `services/bridge`, `services/execution` and `services/bucket` directory. Start native `node app.js` in each directory using ports 3000–3004, setting `PORT=3003` explicitly for Execution. Keep `VAJRA_PROVENANCE_ENABLED=false`. |
| InsightFlow | Run `npm ci` in `services/insightflow` and start `node local_receiver.js` on port `3005`. For TANTRA Execution, set `INSIGHTFLOW_ENABLED=true` and `INSIGHTFLOW_URL=http://localhost:3005` before launch. The standalone receiver probe in the recorded run used a second instance on `18106`. |

Run from Samachar `unified_tools_backend` using PowerShell:

```powershell
$env:ASSURANCE_SAMACHAR_URL = 'http://127.0.0.1:18111'
$env:ASSURANCE_BUCKET_URL = 'http://127.0.0.1:18102'
$env:ASSURANCE_MARINE_URL = 'http://127.0.0.1:18103'
$env:ASSURANCE_MARINE_TIMEOUT_URL = 'http://127.0.0.1:18113'
$env:ASSURANCE_MARINE_KEY = 'local-assurance-only'  # Must match the local RUNTIME_API_KEY
$env:ASSURANCE_QCG_URL = 'http://127.0.0.1:18104'
$env:ASSURANCE_TANTRA_URL = 'http://127.0.0.1:3002'
$env:ASSURANCE_TANTRA_CORE_URL = 'http://127.0.0.1:3000'
$env:ASSURANCE_TANTRA_BUCKET_URL = 'http://127.0.0.1:3004'
$env:ASSURANCE_INSIGHTFLOW_URL = 'http://127.0.0.1:3005'
python -m pytest -q -s --tb=short tests/test_local_integration_assurance.py
```

The suite prints request and response JSON for synthetic requests without logging HTTP auth headers. To check the emitter, use `POST /initiate` with `{"workload":"verify-telemetry"}`, then query `GET /telemetry/{trace_id}` on port `3005`. Match the returned execution IDs. From QCG, run `python -m pytest -q -rs tests/test_vajra_integration.py -k "fails_closed_without_secret or live_health_and_chain_integrity"`.

## Blockers and owners

| Priority | Owner | Closure evidence |
| --- | --- | --- |
| P0 | Ganesh and Governance/GC, with Ishan | Identify the authorized Guptachar endpoint, synthetic record and approved test accounts. Run the [security matrix](security_boundary_report.md) with authorization and logs. |
| P0 | Ganesh, MDU and the Quantum Bridge owner, with Ishan | Pin the approved Samachar adapter/contract and result consumer. Carry one trace through classical intake, Bridge, simulator or fallback, result validation and downstream acknowledgment. |
| P0 | QCG gateway owner, coordinated by Ganesh | Fix the two [recorded gateway failures](quantum_contract_test_report.md) and rerun them. |
| P1 | Quantum Runtime owner and MDU | Confirm supported dispatch versions and backend selection rules. Obtain physical IBM access before reporting hardware evidence. |
| P1 | TANTRA, VAJRA, Bucket and InsightFlow owners, coordinated by Ganesh | Provide approved Samachar staging handoffs. Repeat with real TANTRA input, authorized VAJRA receipt, production-like Bucket storage/retrieval, and Samachar telemetry correlated to the same trace. |
| P1 | Vision/SVACS and satellite owners, with Ishan | Run the approved Vision/SVACS consumer and production satellite paths with synthetic data. |

## Addendum — 14 December 2026: Samachar and QCG audit

### Samachar Bridge and Guptachar focused validation

The focused test run used Python 3.12.10 and pytest 9.0.3:

- `tests/test_quantum_bridge.py`: 18 passed.
- `tests/test_guptachar_boundary.py`: 4 passed.
- Combined result: **22 passed, 0 failed**, one Starlette/AnyIO deprecation warning.

The tests cover restricted Guptachar export rejection, fail-closed public classification, invocation evidence validation, fallback behavior, hardware-required fallback restrictions, public-query isolation and Guptachar authorization.

The Bridge router is mounted in the Samachar application. However, repository inspection did not establish a separate production workflow caller or downstream result consumer. Therefore, router availability and passing endpoint tests must not be represented as proof of complete Samachar-to-QCG-to-result integration.

### Bridge execution limitation

The current Bridge implementation does not accept and preserve a verified `QUANTUM_LIVE` success response as a completed quantum result. Its current handling rejects unverified execution responses and falls back or blocks according to policy. A positive verified-live response acceptance test remains outstanding.

### QCG local HTTP contract findings

A local QCG instance was tested on loopback. Its health endpoint returned HTTP 200 and reported a healthy orchestrator, a local Aer provider, zero live hardware providers, and no live quantum execution capability.

Three direct HTTP contract discrepancies were observed:

1. A live-hardware-required request with fallback allowed returned HTTP 200 and `SUCCESS`, while reporting classical fallback.
2. A live-hardware-required request with fallback forbidden returned HTTP 200 and `SUCCESS`, despite the execution path being `BLOCKED`.
3. An explicitly invalid backend selection returned HTTP 200 and `SUCCESS`, silently using classical fallback.

These observations indicate that the top-level invocation status and backend-selection behavior do not reliably enforce the requested execution constraints. They require correction and retesting by the QCG owner.

### Hardware evidence limitation

No physical IBM QPU execution was verified. The local environment reported no live hardware provider, and simulator execution must not be described as physical quantum hardware execution.

### Updated closure status

The Samachar security-boundary and focused Bridge regression tests pass. The end-to-end Samachar-to-QCG-to-downstream-result workflow remains unverified. The outstanding P0 items are the Bridge live-success contract, approved production ingress/problem schema/result consumer, and QCG hardware-only and blocked-status enforcement.
