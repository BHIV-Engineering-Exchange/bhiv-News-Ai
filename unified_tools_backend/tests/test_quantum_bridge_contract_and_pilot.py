"""Comprehensive WP-02 / WP-03 / WP-04 / WP-08 & 11-scenario contract test suite.

Covers:
- All 11 WP-02 QCG contract scenarios
- NEW-01 fail-closed Guptachar / missing classification / missing Classification key
- NEW-02 HTTP 200 BLOCKED never degrades to CLASSICAL_FALLBACK
- NEW-04 source_trace_id OutputStore record never overwritten
- NEW-09 all-negative signal ranking returns empty selection 0...0
- WP-04 decode_quantum_counts asymmetric bit ordering, infeasibility rejection,
  modal != optimal, independent objective recomputation, invalid count rejection
- WP-03 Claim-Conflict Resolution Pilot end-to-end (ConflictDetector -> graph ->
  QUBO -> exact baseline -> OpenQASM 3.0 -> QCG sim -> decode -> persist -> restart replay)
"""

from __future__ import annotations

import json
import httpx
import pytest

from quantum_bridge import (
    ExecutionState,
    FormulationError,
    QCGAuthError,
    QCGClient,
    QCGContractError,
    QCGHardwareBlockedError,
    QuantumBridgeRequest,
    QuantumBridgeService,
    SignalInput,
    build_maxcut_objective,
    build_partition_constraint,
    build_qubo_dict,
    decode_quantum_counts,
    formulate_claim_conflict_graph,
    solve_maxcut_baseline,
    solve_signal_ranking_exact,
    validate_qcg_response_envelope,
)
from runtime.output_store import OutputStore
from runtime.replay_store import ReplayStore


PUBLIC_CLS = {
    "route": "samachar",
    "sensitivity_level": "public",
    "is_sensitive": False,
    "truth_level": 3,
}


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    monkeypatch.setenv("SAMACHAR_REPLAY_DB_PATH", str(tmp_path / "replay_store.db"))
    monkeypatch.delenv("REPLAY_STORE_PATH", raising=False)
    monkeypatch.delenv("BUCKET_URL", raising=False)
    monkeypatch.delenv("CYBER_KAVACH_URL", raising=False)
    monkeypatch.setenv("QCG_ENABLE_QUANTUM_BRIDGE", "true")
    ReplayStore.clear()
    yield
    ReplayStore.clear()


def _base_qcg_ok(
    *,
    classification="QUANTUM_SIMULATED",
    execution_path="SIMULATED",
    counts=None,
    invocation_id="qcg-inv-100",
    evidence_trace_id="qcg-inv-100",
    parent_trace_id="SAM-QBG-PARENT",
    extra=None,
):
    resp = {"classification": classification, "execution_path": execution_path}
    if counts is not None:
        resp["orchestrator_result"] = {"classified_result": {"result_payload": {"counts": counts}}}
    if extra:
        resp.update(extra)
    ev = {"trace_id": evidence_trace_id}
    if parent_trace_id is not None:
        ev["parent_trace_id"] = parent_trace_id
        resp["parent_trace_id"] = parent_trace_id
    return {"status": "SUCCESS", "invocation_id": invocation_id, "response": resp, "evidence": ev}


# ---------------------------------------------------------------------------
# WP-02: All 11 QCG Contract Scenarios
# ---------------------------------------------------------------------------

def test_contract_01_classical_execution():
    verdict = validate_qcg_response_envelope(
        _base_qcg_ok(classification="CLASSICAL", execution_path="FALLBACK"),
        expected_parent_trace_id="SAM-QBG-PARENT",
    )
    assert verdict["execution_state"] == ExecutionState.CLASSICAL_FALLBACK.value
    assert verdict["is_simulator"] is False
    assert verdict["is_live_hardware"] is False


def test_contract_02_simulator_execution():
    for cls, path in (("QUANTUM_LOCAL", "LOCAL"), ("QUANTUM_SIMULATED", "SIMULATED")):
        verdict = validate_qcg_response_envelope(
            _base_qcg_ok(classification=cls, execution_path=path, counts={"0101": 60, "1010": 40}),
            expected_parent_trace_id="SAM-QBG-PARENT",
        )
        assert verdict["execution_state"] == ExecutionState.COMPLETED_SIMULATED.value
        assert verdict["is_simulator"] is True
        assert verdict["is_live_hardware"] is False


def test_contract_03_hybrid_execution():
    verdict = validate_qcg_response_envelope(
        _base_qcg_ok(classification="HYBRID", execution_path="SIMULATED", counts={"01": 50, "10": 50}),
        expected_parent_trace_id="SAM-QBG-PARENT",
    )
    assert verdict["execution_state"] == ExecutionState.COMPLETED_SIMULATED.value
    assert verdict["classification"] == "HYBRID"
    assert verdict["is_simulator"] is True
    assert verdict["is_live_hardware"] is False


