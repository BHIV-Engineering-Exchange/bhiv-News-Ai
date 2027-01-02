from datetime import datetime, timedelta, timezone
import json
import jwt
import httpx
import pytest
from fastapi.testclient import TestClient

import main
from auth.bhiv_auth import get_jwt_secret
from quantum_bridge import (
    BRIDGE_SCHEMA_VERSION,
    EligibilityGate,
    QCGAuthError,
    QCGClient,
    QCGHardwareBlockedError,
    QCGValidationError,
    QuantumBridgeRequest,
    QuantumBridgeService,
    SignalCorrelation,
    SignalInput,
    TranslationError,
    WorkloadTranslator,
)
from runtime.output_store import OutputStore
from runtime.replay_store import ReplayStore


PUBLIC_CLASSIFICATION = {
    "route": "samachar",
    "sensitivity_level": "public",
    "is_sensitive": False,
    "truth_level": 2,
}


def _make_token(
    *,
    is_guest: bool = False,
    allowed_apps=None,
    lifecycle_status: str = "ACTIVE",
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": "guest_qbg" if is_guest else "usr_qbg_01",
        "email": None if is_guest else "ganesh@blackholeinfiverse.com",
        "isGuest": is_guest,
        "allowedApps": ["samachar"] if allowed_apps is None else allowed_apps,
        "lifecycle_status": lifecycle_status,
        "exp": now + timedelta(minutes=15),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def _sample_signals():
    return [
        SignalInput(signal_id="SIG-01", label="Port congestion", weight=0.9),
        SignalInput(signal_id="SIG-02", label="AIS dark gap", weight=0.75),
        SignalInput(signal_id="SIG-03", label="Weather advisory", weight=0.4),
    ]


def _store_public_source(output_store: OutputStore, trace_id: str = "SAM-CLASSICAL-01") -> dict:
    return output_store.write_result(
        {
            "trace_id": trace_id,
            "classification": dict(PUBLIC_CLASSIFICATION),
            "summary": "Public maritime logistics report",
        },
        execution_id=f"exec-{trace_id}",
        input_fingerprint=f"sha256:{trace_id}",
    )


@pytest.fixture(autouse=True)
def _isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setenv("REPLAY_STORE_PATH", str(tmp_path / "replay_store.json"))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    monkeypatch.setenv("QCG_ENABLE_QUANTUM_BRIDGE", "true")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "quantum_test.db"))
    ReplayStore.clear()
    yield
    ReplayStore.clear()


def test_qcg_client_never_defaults_to_localhost_8000(monkeypatch):
    monkeypatch.delenv("QCG_BASE_URL", raising=False)
    client = QCGClient()
    assert client.base_url == "https://qsutra.blackholeinfiverse.com"

    monkeypatch.setenv("QCG_BASE_URL", "   ")
    assert QCGClient().base_url == "https://qsutra.blackholeinfiverse.com"


def test_eligibility_gate_classical_first_rules(monkeypatch):
    req = QuantumBridgeRequest(
        workload_type="SAMACHAR_SIGNAL_RANKING",
        signals=_sample_signals(),
        classification=dict(PUBLIC_CLASSIFICATION),
    )
    ok = EligibilityGate.evaluate(req)
    assert ok.eligible is True
    assert ok.estimated_qubits == 3
    assert ok.stay_on_classical_path is False

    unsupported = EligibilityGate.evaluate(
        QuantumBridgeRequest(workload_type="FULL_NEWS_SUMMARIZATION", signals=_sample_signals())
    )
    assert unsupported.eligible is False
    assert unsupported.stay_on_classical_path is True

    oversized_signals = [SignalInput(signal_id=f"SIG-{i}", weight=0.5) for i in range(5)]
    oversized = EligibilityGate.evaluate(
        QuantumBridgeRequest(workload_type="SAMACHAR_SIGNAL_RANKING", signals=oversized_signals)
    )
    assert oversized.eligible is False
    assert oversized.estimated_qubits == 5

    monkeypatch.setenv("QCG_ENABLE_QUANTUM_BRIDGE", "false")
    disabled = EligibilityGate.evaluate(req)
    assert disabled.eligible is False
    assert "disabled" in disabled.reason.lower()


