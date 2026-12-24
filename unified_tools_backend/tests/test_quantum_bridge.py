"""
test_quantum_bridge.py — Quantum Bridge v1 Contract, Fallback, Boundary & Error Tests
"""

from datetime import datetime, timedelta, timezone
import sys
from pathlib import Path

import jwt
import pytest
import requests
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.bhiv_auth import get_jwt_secret
from main import app
from runtime.output_store import OutputStore


def _auth_headers() -> dict:
    token = jwt.encode(
        {
            "user_id": "usr_qb_test",
            "email": "analyst@blackholeinfiverse.com",
            "isGuest": False,
            "allowedApps": ["samachar"],
            "lifecycle_status": "ACTIVE",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        get_jwt_secret(),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    return TestClient(app)


def _store_public_record(trace_id):
    OutputStore().write_result(
        {
            "trace_id": trace_id,
            "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
        },
        execution_id="test",
        input_fingerprint="sha256:test",
    )


def test_quantum_bridge_requires_authentication(client: TestClient):
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-UNAUTH-001",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 2,
            "edges": [{"u": 0, "v": 1, "weight": 1.0}],
        },
    )
    assert resp.status_code == 401


def test_quantum_bridge_rejects_guptachar_restricted_export(client: TestClient):
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "GUP-SECRET-001",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 3,
            "edges": [{"u": 0, "v": 1, "weight": 1.0}],
            "classification": {"route": "guptachar", "is_sensitive": True},
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 403
    assert resp.json()["execution_state"] == "BLOCKED"


@pytest.mark.parametrize(
    "classification",
    [
        None,
        {},
        {"route": "samachar", "is_sensitive": False, "truth_level": 2},
        {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False, "truth_level": 1},
    ],
)
def test_quantum_bridge_blocks_missing_or_invalid_public_classification(
    client: TestClient, monkeypatch, classification
):
    def unexpected_post(*args, **kwargs):
        pytest.fail("QCG must not be called without valid public classification")

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", unexpected_post)

    payload = {
        "trace_id": "SAM-QB-CLASSIFICATION-001",
        "workload_type": "signal_correlation_maxcut",
        "num_nodes": 3,
        "edges": [{"u": 0, "v": 1, "weight": 1.0}],
    }
    if classification is not None:
        payload["classification"] = classification

    resp = client.post("/api/v1/intelligence/quantum-bridge", json=payload, headers=_auth_headers())
    assert resp.status_code == 403
    assert resp.json()["execution_state"] == "BLOCKED"


def test_quantum_bridge_unsupported_workload_remains_classical_only(client: TestClient):
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-TEXT-001",
            "workload_type": "arbitrary_news_text",
            "num_nodes": 3,
            "edges": [{"u": 0, "v": 1, "weight": 1.0}],
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "CLASSICAL_ONLY"
    assert body["is_simulator"] is False
    assert body["is_live_hardware"] is False


def test_quantum_bridge_classical_fallback_when_qcg_unavailable(client: TestClient, monkeypatch):
    _store_public_record("SAM-QB-FB-001")
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("QCG offline")

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", fake_post)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-QB-FB-001",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 3,
            "edges": [
                {"u": 0, "v": 1, "weight": 2.0},
                {"u": 1, "v": 2, "weight": 3.0},
            ],
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": 2,
            },
            "allow_classical_fallback": True,
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "CLASSICAL_FALLBACK"
    assert body["is_simulator"] is False
    assert body["classical_result"]["cut_value"] == 5.0
    assert body["counts"] is None


def test_quantum_bridge_blocks_when_qcg_unavailable_and_fallback_forbidden(client: TestClient, monkeypatch):
    _store_public_record("SAM-QB-BLK-001")
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("QCG offline")

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", fake_post)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-QB-BLK-001",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 3,
            "edges": [{"u": 0, "v": 1, "weight": 1.0}],
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": 2,
            },
            "allow_classical_fallback": False,
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["execution_state"] == "BLOCKED"


