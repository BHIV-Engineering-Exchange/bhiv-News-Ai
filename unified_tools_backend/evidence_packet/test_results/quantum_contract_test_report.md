# Quantum contract test report

9 December 2026 · Ishan Shirode · [Executable cases](../../tests/test_local_integration_assurance.py)

The available execution interfaces were Marine `POST /hybrid/submit` and QCG `POST /hybrid/submit`. Direct requests reached the checked-in runtime implementations. The audit could not establish a Samachar caller, an approved Bridge problem version, or a downstream result consumer for this path. The [integration report](integration_assurance_report.md) pins both runtime commits and supplies the run settings.

| Case and request | Actual response | Trace and execution evidence |
| --- | --- | --- |
| Marine supported workload, two-qubit Bell circuit, Aer, 128 shots, seed 42 | `200 SUCCESS`, `QUANTUM_SIMULATED`, `SIMULATED`, `is_simulator=true`, backend `aer_simulator`, counts `{"00":68,"11":60}`, `physical_qpu_execution_verified=false`. Response and evidence hashes agree. | `8460401d-dcb7-4f75-ae38-e4ba148daeed`, `EXEC-96A529BE0D7A` |
| Marine missing gate sequence; uncompiled QUBO; invalid qubit count (`0`) | Each `422 FAILED/BLOCKED`. First two explain the required `num_qubits` and `gate_sequence` mapping. The invalid count reports its minimum bound. | `6979e753-9155-4512-a7ae-2b9d844bb79d`, `e76e0735-df0b-42dc-b22b-19854432c92a`, `1ca941ff-d39e-4c45-8ee7-84de3ca109e2`. Rejected before execution IDs were assigned. |
| Marine unrecognized gate name in an otherwise valid circuit | `503 FAILED/BLOCKED`, runtime `EXECUTION_FAILED`, counts and result hash `null`. The runtime reported the invalid gate during execution. | `b643ec72-f828-4d6f-9ea7-c4e1d2024a29`, `EXEC-3D926A44E105` |
| Marine IBM-preferred hardware-only request, fallback false | `503 FAILED/BLOCKED`, underlying `ROUTING_FAILED`, no selected backend or measurements, physical execution verification `false`. Provider health reported the IBM SDK unavailable in this local environment. | `0f4b1c3f-884e-4cfb-92e0-457d04c5e9cc`, `EXEC-E36DC418B112` |
| Marine execution timeout, actual Aer circuit with local dispatch timeout set to `0.00001` seconds | `504 TIMEOUT/BLOCKED`. No usable measurements or runtime result returned. Requests in this configuration can return while the worker finishes in the background. | `cedf15f4-3929-4658-a353-a825f36b8514`, `EXEC-7F44DBBDAFA6` |
| QCG workload needs 64 qubits with fallback allowed and zero suitable providers | `200 SUCCESS`, `CLASSICAL/FALLBACK`, reason `Quantum required but no provider available; falling back to classical`. | `91226894-0481-4fdc-b268-90b5b8165f4e` |
| QCG same workload, fallback forbidden | `200 SUCCESS`, `CLASSICAL/BLOCKED`, orchestrator `COMPLETED`. Acceptance assertion requires failure status for the blocked path. | `eefcfe60-18b0-4dfe-a7f7-3a44a9fdda11` |
| QCG two-qubit hardware-only request, fallback forbidden, zero live providers | `200 SUCCESS`, `QUANTUM_LOCAL/LOCAL` via `qiskit-aer-local`. Acceptance assertion requires the hardware-only request to be blocked. | `209e8622-f1be-41f5-9f3a-653b282dedbf` |
| Invalid backend configuration probes | Marine direct `/api/v1/quantum/execute` with `require_simulator=true` and `require_real_hardware=true` returned `503 ROUTING_FAILED`, `result=null`. QCG repeated the two-qubit hardware-only probe with `target_backend=unconfigured-assurance-backend`. It returned `200 SUCCESS/LOCAL` via `qiskit-aer-local`, confirming a backend-selection gap in the same gateway path. | Marine `3ed127e1-9c95-4ce7-a059-310117f499c8`, `EXEC-72F39D34E357`; QCG `a09af08b-82a9-4f9a-9003-24043173238b` |
| Marine invalid dispatch version probe, `{"operation":"health_check","version":"999.0.0"}` | `200 SUCCESS`, runtime reports `version=1.0.0`. The dispatch entry point did not validate the supplied version. This probes the envelope version. The approved Samachar problem version is still required. | `c7c94aa3-c4a2-443d-8d65-06c7baf612f5` |