def test_contract_04_hardware_metadata_verified_and_spoofed():
    good = _base_qcg_ok(
        classification="QUANTUM_LIVE",
        execution_path="LIVE",
        extra={
            "is_live_hardware": True,
            "backend_device": "ibm_sherbrooke",
            "job_id": "czlive999",
            "result_hash": "sha256:real",
            "counts": {"01": 50, "10": 50},
        },
    )
    verdict = validate_qcg_response_envelope(good, expected_parent_trace_id="SAM-QBG-PARENT", requires_live_hardware=True)
    assert verdict["execution_state"] == ExecutionState.COMPLETED_HARDWARE.value
    assert verdict["is_live_hardware"] is True

    spoofed = _base_qcg_ok(
        classification="QUANTUM_LIVE",
        execution_path="LIVE",
        extra={
            "is_live_hardware": True,
            "backend_device": "ibm_sherbrooke",
            "job_id": "aer-sim-1234",
            "result_hash": "sha256:fake",
            "counts": {"01": 50, "10": 50},
        },
    )
    with pytest.raises(QCGHardwareBlockedError):
        validate_qcg_response_envelope(spoofed, expected_parent_trace_id="SAM-QBG-PARENT", requires_live_hardware=True)


def test_contract_05_missing_evidence():
    payload = _base_qcg_ok(counts={"01": 100})
    payload["evidence"] = {}
    with pytest.raises(QCGContractError):
        validate_qcg_response_envelope(payload, expected_parent_trace_id="SAM-QBG-PARENT")


def test_contract_06_mismatched_trace():
    with pytest.raises(QCGContractError):
        validate_qcg_response_envelope(
            _base_qcg_ok(invocation_id="QCG-A", evidence_trace_id="QCG-B", counts={"01": 100}),
            expected_parent_trace_id="SAM-QBG-PARENT",
        )
    with pytest.raises(QCGContractError):
        validate_qcg_response_envelope(
            _base_qcg_ok(parent_trace_id="WRONG-PARENT", counts={"01": 100}),
            expected_parent_trace_id="SAM-QBG-PARENT",
        )


def test_contract_07_invalid_execution_mode():
    with pytest.raises(QCGContractError):
        validate_qcg_response_envelope(
            _base_qcg_ok(classification="QUANTUM_WARP", execution_path="MAGIC", counts={"01": 100}),
            expected_parent_trace_id="SAM-QBG-PARENT",
        )


def test_contract_08_malformed_json():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    client = QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(QCGContractError):
        client.submit_hybrid(workload_id="w1", qasm_payload="OPENQASM 3.0;", problem_size=2)


def test_contract_09_timeout_fallback_vs_blocked(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=OutputStore(str(tmp_path / "output")),
    )
    req_fb = QuantumBridgeRequest(
        workload_type="CLAIM_CONFLICT_MAXCUT",
        num_nodes=2,
        edges=[{"u": 0, "v": 1, "weight": 1.0}],
        classification=dict(PUBLIC_CLS),
        classical_fallback_acceptable=True,
    )
    res = service.execute(req_fb)
    assert res["execution_state"] == "CLASSICAL_FALLBACK"
    assert res["qcg"]["counts"] is None

    req_blk = req_fb.model_copy(update={"classical_fallback_acceptable": False})
    with pytest.raises(QCGHardwareBlockedError):
        service.execute(req_blk)


def test_contract_10_duplicate_submission_and_restart_sqlite_replay(tmp_path):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json=_base_qcg_ok(
                    parent_trace_id=sent["parent_trace_id"],
                    counts={"01": 60, "10": 40},
                ),
            )
        return httpx.Response(404)

    store = OutputStore(str(tmp_path / "output"))
    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=store,
    )
    req = QuantumBridgeRequest(
        workload_type="CLAIM_CONFLICT_MAXCUT",
        num_nodes=2,
        edges=[{"u": 0, "v": 1, "weight": 2.0}],
        shots=100,
        classification=dict(PUBLIC_CLS),
    )
    first = service.execute(req)
    assert first["replay"]["status"] == "MISS"
    assert calls == 4  # backends + validate + submit + cert(404)

    # Simulate process restart (SQLite WAL file persists across fresh instance)
    ReplayStore._records.clear()
    ReplayStore._loaded_path = None
    second = service.execute(req)
    assert second["replay"]["status"] == "HIT"
    assert second["trace_id"] == first["trace_id"]
    assert calls == 4


def test_contract_11_qcg_auth_failure_fails_closed():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "unauthorized"})

    client = QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(QCGAuthError):
        client.submit_hybrid(workload_id="w1", qasm_payload="OPENQASM 3.0;", problem_size=2)


# ---------------------------------------------------------------------------
# Security & Defect Regressions (NEW-01, NEW-02, NEW-09)
# ---------------------------------------------------------------------------

def test_new01_blocks_when_source_trace_and_classification_both_missing(tmp_path):
    service = QuantumBridgeService(output_store=OutputStore(str(tmp_path / "output")))
    with pytest.raises(PermissionError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                signals=[SignalInput(signal_id="A", weight=1.0), SignalInput(signal_id="B", weight=0.5)],
            )
        )


def test_new01_blocks_when_stored_source_lacks_classification_key(tmp_path):
    store = OutputStore(str(tmp_path / "output"))
    store.write_result(
        {"trace_id": "SAM-NOCLS-01", "summary": "missing classification key"},
        execution_id="exec-nocls",
        input_fingerprint="sha256:nocls",
    )
    service = QuantumBridgeService(output_store=store)
    with pytest.raises(PermissionError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                source_trace_id="SAM-NOCLS-01",
                signals=[SignalInput(signal_id="A", weight=1.0), SignalInput(signal_id="B", weight=0.5)],
            )
        )