def test_quantum_bridge_requires_stored_public_classification(client: TestClient, monkeypatch):
    def unexpected_post(*args, **kwargs):
        pytest.fail("Unverified intelligence must stay local")

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", unexpected_post)
    response = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-MISSING",
            "num_nodes": 2,
            "edges": [{"u": 0, "v": 1}],
            "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
        },
        headers=_auth_headers(),
    )
    assert response.status_code == 403


def test_quantum_bridge_defaults_to_qsutra_url(client, monkeypatch):
    _store_public_record("SAM-QB-URL-001")
    seen_urls = []

    class _FakeResp:
        status_code = 503

        def json(self):
            raise ValueError("non-json outage")

    def fake_post(url, **kwargs):
        seen_urls.append(url)
        return _FakeResp()

    monkeypatch.delenv("QCG_BASE_URL", raising=False)
    monkeypatch.delenv("QCG_URL", raising=False)
    monkeypatch.delenv("BUCKET_URL", raising=False)
    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", fake_post)

    from runtime.quantum_bridge_client import QuantumBridgeRequest, execute_quantum_bridge

    status_code, body = execute_quantum_bridge(
        QuantumBridgeRequest(
            trace_id="SAM-QB-URL-001",
            workload_type="signal_correlation_maxcut",
            num_nodes=2,
            edges=[{"u": 0, "v": 1, "weight": 1.0}],
            allow_classical_fallback=True,
            classification={
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": 2,
            },
        )
    )
    assert status_code == 200
    assert body["execution_state"] == "CLASSICAL_FALLBACK"
    assert seen_urls == ["https://qsutra.blackholeinfiverse.com/hybrid/submit"]
    assert "bhiv-qcg.onrender.com" not in seen_urls[0]


@pytest.mark.parametrize("allow_fallback", [True, False])
def test_quantum_bridge_503_json_blocked_returns_blocked_without_fallback(
    client: TestClient, monkeypatch, allow_fallback: bool
):
    _store_public_record("SAM-QB-503-BLK")
    reason = "Live IBM QPU required but only local simulator is available"

    class _Blocked503Response:
        status_code = 503

        def json(self):
            return {
                "status": "FAILED",
                "error": reason,
                "response": {
                    "execution_path": "BLOCKED",
                    "orchestrator_result": {
                        "trace_id": "qcg-blocked-503",
                        "classified_result": {
                            "blocked_reason": reason,
                        },
                    },
                },
            }

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", lambda *a, **kw: _Blocked503Response())
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-QB-503-BLK",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 3,
            "edges": [{"u": 0, "v": 1, "weight": 2.0}],
            "allow_classical_fallback": allow_fallback,
            "require_live_hardware": allow_fallback is False,
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": 2,
            },
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "BLOCKED"
    assert body["execution_state"] == "BLOCKED"
    assert body["blocked_reason"] == reason
    assert body["error"] == reason
    assert "classical_result" not in body


def make_qcg_response(
    classification="CLASSICAL",
    execution_path="FALLBACK",
    invocation_id="QCG-INV-001",
    evidence_trace_id="QCG-INV-001",
    parent_trace_id="SAM-QB-CONTRACT-001",
    status="SUCCESS",
    http_status=200,
    response_extra=None,
):
    class FakeResponse:
        def __init__(self):
            self.status_code = http_status

        def json(self):
            return {
                "status": status,
                "invocation_id": invocation_id,
                "response": {
                    "classification": classification,
                    "execution_path": execution_path,
                    "parent_trace_id": parent_trace_id,
                    **(response_extra or {}),
                },
                "evidence": {
                    "trace_id": evidence_trace_id,
                    "parent_trace_id": parent_trace_id,
                },
            }

    return FakeResponse()