def test_translator_produces_deterministic_openqasm3():
    req = QuantumBridgeRequest(
        workload_type="SAMACHAR_SIGNAL_RANKING",
        signals=_sample_signals(),
        correlations=[SignalCorrelation(source_index=0, target_index=1, coupling=0.6)],
        shots=1024,
        classification=dict(PUBLIC_CLASSIFICATION),
    )
    first = WorkloadTranslator.translate(req)
    second = WorkloadTranslator.translate(req)

    assert first.bridge_schema_version == BRIDGE_SCHEMA_VERSION == "1.0.0"
    assert first.workload_id == second.workload_id
    assert first.qasm_payload == second.qasm_payload
    assert first.num_qubits == 3
    assert first.circuit_format == "OPENQASM_3"
    assert first.qasm_payload.startswith("OPENQASM 3.0;")
    assert "qubit[3] q;" in first.qasm_payload
    assert "c = measure q;" in first.qasm_payload

    with pytest.raises(TranslationError):
        WorkloadTranslator.translate(
            QuantumBridgeRequest(workload_type="EXPLICIT_OPENQASM", qasm_payload="   ")
        )


def test_end_to_end_qcg_execution_certificate_and_persistence(tmp_path):
    seen_calls = []
    output_store = OutputStore(str(tmp_path / "output"))
    src_manifest = _store_public_source(output_store, "SAM-CLASSICAL-01")

    def handler(request: httpx.Request) -> httpx.Response:
        seen_calls.append((request.method, request.url.path))
        if request.url.path == "/quantum/backends":
            return httpx.Response(
                200,
                json={
                    "backends": [
                        {"name": "aer_simulator", "provider": "aer", "is_simulator": True, "available": True},
                        {"name": "ibm_brisbane", "provider": "ibm_runtime", "is_simulator": False, "available": False},
                    ]
                },
            )
        if request.url.path == "/quantum/validate":
            body = json.loads(request.content.decode("utf-8"))
            assert body["circuit_format"] == "OPENQASM_3"
            assert "OPENQASM 3.0;" in body["qasm_payload"]
            return httpx.Response(200, json={"valid": True, "errors": []})
        if request.url.path == "/hybrid/submit":
            body = json.loads(request.content.decode("utf-8"))
            assert body["workload_type"] == "QUANTUM"
            assert body["problem_size"] == 3
            assert body["shots"] == 1024
            assert body["target_backend"] == "aer_simulator"
            assert body["parent_trace_id"].startswith("SAM-QBG-")
            assert body["workload"]["trace_id"] == body["parent_trace_id"]
            # Real QCG /hybrid/submit invariant: invocation_id == evidence.trace_id
            return httpx.Response(
                200,
                json={
                    "invocation_id": "qcg-trace-001",
                    "status": "SUCCESS",
                    "trust_method": "CLASSICAL",
                    "response": {
                        "classification": "QUANTUM_SIMULATED",
                        "execution_path": "SIMULATED",
                        "provider_id": "aer",
                        "parent_trace_id": body["parent_trace_id"],
                        "result_hash": "sha256:qcg-result-abc",
                        "orchestrator_result": {
                            "classified_result": {
                                "result_payload": {
                                    "counts": {"110": 612, "100": 412}
                                }
                            }
                        },
                    },
                    "evidence": {
                        "trace_id": "qcg-trace-001",
                        "parent_trace_id": body["parent_trace_id"],
                        "merkle_root": "0xmerkle123",
                        "evidence_chain_head": "0xhead456",
                    },
                },
            )
        if request.url.path == "/evidence/certificate/qcg-trace-001":
            return httpx.Response(
                200,
                json={
                    "trace_id": "qcg-trace-001",
                    "merkle_root": "0xmerkle123",
                    "evidence_chain_head": "0xhead456",
                    "signature": "ecdsa:sig-xyz",
                },
            )
        return httpx.Response(404, json={"detail": "unexpected route"})

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    qcg_client = QCGClient(base_url="https://qsutra.blackholeinfiverse.com", http_client=mock_http)
    service = QuantumBridgeService(qcg_client=qcg_client, output_store=output_store)

    req = QuantumBridgeRequest(
        workload_type="SAMACHAR_SIGNAL_RANKING",
        signals=_sample_signals(),
        source_trace_id="SAM-CLASSICAL-01",
        classification=dict(PUBLIC_CLASSIFICATION),
    )
    result = service.execute(req)

    assert seen_calls == [
        ("GET", "/quantum/backends"),
        ("POST", "/quantum/validate"),
        ("POST", "/hybrid/submit"),
        ("GET", "/evidence/certificate/qcg-trace-001"),
    ]
    assert result["bridge_status"] == "COMPLETED_SIMULATED"
    assert result["execution_state"] == "COMPLETED_SIMULATED"
    assert result["lifecycle_state"] == "COMPLETED"
    assert result["qcg"]["invocation_id"] == "qcg-trace-001"
    assert result["qcg"]["classification"] == "QUANTUM_SIMULATED"
    assert result["qcg"]["execution_path"] == "SIMULATED"
    assert result["qcg"]["is_simulator"] is True
    assert result["qcg"]["is_live_hardware"] is False
    assert result["qcg"]["physical_qpu_execution_verified"] is False
    assert result["qcg"]["counts"] == {"110": 612, "100": 412}
    assert result["trace_correlation_verified"] is True
    assert result["parent_trace_correlation"] == "VERIFIED"
    assert result["evidence"]["certificate_fetched"] is True
    assert result["evidence"]["certificate_key_pinning_verified"] is False
    assert result["decoded_result"] is not None
    assert result["decoded_result"]["bit_order_correction"] == "reversed_qiskit_little_endian"

    # Original classical record untouched (NEW-04)
    _, still_manifest = output_store.read_by_trace_id("SAM-CLASSICAL-01")
    assert still_manifest["output_sha256"] == src_manifest["output_sha256"]

    # OutputStore persistence check
    stored_result, stored_manifest = output_store.read_by_trace_id(result["trace_id"])
    assert stored_manifest["trace_id"] == result["trace_id"]
    assert stored_result["evidence"]["certificate"]["signature"] == "ecdsa:sig-xyz"

    # Simulated restart ReplayStore persistence check
    ReplayStore._records.clear()
    ReplayStore._loaded_path = None
    replayed = service.execute(req)
    assert replayed["replay"]["status"] == "HIT"
    assert replayed["trace_id"] == result["trace_id"]
    assert len(seen_calls) == 4