def test_new02_http_200_blocked_never_falls_back():
    with pytest.raises(QCGHardwareBlockedError):
        validate_qcg_response_envelope(
            {
                "status": "SUCCESS",
                "invocation_id": "q1",
                "response": {"classification": "CLASSICAL", "execution_path": "BLOCKED", "error": "QPU quota exhausted"},
                "evidence": {"trace_id": "q1"},
            }
        )


def test_new09_all_negative_signal_ranking_returns_empty_set():
    res = solve_signal_ranking_exact(
        signals=[SignalInput(signal_id="S1", weight=-2.0), SignalInput(signal_id="S2", weight=-1.5)],
        correlations=[],
        allow_empty=True,
    )
    assert res["optimal_bitstring"] == "00"
    assert res["optimal_score"] == 0.0
    assert res["selected_signal_ids"] == []


# ---------------------------------------------------------------------------
# WP-04: Quantum Result Decoder Tests (asymmetric bit order, infeasibility)
# ---------------------------------------------------------------------------

def test_decoder_asymmetric_bit_order_reversal():
    """Raw Qiskit '1000' means q3=1,q2=0,q1=0,q0=0 -> domain '0001' -> x=(0,0,0,1)."""
    var_map = {i: {"claim_id": f"C{i}"} for i in range(4)}
    weights = (1.0, 2.0, 4.0, 100.0)
    decoded = decode_quantum_counts(
        counts={"1000": 70, "0001": 30},
        variable_map=var_map,
        objective_fn=lambda x: sum(w * b for w, b in zip(weights, x)),
        reverse_bitstring=True,
        classical_baseline={"optimal_objective": 107.0, "optimal_bitstrings": ["1111"]},
    )
    assert decoded["bit_order_correction"] == "reversed_qiskit_little_endian"
    best = decoded["best_sampled_feasible_solution"]
    assert best["raw_bitstring"] == "1000"
    assert best["domain_bitstring"] == "0001"
    assert best["assignment"] == [0, 0, 0, 1]
    assert best["objective_value"] == 100.0
    assert decoded["frequency_is_calibrated_confidence"] is False


def test_decoder_rejects_infeasible_modal_bitstring():
    var_map = {i: {"claim_id": f"C{i}"} for i in range(4)}
    decoded = decode_quantum_counts(
        counts={"1111": 800, "0101": 200, "1010": 24},
        variable_map=var_map,
        objective_fn=lambda x: float(sum(1 for u, v in [(0, 1), (1, 2), (2, 3), (3, 0)] if x[u] != x[v])),
        constraint_fn=lambda x: 0 < sum(x) < 4,
        reverse_bitstring=True,
        classical_baseline={"optimal_objective": 4.0, "optimal_bitstrings": ["0101", "1010"]},
    )
    # Modal bitstring is infeasible and MUST NOT be selected as best feasible!
    assert decoded["modal_bitstring"]["domain_bitstring"] == "1111"
    assert decoded["modal_bitstring"]["is_feasible"] is False
    assert decoded["best_sampled_feasible_solution"]["objective_value"] == 4.0
    assert decoded["best_sampled_feasible_solution"]["is_feasible"] is True
    assert decoded["infeasible_candidate_count"] == 1
    assert decoded["feasible_solution_probability"] == round(224 / 1024, 6)
    assert decoded["optimal_solution_probability"] == round(224 / 1024, 6)


def test_decoder_rejects_invalid_counts():
    var_map = {0: {"claim_id": "A"}, 1: {"claim_id": "B"}}
    for bad in ({}, {"0": 10}, {"01": -1}, {"01": True}, {"02": 5}):
        with pytest.raises(ValueError):
            decode_quantum_counts(bad, var_map, lambda x: 0.0)


# ---------------------------------------------------------------------------
# WP-03 + WP-04: End-to-End Claim-Conflict Resolution Pilot (2-4 qubits)
# ---------------------------------------------------------------------------