def valid_bridge_payload(**overrides):
    payload = {
        "trace_id": "SAM-QB-CONTRACT-001",
        "workload_type": "signal_correlation_maxcut",
        "num_nodes": 3,
        "edges": [
            {"u": 0, "v": 1, "weight": 2.0},
            {"u": 1, "v": 2, "weight": 3.0},
        ],
        "classification": {
            "route": "samachar",
            "sensitivity_level": "public",
            "is_sensitive": False,
            "truth_level": 2,
        },
    }
    payload.update(overrides)
    _store_public_record(payload["trace_id"])
    return payload


def test_qcg_classical_fallback_uses_verified_invocation_envelope(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=True),
        headers=_auth_headers(),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "CLASSICAL_FALLBACK"
    assert body["trace_id"] == "SAM-QB-CONTRACT-001"
    assert body["parent_trace_id"] == "SAM-QB-CONTRACT-001"
    assert body["qcg_trace_id"] == "QCG-INV-001"
    assert body["trace_correlation_verified"] is True
    assert body["classical_result"]["cut_value"] == 5.0
    assert body["counts"] is None

    stored_result, stored_manifest = OutputStore().read_by_trace_id("SAM-QB-CONTRACT-001")
    assert stored_result["parent_trace_id"] == "SAM-QB-CONTRACT-001"
    assert stored_result["qcg_trace_id"] == "QCG-INV-001"
    assert stored_result["trace_correlation_verified"] is True
    assert stored_manifest["output_reference"] == body["output_reference"]