def test_validation_422_fails_closed():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(200, json={"backends": ["aer_simulator"]})
        if request.url.path == "/quantum/validate":
            return httpx.Response(422, json={"detail": "Invalid OpenQASM gate syntax"})
        raise AssertionError("Should not submit after 422 validation failure")

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    service = QuantumBridgeService(
        qcg_client=QCGClient(base_url="https://qsutra.blackholeinfiverse.com", http_client=mock_http)
    )
    with pytest.raises(QCGValidationError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="EXPLICIT_OPENQASM",
                qasm_payload="OPENQASM 3.0;\nqubit[2] q;\ninvalid_gate q[0];\nmeasure q;",
                num_qubits=2,
                classification=dict(PUBLIC_CLASSIFICATION),
            )
        )


def test_requires_live_hardware_blocks_when_no_ibm_qpu():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(
                200,
                json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]},
            )
        raise AssertionError("Should fail closed before validate/submit when no live QPU exists")

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    service = QuantumBridgeService(
        qcg_client=QCGClient(base_url="https://qsutra.blackholeinfiverse.com", http_client=mock_http)
    )
    with pytest.raises(QCGHardwareBlockedError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                signals=_sample_signals(),
                requires_live_hardware=True,
                classical_fallback_acceptable=True,
                classification=dict(PUBLIC_CLASSIFICATION),
            )
        )