def test_pilot_claim_conflict_resolution_end_to_end_and_restart_replay(tmp_path):
    store = OutputStore(str(tmp_path / "output"))
    src_manifest = store.write_result(
        {
            "trace_id": "SAM-PILOT-SRC-01",
            "classification": dict(PUBLIC_CLS),
            "registry_reference_id": "REG-PORT-2026-01",
        },
        execution_id="exec-pilot-src",
        input_fingerprint="sha256:pilot-src",
    )

    claims = [
        {"event_id": "CLM-A", "status": "confirmed", "confirmed": True, "label": "Berth 3 reopened"},
        {"event_id": "CLM-B", "status": "suspended", "confirmed": False, "label": "Berth 3 still closed"},
        {"event_id": "CLM-C", "status": "confirmed", "confirmed": True, "label": "Operations normal"},
        {"event_id": "CLM-D", "status": "suspended", "confirmed": False, "label": "Port halted"},
    ]

    # Pre-check formulation independently
    form = formulate_claim_conflict_graph(claims=claims, registry_reference_id="REG-PORT-2026-01")
    assert form["num_nodes"] == 4
    assert len(form["edges"]) == 4  # bipartite conflict graph (A,C) vs (B,D)
    assert form["classical_baseline"]["optimal_bitstrings"] == ["0101", "1010"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            assert sent["problem_size"] == 4
            assert "OPENQASM 3.0;" in sent["workload"]["qasm_payload"]
            return httpx.Response(
                200,
                json=_base_qcg_ok(
                    classification="QUANTUM_LOCAL",
                    execution_path="LOCAL",
                    parent_trace_id=sent["parent_trace_id"],
                    counts={"1010": 280, "0101": 275, "0000": 60, "1100": 409},
                ),
            )
        if request.url.path.startswith("/evidence/certificate/"):
            return httpx.Response(200, json={"trace_id": "qcg-inv-100", "merkle_root": "0xabc"})
        return httpx.Response(404)

    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=store,
    )
    req = QuantumBridgeRequest(
        workload_type="CLAIM_CONFLICT_MAXCUT",
        source_trace_id="SAM-PILOT-SRC-01",
        claims=claims,
        registry_reference_id="REG-PORT-2026-01",
        shots=1024,
        seed=42,
        classification=dict(PUBLIC_CLS),
    )
    result = service.execute(req)

    assert result["execution_state"] == "COMPLETED_SIMULATED"
    assert result["lifecycle_state"] == "COMPLETED"
    assert result["source_trace_id"] == "SAM-PILOT-SRC-01"
    assert result["trace_id"].startswith("SAM-QBG-")
    assert result["qcg"]["is_simulator"] is True
    assert result["qcg"]["is_live_hardware"] is False
    assert result["trace_correlation_verified"] is True
    assert result["parent_trace_correlation"] == "VERIFIED"

    # Decoded checks: modal '1100' is NOT optimal; '1010' / '0101' ARE optimal!
    dec = result["decoded_result"]
    assert dec["modal_bitstring"]["raw_bitstring"] == "1100"
    assert dec["best_sampled_feasible_solution"]["objective_value"] == dec["exact_classical_optimum"]
    assert dec["matches_classical_optimum"] is True
    assert dec["infeasible_candidate_count"] == 1  # '0000' rejected!
    assert dec["frequency_is_calibrated_confidence"] is False

    # Meaningful intelligence summary separating A+C vs B+D
    summary = result["intelligence_summary"]
    ids_a = {c["claim_id"] for c in summary["partition_a_claims"]}
    ids_b = {c["claim_id"] for c in summary["partition_b_claims"]}
    assert {frozenset(ids_a), frozenset(ids_b)} == {
        frozenset({"CLM-A", "CLM-C"}),
        frozenset({"CLM-B", "CLM-D"}),
    }

    # Source record immutable (NEW-04)
    _, src_after = store.read_by_trace_id("SAM-PILOT-SRC-01")
    assert src_after["output_sha256"] == src_manifest["output_sha256"]

    # Restart retrieval from SQLite ReplayStore + OutputStore
    ReplayStore._records.clear()
    ReplayStore._loaded_path = None
    replayed = service.execute(req)
    assert replayed["replay"]["status"] == "HIT"
    assert replayed["trace_id"] == result["trace_id"]
    persisted, _ = store.read_by_trace_id(result["trace_id"])
    assert persisted["decoded_result"]["exact_classical_optimum"] == dec["exact_classical_optimum"]


# ---------------------------------------------------------------------------
# WK-TAN-03 Day 3 Targeted Local Coverage (#9, #10, #12, #13, #14, #15, #26)
# ---------------------------------------------------------------------------

def _eval_qubo_energy(qubo: dict, assignment: tuple[int, ...]) -> float:
    energy = float(qubo["constant"])
    for key, coeff in qubo["upper_triangular"].items():
        u_str, v_str = key.split(",")
        u, v = int(u_str), int(v_str)
        energy += float(coeff) * assignment[u] * assignment[v]
    return energy


def test_qubo_energy_equivalence_and_anchor_constraints():
    """#9: Exhaustive E_QUBO(x) == -Cut(x) for all 2^4 states plus anchor checks."""
    edges = [
        {"u": 0, "v": 1, "weight": 3.0},
        {"u": 1, "v": 2, "weight": 1.5},
        {"u": 2, "v": 3, "weight": 5.0},
        {"u": 0, "v": 3, "weight": 2.0},
    ]
    qubo = build_qubo_dict(4, edges)
    objective_fn = build_maxcut_objective(edges)

    assert qubo["sense"] == "minimize"
    assert qubo["constant"] == 0.0
    assert qubo["num_variables"] == 4
    for key in qubo["upper_triangular"]:
        u_str, v_str = key.split(",")
        assert int(u_str) <= int(v_str), f"Non-upper-triangular QUBO key: {key}"

    for mask in range(1 << 4):
        assignment = tuple((mask >> idx) & 1 for idx in range(4))
        qubo_energy = _eval_qubo_energy(qubo, assignment)
        cut_value = objective_fn(assignment)
        assert abs(qubo_energy - (-cut_value)) <= 1e-9, (
            f"Mismatch at x={assignment}: E_QUBO={qubo_energy}, -Cut={-cut_value}"
        )

    constraint_fn = build_partition_constraint(
        4,
        require_non_trivial_partition=True,
        anchor_constraints={0: 0, 3: 1},
    )
    assert constraint_fn((0, 0, 0, 0)) is False  # trivial
    assert constraint_fn((1, 1, 1, 1)) is False  # trivial + violates anchor 0
    assert constraint_fn((1, 0, 1, 0)) is False  # violates both anchors
    assert constraint_fn((0, 1, 0, 0)) is False  # violates anchor 3
    assert constraint_fn((0, 1, 0, 1)) is True
    assert constraint_fn((0, 0, 1, 1)) is True

    with pytest.raises(FormulationError):
        build_partition_constraint(4, anchor_constraints={4: 0})
    with pytest.raises(FormulationError):
        build_partition_constraint(4, anchor_constraints={0: 2})


