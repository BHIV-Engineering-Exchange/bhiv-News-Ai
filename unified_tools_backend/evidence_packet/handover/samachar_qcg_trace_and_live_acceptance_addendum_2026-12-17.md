# Samachar–QCG Trace Correlation and Live Acceptance Addendum

**Audit date:** 17 December 2026
**Assignment:** Samachar Complete Functional Audit & QCG Quantum Integration Validation
**Priority:** P0 integration review
**Audit owner:** Ganesh Vishwakarma
**Scope:** Quantum Bridge trace correlation, QCG response acceptance, evidence persistence and integration completeness.

## 1. Executive Summary

Further source inspection identified two additional integration-contract gaps in the Samachar Quantum Bridge:

1. Samachar submits its trace ID to QCG, but the inspected QCG `/hybrid/submit` and orchestrator paths generate a separate QCG trace ID. Preservation or explicit parent-child correlation of the original Samachar trace ID was not demonstrated.
2. Samachar's Bridge does not accept a successful `QUANTUM_LIVE` / `LIVE` response as a verified quantum result. Unrecognized successful response combinations are treated as unverified and result in local classical fallback or a blocked response.

The Bridge has an evidence-persistence mechanism. However, persistence of fallback evidence does not establish successful quantum-result persistence or downstream consumption.

**Overall Samachar → QCG → downstream consumer status: UNVERIFIED.**

## 2. Finding QB-02 — Trace Correlation Is Incomplete

### Evidence observed

Samachar creates or accepts its own trace ID in `runtime/quantum_bridge_client.py` and includes it in the nested QCG workload:

- `workload.workload_id`
- `workload.trace_id`
- `workload.qasm_payload`

The inspected QCG `/hybrid/submit` handler constructs workload metadata and submits the workload to the orchestrator.

The inspected QCG orchestrator generates a new trace ID when submitting a workload. A search of `hybrid_runtime_orchestrator.py` did not identify code reading the incoming `workload.trace_id`.

QCG's response envelope uses its generated trace ID for both `invocation_id` and `evidence.trace_id`. Samachar checks that these two returned IDs are nonempty and equal, then records the value as `qcg_trace_id`.

The Samachar fallback evidence record retains both:

- `trace_id`: original Samachar trace ID.
- `qcg_trace_id`: QCG response trace ID, when valid.

### Finding

The response's internal invocation/evidence ID consistency check does not establish continuity with the original Samachar trace ID.

**Status: TRACE CONTINUITY NOT DEMONSTRATED.**

### Required action

Agree on a versioned trace contract. Either preserve the caller's trace ID through QCG or explicitly return and persist a parent/child trace relationship. Add tests that verify correlation across request, QCG response and persisted evidence.

## 3. Finding QB-03 — Verified Live Quantum Acceptance Is Missing

### Evidence observed

In `runtime/quantum_bridge_client.py`, the response parser:

1. Checks the HTTP response status and QCG status.
2. Checks that `invocation_id` and `evidence.trace_id` match.
3. Explicitly recognizes `CLASSICAL` with `FALLBACK`.
4. Routes other successful response combinations to the `Unverified QCG execution response` branch.

When classical fallback is allowed and live hardware is not mandatory, that branch runs Samachar's local classical MaxCut solver. Otherwise, it returns a blocked response.

Consequently, a genuine `QUANTUM_LIVE` / `LIVE` response has no demonstrated successful acceptance path in the inspected parser.

### Test coverage

The inspected `tests/test_quantum_bridge.py` contains a negative test that supplies:

- `classification = QUANTUM_LIVE`
- `execution_path = LIVE`
- `is_live_hardware = False`
- An Aer-emulated provider identity.

The expected outcome is HTTP 503 and `BLOCKED`.

This is useful false-live protection, but it is not a positive live-QPU acceptance test.

No positive test demonstrating acceptance and persistence of a verified live-QPU result was identified in the inspected test file.

**Status: POSITIVE LIVE-EXECUTION ACCEPTANCE NOT DEMONSTRATED.**