Observed timeout log from the preceding run, with the same timeout setting:

```text
WARNING [trace_id=d3a72429-20d8-4e85-8f91-1fb5e25d134d] marine_quantum_runtime:
qcg.dispatch TIMEOUT execution_id=EXEC-B3894982A9CC after 0.0s cancelled_before_start=False
```

The Marine success contract requires a non-empty trace and execution ID, simulator labeling, counts matching shots and consistent result hashes. The failure and timeout tests require unavailable measurements and, where execution was attempted, a non-empty execution ID. An upstream response with missing IDs or a malformed result requires the approved Samachar receiver for testing. No synthetic provider responses or IBM hardware results were used.

**P0 · QCG owner with Ganesh.** Enforce hardware-only eligibility and ensure an orchestrator `BLOCKED` path surfaces a failed invocation. Rerun the two failing assertions with no live provider.

**P0 · Ganesh, MDU and the Quantum Bridge owner.** Supply the approved Samachar ingress, versioned problem schema and downstream result consumer. Ishan will exercise unsupported versions, invalid backend options, malformed downstream results and omitted IDs through that path, and verify fallback without losing the original request trace.

**P1 · Marine Runtime owner.** Confirm supported dispatch versions and whether an unknown gate should fail during translation. Run provider verification with approved IBM credentials and capture a genuine job/backend receipt if hardware is allocated.

## Addendum — 14 December 2026: Bridge and QCG contract revalidation

### Samachar Bridge and Guptachar tests

Focused tests were executed with Python 3.12.10 and pytest 9.0.3:

| Test file | Result |
| --- | --- |
| `tests/test_quantum_bridge.py` | 18 passed |
| `tests/test_guptachar_boundary.py` | 4 passed |
| Combined | **22 passed, 0 failed** |

One Starlette/AnyIO deprecation warning was reported. The run verifies the tested restrictions and fallback cases; it does not establish successful live quantum execution.

### Bridge contract observations

The Bridge requires valid public Samachar classification before export and rejects restricted Guptachar records. Invocation/evidence ID validation and local-simulator rejection are covered by passing tests.

A remaining implementation gap was identified: a verified `QUANTUM_LIVE` response is not currently accepted and preserved as a successful quantum result. A positive live-success contract test is still required.

### QCG direct HTTP revalidation

The local QCG health endpoint returned HTTP 200. The reported provider inventory contained a local Aer simulator and no live hardware provider.

| Probe | Observed response | Contract discrepancy |
| --- | --- | --- |
| Live hardware required; fallback allowed | HTTP 200, `SUCCESS`, `CLASSICAL/FALLBACK` | Hardware-only requirement was not enforced. |
| Live hardware required; fallback forbidden | HTTP 200, `SUCCESS`, `CLASSICAL/BLOCKED` | Blocked execution was surfaced as successful. |
| Explicit invalid backend | HTTP 200, `SUCCESS`, `CLASSICAL/FALLBACK` | Invalid backend selection silently fell back. |

These are local HTTP observations. They must be fixed and retested before QCG can be considered compliant with these execution constraints.

### Required closure evidence

- QCG must reject or block a live-hardware-required request when no live provider is available, regardless of fallback configuration.
- A blocked execution must surface as a failed invocation, not top-level `SUCCESS`.
- An explicitly invalid backend must be rejected rather than silently replaced.
- The Bridge must accept a verified live response only after validating its execution evidence and must preserve the result and trace.
- The approved Samachar ingress, versioned problem schema and downstream result consumer must be demonstrated in one correlated end-to-end trace.
- Physical QPU claims require a genuine hardware job/backend receipt. Local Aer simulation is not sufficient.