def test_solve_maxcut_baseline_weighted_asymmetric_ties_and_infeasible_anchors():
    """#10: Weighted asymmetric MaxCut baseline, ties, tie-breaking, and infeasible anchors."""
    edges = [
        {"u": 0, "v": 1, "weight": 5.0},
        {"u": 1, "v": 2, "weight": 2.0},
        {"u": 2, "v": 3, "weight": 7.0},
    ]
    base_first = solve_maxcut_baseline(num_nodes=4, edges=edges, require_non_trivial_partition=True)
    base_second = solve_maxcut_baseline(num_nodes=4, edges=edges, require_non_trivial_partition=True)
    assert base_first == base_second  # reproducible
    assert base_first["optimal_objective"] == 14.0
    assert base_first["optimal_bitstrings"] == ["0101", "1010"]
    assert base_first["best_bitstring"] == "0101"
    assert base_first["feasible_count"] == 14
    assert base_first["total_states"] == 16

    allow_trivial = solve_maxcut_baseline(num_nodes=4, edges=edges, require_non_trivial_partition=False)
    assert allow_trivial["feasible_count"] == 16
    assert allow_trivial["optimal_objective"] == 14.0

    anchored = solve_maxcut_baseline(
        num_nodes=4,
        edges=edges,
        require_non_trivial_partition=True,
        anchor_constraints={0: 0},
    )
    assert anchored["optimal_bitstrings"] == ["0101"]
    assert anchored["best_bitstring"] == "0101"
    assert anchored["optimal_objective"] == 14.0
    assert anchored["feasible_count"] == 7

    infeasible = solve_maxcut_baseline(
        num_nodes=4,
        edges=edges,
        require_non_trivial_partition=True,
        anchor_constraints={0: 1, 1: 1, 2: 1, 3: 1},
    )
    assert infeasible["feasible_count"] == 0
    assert infeasible["total_states"] == 16
    assert infeasible["optimal_objective"] is None
    assert infeasible["optimal_bitstrings"] == []
    assert infeasible["best_bitstring"] is None
    assert infeasible["cut_value"] is None


def test_decoder_asymmetric_4q_qubo_bit_order_and_double_reversal_sensitivity():
    """#12: Asymmetric 4-qubit QUBO bit-order reversal (single vs unchanged vs double reversal)."""
    edges = [
        {"u": 0, "v": 1, "weight": 1.0},
        {"u": 1, "v": 2, "weight": 2.0},
        {"u": 2, "v": 3, "weight": 10.0},
        {"u": 0, "v": 3, "weight": 4.0},
    ]
    qubo = build_qubo_dict(4, edges)
    objective_fn = build_maxcut_objective(edges)
    var_map = {i: {"claim_id": f"Q{i}"} for i in range(4)}

    # Domain x=(0,0,0,1) cuts (2,3)=10 + (0,3)=4 = 14.0; x=(1,0,0,0) cuts (0,1)=1 + (0,3)=4 = 5.0
    assert _eval_qubo_energy(qubo, (0, 0, 0, 1)) == -14.0
    assert _eval_qubo_energy(qubo, (1, 0, 0, 0)) == -5.0

    # Case A: raw Qiskit little-endian '1000' represents domain '0001' (x=(0,0,0,1))
    decoded_le = decode_quantum_counts(
        counts={"1000": 80, "0001": 20},
        variable_map=var_map,
        objective_fn=objective_fn,
        reverse_bitstring=True,
    )
    assert decoded_le["bit_order_correction"] == "reversed_qiskit_little_endian"
    assert decoded_le["modal_bitstring"]["raw_bitstring"] == "1000"
    assert decoded_le["modal_bitstring"]["domain_bitstring"] == "0001"
    assert decoded_le["best_sampled_feasible_solution"]["assignment"] == [0, 0, 0, 1]
    assert decoded_le["best_sampled_feasible_solution"]["objective_value"] == 14.0

    # Case B: counts already in domain order with reverse_bitstring=False stay unchanged
    decoded_domain = decode_quantum_counts(
        counts={"0001": 80, "1000": 20},
        variable_map=var_map,
        objective_fn=objective_fn,
        reverse_bitstring=False,
    )
    assert decoded_domain["bit_order_correction"] == "unchanged"
    assert decoded_domain["modal_bitstring"]["domain_bitstring"] == "0001"
    assert decoded_domain["best_sampled_feasible_solution"]["objective_value"] == 14.0

    # Case C: accidental double reversal (domain-ordered counts passed to reverse_bitstring=True)
    # mis-maps modal '0001' -> '1000' (objective 5.0 instead of 14.0), proving WK-GAN-01 must
    # explicitly declare its endianness contract before service-level reversal is changed.
    decoded_double_rev = decode_quantum_counts(
        counts={"0001": 80, "1000": 20},
        variable_map=var_map,
        objective_fn=objective_fn,
        reverse_bitstring=True,
    )
    assert decoded_double_rev["modal_bitstring"]["domain_bitstring"] == "1000"
    assert decoded_double_rev["modal_bitstring"]["objective_value"] == 5.0