### Required action

The Quantum Bridge and QCG owners should approve a live-execution response and provenance contract. It should define the required hardware identity, execution evidence, job or execution reference, trace relationship and result fields.

Add positive and negative tests. A positive test must use an approved, verifiable live-execution fixture; a mocked response alone does not prove physical QPU execution.

## 4. Finding QB-04 — Evidence Persistence Does Not Establish Downstream Consumption

### Evidence observed

`_record_bridge_evidence()` calls `OutputStore.write_result()` and attaches:

- `output_reference`
- `output_sha256`

The inspected classical fallback path uses this persistence helper and retains Samachar's trace ID and the QCG trace ID when available.

This confirms a source-level evidence-persistence mechanism for the fallback result.

It does not demonstrate that a verified live quantum result is accepted and persisted, nor that another production component retrieves and consumes the result.

The earlier recursive production-code search did not identify a separate downstream consumer.

**Status: DOWNSTREAM RESULT CONSUMPTION NOT DEMONSTRATED.**

### Required action

Identify the approved downstream consumer and define its input schema, retrieval mechanism, acknowledgement, trace correlation and failure-handling contract. Validate the complete flow with approved synthetic data.

## 5. Consolidated Findings

| Area | Audit status |
|---|---|
| Bridge router mounted | Verified in source |
| QCG request construction | Verified in source |
| Invocation/evidence ID equality check | Implemented |
| Original Samachar trace continuity | Not demonstrated |
| Classical fallback evidence persistence | Verified in source |
| Verified live-QPU acceptance | Not demonstrated |
| Positive live-success contract test | Not identified |
| Production workflow caller | Not found in inspected Python code |
| Downstream result consumer | Not found in inspected Python code |
| Complete Samachar → QCG → consumer flow | UNVERIFIED |

## 6. Owner Actions

| Coordination | Required action |
|---|---|
| Ganesh and Quantum Bridge owner | Approve the versioned trace-correlation contract. |
| QCG owner | Confirm whether caller trace IDs should be preserved or represented through parent-child trace references. |
| Quantum Bridge and QCG owners | Approve the verified live-execution response and provenance contract. |
| Quantum Bridge owner | Implement positive and negative live-response contract tests after approval. |
| Samachar integration owner | Identify and validate the production workflow caller and downstream result consumer. |
| Audit owner | Review evidence and update the overall integration status only after the required acceptance evidence is available. |

## 7. Evidence References

- `unified_tools_backend/runtime/quantum_bridge_client.py`
- `unified_tools_backend/tests/test_quantum_bridge.py`
- QCG `web_server.py`, `/hybrid/submit` handler and response-envelope construction.
- QCG `hybrid_runtime_orchestrator.py`, `submit_workload()` trace generation.
- `evidence_packet/test_results/samachar_quantum_bridge_regression_result.txt`
- `evidence_packet/handover/samachar_qcg_audit_handover_2026-12-14.md`

## 8. Relationship to Previous Audit Evidence

This addendum supplements, and does not replace, the 14 December Samachar–QCG handover or the 15 December SVACS delivery assurance addendum.

The recorded test results refer to separate scopes and runs:

- 14 December Samachar Bridge and Guptachar handover: 22 passed.
- 16 December Samachar Quantum Bridge regression result: 19 passed, 0 failed, 1 deprecation warning.
- 15 December SVACS regression suite: 26 passed, 0 failed.

These counts must not be combined into a single test total.

## 9. Final Assessment

**Bridge source-level implementation:** Partially verified.

**Classical fallback and fail-closed behavior:** Regression-tested.

**Trace continuity:** Not demonstrated.

**Verified live quantum acceptance:** Not demonstrated.

**Downstream consumption:** Not demonstrated.

**Complete Samachar → QCG → result-consumer integration:** UNVERIFIED.

This addendum records source-inspection findings and test-coverage gaps. It does not claim a successful physical QPU run, production quantum delivery or complete end-to-end integration.
