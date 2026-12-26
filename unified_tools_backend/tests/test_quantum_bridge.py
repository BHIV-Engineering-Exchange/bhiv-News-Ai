"""
test_quantum_bridge.py — Legacy Adapter Route Regression Tests (WP-01 / WP-02 / WP-08)

Tests /api/v1/intelligence/quantum-bridge (thin adapter -> canonical QuantumBridgeService):
- Auth, Guptachar, missing/invalid classification
- Simulator mode truthfulness (COMPLETED_SIMULATED — fixes GAP-002!)
- HTTP 200 & 503 BLOCKED never converted to CLASSICAL_FALLBACK (fixes NEW-02!)
- Optional parent_trace_id vs mismatched parent_trace_id
- Original classical OutputStore record NEVER overwritten (fixes NEW-04!)
- Strict live hardware provenance verification (fixes NEW-03!)
"""

from datetime import datetime, timedelta, timezone
import json
import sys
from pathlib import Path

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from auth.bhiv_auth import get_jwt_secret
from main import app
from runtime.output_store import OutputStore
from runtime.replay_store import ReplayStore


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


@pytest.fixture(autouse=True)
def _isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("REPLAY_STORE_PATH", str(tmp_path / "replay_store.json"))
    monkeypatch.setenv("QCG_ENABLE_QUANTUM_BRIDGE", "true")
    monkeypatch.delenv("BUCKET_URL", raising=False)
    monkeypatch.delenv("CYBER_KAVACH_URL", raising=False)
    ReplayStore.clear()
    yield
    ReplayStore.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _store_public_record(trace_id: str, extra: dict | None = None) -> dict:
    record = {
        "trace_id": trace_id,
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
        "original_payload": "immutable classical intelligence",
        **(extra or {}),
    }
    return OutputStore().write_result(
        record,
        execution_id=f"classical-exec-{trace_id}",
        input_fingerprint="sha256:classical",
    )


def _mock_httpx_factory(monkeypatch, handler):
    def _fake_client(self, *args, **kwargs):
        return httpx.Client(transport=httpx.MockTransport(handler))

    orig_init = __import__("quantum_bridge.qcg_client", fromlist=["QCGClient"]).QCGClient.__init__

    def _patched_init(self, *, base_url=None, timeout_seconds=None, http_client=None):
        orig_init(
            self,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            http_client=http_client or httpx.Client(transport=httpx.MockTransport(handler)),
        )

    monkeypatch.setattr("runtime.quantum_bridge_client.QCGClient.__init__", _patched_init)


def make_qcg_json(
    classification="CLASSICAL",
    execution_path="FALLBACK",
    invocation_id="QCG-INV-001",
    evidence_trace_id="QCG-INV-001",
    parent_trace_id="MATCH_REQUEST",
    status="SUCCESS",
    response_extra=None,
    request_parent_trace=None,
):
    resolved_parent = request_parent_trace if parent_trace_id == "MATCH_REQUEST" else parent_trace_id
    response_obj = {
        "classification": classification,
        "execution_path": execution_path,
        **(response_extra or {}),
    }
    evidence_obj = {"trace_id": evidence_trace_id}
    if resolved_parent is not None:
        response_obj["parent_trace_id"] = resolved_parent
        evidence_obj["parent_trace_id"] = resolved_parent
    return {
        "status": status,
        "invocation_id": invocation_id,
        "response": response_obj,
        "evidence": evidence_obj,
    }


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
    def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail("QCG must not be called without valid public classification")

    _mock_httpx_factory(monkeypatch, unexpected)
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
    src_manifest = _store_public_record("SAM-QB-FB-001")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("QCG offline")

    _mock_httpx_factory(monkeypatch, handler)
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
    assert body["source_trace_id"] == "SAM-QB-FB-001"
    assert body["trace_id"].startswith("SAM-QBG-")
    assert body["is_simulator"] is False
    assert body["classical_result"]["cut_value"] == 5.0
    assert body["counts"] is None

    # NEW-04 check: original classical record MUST be untouched!
    orig_rec, orig_manifest = OutputStore().read_by_trace_id("SAM-QB-FB-001")
    assert orig_rec["original_payload"] == "immutable classical intelligence"
    assert orig_manifest["output_sha256"] == src_manifest["output_sha256"]


def test_quantum_bridge_blocks_when_qcg_unavailable_and_fallback_forbidden(client: TestClient, monkeypatch):
    _store_public_record("SAM-QB-BLK-001")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("QCG offline")

    _mock_httpx_factory(monkeypatch, handler)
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
    assert resp.json()["execution_state"] == "BLOCKED"


def test_quantum_bridge_requires_stored_public_classification(client: TestClient, monkeypatch):
    def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail("Unverified intelligence must stay local")

    _mock_httpx_factory(monkeypatch, unexpected)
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


def test_quantum_bridge_defaults_to_qsutra_url(client: TestClient, monkeypatch):
    _store_public_record("SAM-QB-URL-001")
    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(503, text="<html>Service Unavailable</html>")

    monkeypatch.delenv("QCG_BASE_URL", raising=False)
    monkeypatch.delenv("QCG_URL", raising=False)
    monkeypatch.delenv("BUCKET_URL", raising=False)
    _mock_httpx_factory(monkeypatch, handler)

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