def test_service_ignores_poisoned_precomputed_qcg_energy_and_recomputes(tmp_path):
    """#13: Poisoned precomputed QCG energy/cut fields are ignored; objective is recomputed."""
    edges = [
        {"u": 0, "v": 1, "weight": 1.0},
        {"u": 1, "v": 2, "weight": 1.0},
        {"u": 2, "v": 3, "weight": 1.0},
        {"u": 0, "v": 3, "weight": 1.0},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            payload = _base_qcg_ok(
                classification="QUANTUM_SIMULATED",
                execution_path="SIMULATED",
                parent_trace_id=sent["parent_trace_id"],
                # '1010' -> domain '0101' (cut 4.0); '1100' -> domain '0011' (cut 2.0)
                counts={"1010": 60, "1100": 40},
                extra={
                    "energy": -99999.0,
                    "cut_value": 999.0,
                    "objective_value": 999.0,
                    "optimal_objective": 999.0,
                    "approximation_ratio": 99.0,
                },
            )
            payload["response"]["orchestrator_result"]["classified_result"]["result_payload"].update(
                {"energy": -99999.0, "cut_value": 999.0, "objective_value": 999.0}
            )
            return httpx.Response(200, json=payload)
        return httpx.Response(404)

    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=OutputStore(str(tmp_path / "output")),
    )
    req = QuantumBridgeRequest(
        workload_type="CLAIM_CONFLICT_MAXCUT",
        num_nodes=4,
        edges=edges,
        shots=100,
        seed=7,
        classification=dict(PUBLIC_CLS),
    )
    result = service.execute(req)
    dec = result["decoded_result"]
    assert dec["exact_classical_optimum"] == 4.0
    assert dec["best_sampled_feasible_solution"]["objective_value"] == 4.0
    assert dec["expected_objective"] == 3.2
    assert dec["expected_feasible_objective"] == 3.2
    assert dec["approximation_ratio"] == 0.8
    assert dec["feasible_solution_probability"] == 1.0
    assert dec["optimal_solution_probability"] == 0.6
    assert dec["gap_to_classical_optimum"] == 0.0
    assert dec["matches_classical_optimum"] is True
    summary = result["intelligence_summary"]
    assert summary["best_sampled_objective"] == 4.0
    assert summary["exact_classical_optimum"] == 4.0
    assert summary["matches_classical_optimum"] is True
    for poisoned in ("-99999.0", "999.0", "99.0"):
        assert poisoned not in json.dumps(dec)
        assert poisoned not in json.dumps(result["classical_baseline"])
        assert poisoned not in json.dumps(summary)


def test_decoder_all_shots_infeasible_fabricates_no_solution():
    """#14: When every sampled shot violates constraints, no feasible solution is fabricated."""
    var_map = {i: {"claim_id": f"C{i}"} for i in range(4)}
    edges = [
        {"u": 0, "v": 1, "weight": 1.0},
        {"u": 1, "v": 2, "weight": 1.0},
        {"u": 2, "v": 3, "weight": 1.0},
        {"u": 0, "v": 3, "weight": 1.0},
    ]
    decoded = decode_quantum_counts(
        counts={"0000": 600, "1111": 424},
        variable_map=var_map,
        objective_fn=build_maxcut_objective(edges),
        constraint_fn=build_partition_constraint(4, require_non_trivial_partition=True),
        reverse_bitstring=True,
        classical_baseline={"optimal_objective": 4.0, "optimal_bitstrings": ["0101", "1010"]},
        maximize=True,
    )
    assert decoded["best_sampled_feasible_solution"] is None
    assert decoded["expected_feasible_objective"] is None
    assert decoded["feasible_candidate_count"] == 0
    assert decoded["infeasible_candidate_count"] == 2
    assert decoded["feasible_candidates"] == []
    assert decoded["feasible_solution_probability"] == 0.0
    assert decoded["optimal_solution_probability"] == 0.0
    assert decoded["matches_classical_optimum"] is None
    assert decoded["gap_to_classical_optimum"] is None
    assert decoded["modal_bitstring"]["domain_bitstring"] == "0000"
    assert decoded["modal_bitstring"]["is_feasible"] is False
    assert decoded["expected_objective"] == 0.0


def test_service_preserves_raw_counts_verbatim_through_decode_and_persistence(tmp_path):
    """#15: Raw counts preserve exact dictionary equality and key insertion order post-persist."""
    raw_input_counts = {"1000": 70, "0110": 20, "0000": 10}
    edges = [
        {"u": 0, "v": 1, "weight": 1.0},
        {"u": 1, "v": 2, "weight": 2.0},
        {"u": 2, "v": 3, "weight": 10.0},
        {"u": 0, "v": 3, "weight": 4.0},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json=_base_qcg_ok(
                    classification="QUANTUM_SIMULATED",
                    execution_path="SIMULATED",
                    parent_trace_id=sent["parent_trace_id"],
                    counts=dict(raw_input_counts),
                ),
            )
        return httpx.Response(404)

    store = OutputStore(str(tmp_path / "output"))
    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=store,
    )
    req = QuantumBridgeRequest(
        workload_type="CLAIM_CONFLICT_MAXCUT",
        num_nodes=4,
        edges=edges,
        shots=100,
        seed=42,
        classification=dict(PUBLIC_CLS),
    )
    result = service.execute(req)
    assert result["qcg"]["counts"] == raw_input_counts
    assert result["qcg"]["raw_counts_preserved"] == raw_input_counts
    assert result["decoded_result"]["raw_counts"] == raw_input_counts
    assert list(result["decoded_result"]["raw_counts"].items()) == list(raw_input_counts.items())
    assert result["decoded_result"]["infeasible_candidate_count"] == 1  # '0000' kept in raw_counts

    persisted, _ = store.read_by_trace_id(result["trace_id"])
    assert persisted["qcg"]["counts"] == raw_input_counts
    assert persisted["qcg"]["raw_counts_preserved"] == raw_input_counts
    assert persisted["decoded_result"]["raw_counts"] == raw_input_counts
    assert list(persisted["decoded_result"]["raw_counts"].items()) == list(raw_input_counts.items())