@pytest.mark.parametrize(
    "allow_fallback, expected_status",
    [(True, 200), (False, 503)],
)
def test_qcg_blocked_path_is_never_accepted_as_success(
    client: TestClient, monkeypatch, allow_fallback, expected_status
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="CLASSICAL",
            execution_path="BLOCKED",
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=allow_fallback,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == expected_status
    body = resp.json()

    if allow_fallback:
        assert body["execution_state"] == "CLASSICAL_FALLBACK"
        assert body["is_live_hardware"] is False
    else:
        assert body["execution_state"] == "BLOCKED"


def test_qcg_local_simulator_is_not_reported_as_verified_quantum(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="QUANTUM_LOCAL",
            execution_path="LOCAL",
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


def test_qcg_local_simulator_uses_classical_fallback_when_allowed(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="QUANTUM_LOCAL",
            execution_path="LOCAL",
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=True),
        headers=_auth_headers(),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "CLASSICAL_FALLBACK"
    assert body["is_live_hardware"] is False
    assert body["counts"] is None


@pytest.mark.parametrize(
    "invocation_id, evidence_trace_id",
    [
        (None, "QCG-INV-001"),
        ("QCG-INV-001", None),
        ("QCG-INV-001", "QCG-INV-999"),
    ],
)
def test_qcg_invalid_invocation_evidence_is_rejected(
    client: TestClient, monkeypatch, invocation_id, evidence_trace_id
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            invocation_id=invocation_id,
            evidence_trace_id=evidence_trace_id,
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


def test_hardware_required_request_never_uses_classical_fallback(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=True,
            require_live_hardware=True,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


def test_hardware_required_request_does_not_fallback_when_qcg_unavailable(
    client: TestClient, monkeypatch
):
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("QCG offline")

    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        fake_post,
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=True,
            require_live_hardware=True,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


def test_hardware_required_request_blocks_live_claim_with_simulator_metadata(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="QUANTUM_LIVE",
            execution_path="LIVE",
            response_extra={
                "is_live_hardware": False,
                "provider": "IBM Quantum (Aer Emulated)",
                "job_id": "aer-sim-test-001",
            },
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=False,
            require_live_hardware=True,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


@pytest.mark.parametrize(
    "returned_parent_trace",
    [None, "", "SAM-OTHER-TRACE-999"],
)
def test_qcg_missing_or_mismatched_parent_trace_is_rejected(
    client: TestClient, monkeypatch, returned_parent_trace
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            parent_trace_id=returned_parent_trace,
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    body = resp.json()
    assert body["execution_state"] == "BLOCKED"
    assert body["trace_correlation_verified"] is False
    assert "parent_trace_id" in body["reason"]


def _verified_live_response_extra(**overrides):
    extra = {
        "is_live_hardware": True,
        "provider_id": "ibmq-ibm_sherbrooke",
        "backend_device": "ibm_sherbrooke",
        "job_id": "d0live123",
        "result_hash": "abc123def456",
        "orchestrator_result": {
            "provenance": {"execution_id": "qcg-exec-qcg-inv"},
            "classified_result": {
                "provider_id": "ibmq-ibm_sherbrooke",
                "result_hash": "abc123def456",
                "result_payload": {
                    "is_live_hardware": True,
                    "backend_device": "ibm_sherbrooke",
                    "provider": "ibmq-ibm_sherbrooke",
                    "job_id": "d0live123",
                    "shots": 128,
                    "counts": {"00": 62, "11": 66},
                },
            },
        },
    }
    extra.update(overrides)
    return extra


def test_hardware_required_accepts_verified_quantum_live_and_persists_evidence(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="QUANTUM_LIVE",
            execution_path="LIVE",
            response_extra=_verified_live_response_extra(),
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=False,
            require_live_hardware=True,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "SUCCESS"
    assert body["execution_state"] == "HARDWARE"
    assert body["is_live_hardware"] is True
    assert body["is_simulator"] is False
    assert body["backend_identity"] == "ibm_sherbrooke"
    assert body["job_id"] == "d0live123"
    assert body["shots"] == 128
    assert body["counts"] == {"00": 62, "11": 66}
    assert body["result_hash"] == "abc123def456"
    assert body["parent_trace_id"] == "SAM-QB-CONTRACT-001"
    assert body["qcg_trace_id"] == "QCG-INV-001"
    assert body["qcg_execution_id"] == "qcg-exec-qcg-inv"
    assert body["trace_correlation_verified"] is True

    stored_result, stored_manifest = OutputStore().read_by_trace_id("SAM-QB-CONTRACT-001")
    assert stored_result["execution_state"] == "HARDWARE"
    assert stored_result["is_live_hardware"] is True
    assert stored_result["job_id"] == "d0live123"
    assert stored_result["qcg_trace_id"] == "QCG-INV-001"
    assert stored_manifest["output_reference"] == body["output_reference"]


@pytest.mark.parametrize(
    "extra_overrides",
    [
        {"is_live_hardware": None, "orchestrator_result": {}},
        {"job_id": "", "orchestrator_result": {}},
        {"job_id": "aer-sim-9999", "orchestrator_result": {}},
        {"job_id": "ibmsim-9999", "orchestrator_result": {}},
        {"backend_device": "ibm_brisbane_mock", "orchestrator_result": {}},
        {"backend_device": "aer_simulator", "orchestrator_result": {}},
        {
            "orchestrator_result": {
                "classified_result": {
                    "result_hash": "abc123def456",
                    "result_payload": {
                        "is_live_hardware": True,
                        "backend_device": "ibm_sherbrooke",
                        "job_id": "d0live123",
                        "counts": {},
                    },
                }
            }
        },
        {"result_hash": "", "orchestrator_result": {}},
    ],
)
def test_hardware_required_rejects_unverified_quantum_live_claims(
    client: TestClient, monkeypatch, extra_overrides
):
    monkeypatch.setattr(
        "runtime.quantum_bridge_client.requests.post",
        lambda *args, **kwargs: make_qcg_response(
            classification="QUANTUM_LIVE",
            execution_path="LIVE",
            response_extra=_verified_live_response_extra(**extra_overrides),
        ),
    )

    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=True,
            require_live_hardware=True,
        ),
        headers=_auth_headers(),
    )

    assert resp.status_code == 503
    body = resp.json()
    assert body["execution_state"] == "BLOCKED"
    assert body["is_live_hardware"] is False