@pytest.mark.parametrize("http_status", [200, 503])
@pytest.mark.parametrize("allow_fallback", [True, False])
def test_qcg_explicit_blocked_never_converts_to_fallback(
    client: TestClient, monkeypatch, http_status: int, allow_fallback: bool
):
    """NEW-02 regression: HTTP 200 OR 503 BLOCKED must ALWAYS return HTTP 503 BLOCKED."""
    reason = "Live IBM QPU required but only local simulator is available"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            http_status,
            json={
                "status": "FAILED" if http_status >= 500 else "SUCCESS",
                "error": reason,
                "response": {
                    "classification": "CLASSICAL",
                    "execution_path": "BLOCKED",
                    "orchestrator_result": {
                        "trace_id": "qcg-blocked",
                        "classified_result": {"blocked_reason": reason},
                    },
                },
            },
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(
            allow_classical_fallback=allow_fallback,
            require_live_hardware=allow_fallback is False,
        ),
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "BLOCKED"
    assert body["execution_state"] == "BLOCKED"
    assert body["lifecycle_state"] == "BLOCKED"
    assert "classical_result" not in body


def test_qcg_local_simulator_accepted_as_completed_simulated(client: TestClient, monkeypatch):
    """GAP-002 regression: valid QUANTUM_LOCAL simulator execution returns COMPLETED_SIMULATED."""
    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=make_qcg_json(
                classification="QUANTUM_LOCAL",
                execution_path="LOCAL",
                request_parent_trace=sent["parent_trace_id"],
                response_extra={
                    "provider_id": "qiskit-aer-local",
                    "counts": {"010": 80, "101": 48},
                },
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "COMPLETED_SIMULATED"
    assert body["lifecycle_state"] == "COMPLETED"
    assert body["is_simulator"] is True
    assert body["is_live_hardware"] is False
    assert body["counts"] == {"010": 80, "101": 48}
    assert body["trace_correlation_verified"] is True
    assert body["source_trace_id"] == "SAM-QB-CONTRACT-001"
    assert body["trace_id"].startswith("SAM-QBG-")
    assert body["decoded_result"]["exact_classical_optimum"] == 5.0
    assert body["decoded_result"]["frequency_is_calibrated_confidence"] is False


def test_qcg_optional_parent_trace_accepted_when_absent(client: TestClient, monkeypatch):
    """WP-02: absent parent_trace_id is optional as long as invocation_id == evidence.trace_id."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=make_qcg_json(
                classification="QUANTUM_SIMULATED",
                execution_path="SIMULATED",
                parent_trace_id=None,
                response_extra={"counts": {"010": 64, "101": 64}},
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "COMPLETED_SIMULATED"
    assert body["parent_trace_correlation"] == "ABSENT_OPTIONAL"
    assert body["trace_correlation_verified"] is True


def test_qcg_mismatched_parent_trace_rejected(client: TestClient, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=make_qcg_json(
                classification="QUANTUM_SIMULATED",
                execution_path="SIMULATED",
                parent_trace_id="SAM-OTHER-TRACE-999",
                response_extra={"counts": {"010": 128}},
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"
    assert "parent_trace_id" in resp.json()["reason"]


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
    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=make_qcg_json(
                invocation_id=invocation_id,
                evidence_trace_id=evidence_trace_id,
                request_parent_trace=sent["parent_trace_id"],
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=False),
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"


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
                    "counts": {"010": 62, "101": 66},
                },
            },
        },
    }
    extra.update(overrides)
    return extra


def test_hardware_required_accepts_verified_quantum_live_and_persists_evidence(
    client: TestClient, monkeypatch
):
    src_manifest = _store_public_record("SAM-QB-LIVE-001")

    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=make_qcg_json(
                classification="QUANTUM_LIVE",
                execution_path="LIVE",
                request_parent_trace=sent["parent_trace_id"],
                response_extra=_verified_live_response_extra(),
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json={
            "trace_id": "SAM-QB-LIVE-001",
            "workload_type": "signal_correlation_maxcut",
            "num_nodes": 3,
            "edges": [{"u": 0, "v": 1, "weight": 2.0}, {"u": 1, "v": 2, "weight": 3.0}],
            "allow_classical_fallback": False,
            "require_live_hardware": True,
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": 2,
            },
        },
        headers=_auth_headers(),
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_state"] == "COMPLETED_HARDWARE"
    assert body["is_live_hardware"] is True
    assert body["is_simulator"] is False
    assert body["backend_identity"] == "ibm_sherbrooke"
    assert body["job_id"] == "d0live123"
    assert body["counts"] == {"010": 62, "101": 66}
    assert body["source_trace_id"] == "SAM-QB-LIVE-001"
    assert body["trace_id"].startswith("SAM-QBG-")

    # Original record preserved untouched; quantum result persisted separately
    _, orig_manifest = OutputStore().read_by_trace_id("SAM-QB-LIVE-001")
    assert orig_manifest["output_sha256"] == src_manifest["output_sha256"]
    stored_q, _ = OutputStore().read_by_trace_id(body["trace_id"])
    assert stored_q["execution_state"] == "COMPLETED_HARDWARE"
    assert stored_q["qcg"]["is_live_hardware"] is True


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
    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=make_qcg_json(
                classification="QUANTUM_LIVE",
                execution_path="LIVE",
                request_parent_trace=sent["parent_trace_id"],
                response_extra=_verified_live_response_extra(**extra_overrides),
            ),
        )

    _mock_httpx_factory(monkeypatch, handler)
    resp = client.post(
        "/api/v1/intelligence/quantum-bridge",
        json=valid_bridge_payload(allow_classical_fallback=True, require_live_hardware=True),
        headers=_auth_headers(),
    )
    assert resp.status_code == 503
    assert resp.json()["execution_state"] == "BLOCKED"
    assert resp.json()["is_live_hardware"] is False
