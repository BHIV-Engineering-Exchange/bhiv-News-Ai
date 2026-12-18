"""
test_quantum_bridge.py — Quantum Bridge v1 Contract, Fallback, Boundary & Error Tests
"""

import sys
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from main import app
from runtime.output_store import OutputStore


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
    )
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
            "allow_classical_fallback": True,
        },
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
            "allow_classical_fallback": False,
        },
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["execution_state"] == "BLOCKED"


def test_quantum_bridge_requires_stored_public_classification(client: TestClient, monkeypatch):
    def unexpected_post(*args, **kwargs):
        pytest.fail("Unverified intelligence must stay local")

    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", unexpected_post)
    response = client.post("/api/v1/intelligence/quantum-bridge", json={
        "trace_id": "SAM-MISSING",
        "num_nodes": 2,
        "edges": [{"u": 0, "v": 1}],
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
    })
    assert response.status_code == 403


def test_quantum_bridge_defaults_to_qsutra_url(monkeypatch):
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
    monkeypatch.setattr("runtime.quantum_bridge_client.requests.post", fake_post)

    from runtime.quantum_bridge_client import QuantumBridgeRequest, execute_quantum_bridge

    status_code, body = execute_quantum_bridge(
        QuantumBridgeRequest(
            trace_id="SAM-QB-URL-001",
            workload_type="signal_correlation_maxcut",
            num_nodes=2,
            edges=[{"u": 0, "v": 1, "weight": 1.0}],
            allow_classical_fallback=True,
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
        },
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "BLOCKED"
    assert body["execution_state"] == "BLOCKED"
    assert body["blocked_reason"] == reason
    assert body["error"] == reason
    assert "classical_result" not in body
    assert body["is_live_hardware"] is False