def test_completed_simulated_status_and_result_endpoints_contract(tmp_path, monkeypatch):
    """#26: Verify /status contract and /bridge/{trace_id} decoded summary on COMPLETED_SIMULATED."""
    from datetime import datetime, timedelta, timezone
    import jwt
    from fastapi.testclient import TestClient
    import main
    from auth.bhiv_auth import get_jwt_secret

    store = OutputStore(str(tmp_path / "output"))
    src_trace_id = "SAM-STATUS-SRC-01"
    store.write_result(
        {
            "trace_id": src_trace_id,
            "classification": dict(PUBLIC_CLS),
            "registry_reference_id": "REG-STATUS-2026-01",
        },
        execution_id="exec-status-src",
        input_fingerprint="sha256:status-src",
    )

    counts = {"1010": 280, "0101": 275, "0000": 60, "1100": 409}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json=_base_qcg_ok(
                    classification="QUANTUM_SIMULATED",
                    execution_path="SIMULATED",
                    parent_trace_id=sent["parent_trace_id"],
                    counts=dict(counts),
                ),
            )
        if request.url.path.startswith("/evidence/certificate/"):
            return httpx.Response(200, json={"trace_id": "qcg-inv-100", "merkle_root": "0xabc"})
        return httpx.Response(404)

    def _service_factory():
        return QuantumBridgeService(
            qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
            output_store=store,
        )

    monkeypatch.setattr(main, "QuantumBridgeService", _service_factory)
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "user_id": "usr_status_01",
            "email": "tanishka@blackholeinfiverse.com",
            "isGuest": False,
            "allowedApps": ["samachar"],
            "lifecycle_status": "ACTIVE",
            "exp": now + timedelta(minutes=15),
        },
        get_jwt_secret(),
        algorithm="HS256",
    )
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(main.app)

    submit_res = client.post(
        "/api/v1/quantum/bridge",
        json={
            "workload_type": "CLAIM_CONFLICT_MAXCUT",
            "source_trace_id": src_trace_id,
            "registry_reference_id": "REG-STATUS-2026-01",
            "claims": [
                {"event_id": "CLM-A", "status": "confirmed", "confirmed": True, "label": "Berth 3 reopened"},
                {"event_id": "CLM-B", "status": "suspended", "confirmed": False, "label": "Berth 3 still closed"},
                {"event_id": "CLM-C", "status": "confirmed", "confirmed": True, "label": "Operations normal"},
                {"event_id": "CLM-D", "status": "suspended", "confirmed": False, "label": "Port halted"},
            ],
            "shots": 1024,
            "seed": 42,
            "classification": dict(PUBLIC_CLS),
        },
        headers=headers,
    )
    assert submit_res.status_code == 200, submit_res.text
    trace_id = submit_res.json()["trace_id"]

    # WP-07 /status endpoint: exact documented 9-key status contract (no decoded_result)
    status_res = client.get(f"/api/v1/quantum/bridge/{trace_id}/status", headers=headers)
    assert status_res.status_code == 200, status_res.text
    status_body = status_res.json()
    expected_status_keys = {
        "trace_id",
        "source_trace_id",
        "parent_trace_id",
        "qcg_trace_id",
        "lifecycle_state",
        "execution_state",
        "is_simulator",
        "is_live_hardware",
        "updated_at",
    }
    assert set(status_body.keys()) == expected_status_keys
    assert status_body["trace_id"] == trace_id
    assert status_body["source_trace_id"] == src_trace_id
    assert status_body["parent_trace_id"] == trace_id
    assert status_body["qcg_trace_id"] == "qcg-inv-100"
    assert status_body["lifecycle_state"] == "COMPLETED"
    assert status_body["execution_state"] == "COMPLETED_SIMULATED"
    assert status_body["is_simulator"] is True
    assert status_body["is_live_hardware"] is False
    parsed_updated_at = datetime.fromisoformat(status_body["updated_at"].replace("Z", "+00:00"))
    assert parsed_updated_at.tzinfo is not None
    assert "decoded_result" not in status_body

    # Full retrieval endpoint: carries exact decoded_result summary fields and raw_counts_preserved
    result_res = client.get(f"/api/v1/quantum/bridge/{trace_id}", headers=headers)
    assert result_res.status_code == 200, result_res.text
    full = result_res.json()["result"]
    assert full["execution_state"] == "COMPLETED_SIMULATED"
    assert full["qcg"]["raw_counts_preserved"] == counts
    dec = full["decoded_result"]
    assert dec["bit_order_correction"] == "reversed_qiskit_little_endian"
    assert dec["raw_counts"] == counts
    # 4 contradicting pairs * 3.8 = 15.2 exact optimum; 1100 -> 0011 cuts 2 pairs = 7.6; 0000 infeasible
    assert dec["exact_classical_optimum"] == 15.2
    assert dec["best_sampled_feasible_solution"]["objective_value"] == 15.2
    assert dec["best_sampled_feasible_solution"]["assignment"] == [0, 1, 0, 1]
    assert dec["modal_bitstring"]["raw_bitstring"] == "1100"
    assert dec["modal_bitstring"]["objective_value"] == 7.6
    assert dec["expected_objective"] == round((555 * 15.2 + 409 * 7.6) / 1024, 6)
    assert dec["expected_feasible_objective"] == round((555 * 15.2 + 409 * 7.6) / 964, 6)
    assert dec["approximation_ratio"] == round(((555 * 15.2 + 409 * 7.6) / 1024) / 15.2, 6)
    assert dec["feasible_solution_probability"] == round(964 / 1024, 6)
    assert dec["optimal_solution_probability"] == round(555 / 1024, 6)
    assert dec["matches_classical_optimum"] is True
    assert dec["gap_to_classical_optimum"] == 0.0
    assert dec["frequency_is_calibrated_confidence"] is False
    summary = full["intelligence_summary"]
    assert summary["best_sampled_objective"] == 15.2
    assert summary["exact_classical_optimum"] == 15.2
    assert summary["matches_classical_optimum"] is True
    ids_a = {c["claim_id"] for c in summary["partition_a_claims"]}
    ids_b = {c["claim_id"] for c in summary["partition_b_claims"]}
    assert {frozenset(ids_a), frozenset(ids_b)} == {
        frozenset({"CLM-A", "CLM-C"}),
        frozenset({"CLM-B", "CLM-D"}),
    }