def test_timeout_triggers_honest_classical_fallback_and_never_fabricates_counts(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("QCG gateway timed out")

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    service = QuantumBridgeService(
        qcg_client=QCGClient(base_url="https://qsutra.blackholeinfiverse.com", http_client=mock_http),
        output_store=OutputStore(str(tmp_path / "output")),
    )
    req = QuantumBridgeRequest(
        workload_type="SAMACHAR_SIGNAL_RANKING",
        signals=_sample_signals(),
        correlations=[SignalCorrelation(source_index=0, target_index=1, coupling=0.5)],
        requires_live_hardware=False,
        classical_fallback_acceptable=True,
        classification=dict(PUBLIC_CLASSIFICATION),
    )
    result = service.execute(req)

    assert result["bridge_status"] == "CLASSICAL_FALLBACK"
    assert result["execution_state"] == "CLASSICAL_FALLBACK"
    assert result["qcg"]["counts"] is None
    assert result["qcg"]["physical_qpu_execution_verified"] is False
    assert result["classical_result"]["optimal_bitstring"] == "111"
    assert result["replay"]["status"] == "BYPASSED_FALLBACK"

    stored, _ = OutputStore(str(tmp_path / "output")).read_by_trace_id(result["trace_id"])
    assert stored["qcg"]["classification"] == "CLASSICAL_FALLBACK"


def test_http_endpoints_enforce_bhiv_auth_and_keep_classical_samachar_working(monkeypatch):
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("QCG offline")

    def fake_qcg_client(*args, **kwargs):
        return QCGClient(
            base_url="https://qsutra.blackholeinfiverse.com",
            http_client=httpx.Client(transport=httpx.MockTransport(failing_handler)),
        )

    monkeypatch.setattr(main, "QCGClient", fake_qcg_client)
    monkeypatch.setattr(
        main,
        "QuantumBridgeService",
        lambda: QuantumBridgeService(qcg_client=fake_qcg_client()),
    )

    client = TestClient(main.app)
    token = _make_token()
    guest_token = _make_token(is_guest=True)

    # Unauthenticated POST rejected (401) and Guest rejected (403 signin_required)
    assert client.post("/api/v1/quantum/bridge", json={"signals": []}).status_code == 401
    guest_res = client.post(
        "/api/v1/quantum/bridge",
        json={"signals": []},
        cookies={"blackhole_token": guest_token},
    )
    assert guest_res.status_code == 403
    assert guest_res.json()["code"] == "signin_required"

    # Backends endpoint degrades gracefully without breaking Samachar
    backends_res = client.get("/api/v1/quantum/backends", cookies={"blackhole_token": token})
    assert backends_res.status_code == 200
    assert backends_res.json()["qcg_reachable"] is False
    assert backends_res.json()["classical_first_preserved"] is True

    # Authenticated bridge falls back cleanly when QCG is unreachable
    bridge_res = client.post(
        "/api/v1/quantum/bridge",
        json={
            "workload_type": "SAMACHAR_SIGNAL_RANKING",
            "signals": [s.model_dump() for s in _sample_signals()],
            "classification": dict(PUBLIC_CLASSIFICATION),
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert bridge_res.status_code == 200
    body = bridge_res.json()
    assert body["bridge_status"] == "CLASSICAL_FALLBACK"
    assert body["qcg"]["counts"] is None

    # Retrieval & new status endpoints return persisted fallback trace
    fetch_res = client.get(
        f"/api/v1/quantum/bridge/{body['trace_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert fetch_res.status_code == 200
    assert fetch_res.json()["result"]["trace_id"] == body["trace_id"]

    status_res = client.get(
        f"/api/v1/quantum/bridge/{body['trace_id']}/status",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert status_res.status_code == 200
    assert status_res.json()["execution_state"] == "CLASSICAL_FALLBACK"
    assert status_res.json()["lifecycle_state"] == "COMPLETED"

    # Classical manual intelligence still works identically when QCG is disabled/unreachable
    monkeypatch.setenv("QCG_ENABLE_QUANTUM_BRIDGE", "false")
    classical_res = client.post(
        "/api/v1/intelligence/manual",
        json={"content": "Port authority reported normal cargo throughput today.", "source": "ops"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert classical_res.status_code == 200
    assert classical_res.json()["processing_trace"]["status"] == "SUCCESS"


@pytest.mark.parametrize("fallback_acceptable", [True, False])
def test_qcg_503_json_blocked_returns_explicit_blocked_status(monkeypatch, fallback_acceptable: bool):
    blocked_reason = "No authenticated live IBM QPU backend available for workload"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(
                200,
                json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]},
            )
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True, "errors": []})
        if request.url.path == "/hybrid/submit":
            return httpx.Response(
                503,
                json={
                    "status": "FAILED",
                    "error": blocked_reason,
                    "response": {
                        "execution_path": "BLOCKED",
                        "orchestrator_result": {"classified_result": {"blocked_reason": blocked_reason}},
                    },
                },
            )
        return httpx.Response(404)

    def fake_service():
        return QuantumBridgeService(
            qcg_client=QCGClient(
                base_url="https://qsutra.blackholeinfiverse.com",
                http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            )
        )

    monkeypatch.setattr(main, "QuantumBridgeService", fake_service)
    client = TestClient(main.app)
    token = _make_token()
    res = client.post(
        "/api/v1/quantum/bridge",
        json={
            "workload_type": "SAMACHAR_SIGNAL_RANKING",
            "signals": [s.model_dump() for s in _sample_signals()],
            "requires_live_hardware": False,
            "classical_fallback_acceptable": fallback_acceptable,
            "classification": dict(PUBLIC_CLASSIFICATION),
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "BLOCKED"
    assert body["bridge_status"] == "BLOCKED"
    assert body["execution_state"] == "BLOCKED"
    assert body["blocked_reason"] == blocked_reason
    assert body["error"]["message"] == blocked_reason


def test_non_json_503_outage_triggers_classical_fallback():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/quantum/backends":
            return httpx.Response(
                200,
                json={"backends": [{"name": "aer_simulator", "is_simulator": True, "available": True}]},
            )
        if request.url.path == "/quantum/validate":
            return httpx.Response(200, json={"valid": True, "errors": []})
        if request.url.path == "/hybrid/submit":
            return httpx.Response(503, text="<html>503 Service Temporarily Unavailable</html>")
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    service = QuantumBridgeService(
        qcg_client=QCGClient(base_url="https://qsutra.blackholeinfiverse.com", http_client=mock_http)
    )
    result = service.execute(
        QuantumBridgeRequest(
            workload_type="SAMACHAR_SIGNAL_RANKING",
            signals=_sample_signals(),
            requires_live_hardware=False,
            classical_fallback_acceptable=True,
            classification=dict(PUBLIC_CLASSIFICATION),
        )
    )
    assert result["bridge_status"] == "CLASSICAL_FALLBACK"
    assert result["qcg"]["classification"] == "CLASSICAL_FALLBACK"
    assert result["qcg"]["counts"] is None


def test_qcg_client_sends_bearer_token_from_env_and_constructor_without_leaking(monkeypatch):
    seen_headers = []
    seen_bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("Authorization"))
        if request.url.path == "/hybrid/submit":
            seen_bodies.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"status": "SUCCESS", "invocation_id": "t1", "response": {}, "evidence": {"trace_id": "t1"}})
        return httpx.Response(200, json={"backends": ["aer_simulator"]})

    monkeypatch.setenv("INSIGHT_EXECUTION_TOKEN", "env-token-placeholder")
    env_client = QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    env_client.get_backends()
    env_client.submit_hybrid(
        workload_id="SAM-QBG-TEST01",
        qasm_payload="OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nc = measure q;",
        problem_size=2,
        shots=100,
        parent_trace_id="SAM-QBG-PARENT01",
    )

    assert seen_headers == [
        "Bearer env-token-placeholder",
        "Bearer env-token-placeholder",
    ]
    # Verify outbound payload matches documented HybridSubmitRequest contract with no invented classification field
    assert set(seen_bodies[0].keys()) == {
        "workload",
        "workload_type",
        "problem_size",
        "shots",
        "target_backend",
        "is_qubo_compatible",
        "requires_entanglement",
        "requires_live_hardware",
        "classical_fallback_acceptable",
        "parent_trace_id",
    }

    # Constructor injection overrides env var for isolated tests
    ctor_client = QCGClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        auth_token="ctor-token-placeholder",
    )
    ctor_client.get_backends()
    assert seen_headers[-1] == "Bearer ctor-token-placeholder"


def test_qcg_client_strict_auth_fails_closed_without_exposing_or_sending(monkeypatch):
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"backends": ["aer_simulator"]})

    monkeypatch.delenv("INSIGHT_EXECUTION_TOKEN", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "production")
    strict_env_client = QCGClient(http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(QCGAuthError) as exc_info:
        strict_env_client.get_backends()
    assert exc_info.value.status_code == 401
    assert called is False

    # Explicit strict_auth=True with blank injected token also fails closed
    monkeypatch.setenv("ENVIRONMENT", "development")
    strict_ctor_client = QCGClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        auth_token="   ",
        strict_auth=True,
    )
    with pytest.raises(QCGAuthError):
        strict_ctor_client.submit_hybrid(
            workload_id="SAM-QBG-TEST02",
            qasm_payload="OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nc = measure q;",
            problem_size=2,
        )
    assert called is False

    # Non-strict mode preserves local/mock compatibility when token is unset
    seen_auth = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization"))
        return httpx.Response(200, json={"backends": ["aer_simulator"]})

    local_client = QCGClient(
        http_client=httpx.Client(transport=httpx.MockTransport(ok_handler)),
        strict_auth=False,
    )
    local_client.get_backends()
    assert seen_auth == [None]


