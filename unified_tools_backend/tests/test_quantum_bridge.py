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