def test_service_raw_qcg_counts_use_single_reversal_without_speculative_fields(tmp_path):
    """
    WK-TAN-03: Current QCG /hybrid/submit responses emit raw Qiskit little-endian counts.
    Verify QuantumBridgeService preserves reverse_bitstring=True across both MaxCut and
    SAMACHAR_SIGNAL_RANKING paths and preserves raw counts verbatim.

    Note: Validation against the shared wk_tan_03_4q_asymmetric_vector.json
    (1010 at -8.0 vs 0101 at -1.0) remains BLOCKED until that JSON is available.
    """
    edges = [
        {"u": 0, "v": 1, "weight": 1.0},
        {"u": 1, "v": 2, "weight": 2.0},
        {"u": 2, "v": 3, "weight": 10.0},
        {"u": 0, "v": 3, "weight": 4.0},
    ]
    raw_counts = {"1000": 80, "0001": 20}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(
                200,
                json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]},
            )
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True})
        if request.url.path == "/hybrid/submit":
            sent = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                200,
                json=_base_qcg_ok(
                    classification="QUANTUM_SIMULATED",
                    execution_path="SIMULATED",
                    parent_trace_id=sent["parent_trace_id"],
                    counts=dict(raw_counts),
                ),
            )
        return httpx.Response(404)

    service = QuantumBridgeService(
        qcg_client=QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler))),
        output_store=OutputStore(str(tmp_path / "output")),
    )

    maxcut_result = service.execute(
        QuantumBridgeRequest(
            workload_type="CLAIM_CONFLICT_MAXCUT",
            num_nodes=4,
            edges=edges,
            shots=100,
            seed=42,
            classification=dict(PUBLIC_CLS),
        )
    )
    dec_maxcut = maxcut_result["decoded_result"]
    assert dec_maxcut["bit_order_correction"] == "reversed_qiskit_little_endian"
    assert dec_maxcut["raw_counts"] == raw_counts
    assert dec_maxcut["modal_bitstring"]["raw_bitstring"] == "1000"
    assert dec_maxcut["modal_bitstring"]["domain_bitstring"] == "0001"
    assert dec_maxcut["best_sampled_feasible_solution"]["assignment"] == [0, 0, 0, 1]
    assert dec_maxcut["best_sampled_feasible_solution"]["objective_value"] == 14.0

    # SAMACHAR_SIGNAL_RANKING path (service.py:321) also decodes raw Qiskit little-endian once
    ranking_signals = [
        SignalInput(signal_id="S0", weight=1.0),
        SignalInput(signal_id="S1", weight=2.0),
        SignalInput(signal_id="S2", weight=4.0),
        SignalInput(signal_id="S3", weight=100.0),
    ]
    ranking_result = service.execute(
        QuantumBridgeRequest(
            workload_type="SAMACHAR_SIGNAL_RANKING",
            signals=ranking_signals,
            shots=100,
            seed=42,
            classification=dict(PUBLIC_CLS),
        )
    )
    dec_rank = ranking_result["decoded_result"]
    assert dec_rank["bit_order_correction"] == "reversed_qiskit_little_endian"
    assert dec_rank["raw_counts"] == raw_counts
    assert dec_rank["modal_bitstring"]["raw_bitstring"] == "1000"
    assert dec_rank["modal_bitstring"]["domain_bitstring"] == "0001"
    assert dec_rank["best_sampled_feasible_solution"]["assignment"] == [0, 0, 0, 1]
    assert dec_rank["best_sampled_feasible_solution"]["objective_value"] == 100.0