def test_qcg_client_auth_error_does_not_leak_token():
    secret_marker = "test-secret-marker-not-logged"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "forbidden"})

    client = QCGClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        auth_token=secret_marker,
        strict_auth=True,
    )
    with pytest.raises(QCGAuthError) as exc_info:
        client.get_backends()
    assert exc_info.value.status_code == 403
    assert secret_marker not in str(exc_info.value)
    assert secret_marker not in repr(exc_info.value.details)


def test_restricted_gup_and_non_public_requests_blocked_before_qcg_call(tmp_path):
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={"backends": ["aer_simulator"]})

    service = QuantumBridgeService(
        qcg_client=QCGClient(
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
            auth_token="test-token-placeholder",
            strict_auth=True,
        ),
        output_store=OutputStore(str(tmp_path / "output")),
    )

    with pytest.raises(PermissionError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                source_trace_id="GUP-SECRET-01",
                signals=_sample_signals(),
                classification=dict(PUBLIC_CLASSIFICATION),
            )
        )
    with pytest.raises(PermissionError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                workload_id="GUP-WORKLOAD-01",
                signals=_sample_signals(),
                classification=dict(PUBLIC_CLASSIFICATION),
            )
        )
    with pytest.raises(PermissionError):
        service.execute(
            QuantumBridgeRequest(
                workload_type="SAMACHAR_SIGNAL_RANKING",
                signals=_sample_signals(),
                classification={
                    "route": "guptachar",
                    "sensitivity_level": "restricted",
                    "is_sensitive": True,
                    "truth_level": 3,
                },
            )
        )
    assert called is False
