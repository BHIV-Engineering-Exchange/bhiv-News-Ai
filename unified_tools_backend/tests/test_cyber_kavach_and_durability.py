"""
test_cyber_kavach_and_durability.py — E2E Samachar -> Cyber-Kavach,
SQLite ReplayStore restart durability, and Quantum Bridge -> Bucket tests.
"""

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import requests
import uvicorn

BACKEND_DIR = Path(__file__).resolve().parent.parent
CYBER_DIR = BACKEND_DIR.parent.parent.parent / "bhiv-cybersecurity"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from runtime.cyber_kavach_client import CyberKavachClient, build_canonical_security_event
from runtime.output_store import OutputStore
from runtime.quantum_bridge_client import QuantumBridgeRequest, execute_quantum_bridge
from runtime.replay_store import ReplayStore


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_samachar_to_cyber_kavach_real_http_e2e(tmp_path):
    if not CYBER_DIR.exists():
        pytest.skip("bhiv-cybersecurity repo not present in workspace")
    if str(CYBER_DIR) not in sys.path:
        sys.path.insert(0, str(CYBER_DIR))

    from cyber_runtime import create_app

    api_key = "synthetic-samachar-kavach-key"
    app = create_app(api_key=api_key, evidence_dir=tmp_path / "kavach_evidence")
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", log_config=None)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            r = requests.get(f"{base_url}/health", timeout=0.5)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        pytest.fail("Cyber-Kavach test server failed to start")

    try:
        events = [
            build_canonical_security_event(
                trace_id="SAM-KAVACH-E2E-001",
                actor_id="samachar_actor_900",
                action="login",
                resource_type="user",
                resource_id="samachar_actor_900",
                status="DENIED",
                reason_code="INVALID_CREDENTIALS",
                pqc_profile="PQC-ML-DSA-65",
                verification_outcome="VERIFIED",
                severity="high",
                anomaly_type="brute_force_attempt",
                timestamp=f"2026-12-14T10:00:{n:02d}Z",
            )
            for n in range(0, 50, 10)
        ]

        # 1. Valid authenticated delivery
        client = CyberKavachClient(base_url=base_url, api_key=api_key, timeout_seconds=5.0)
        res = client.emit_events(events)
        assert res["status"] == "DELIVERED"
        assert res["delivered"] is True
        assert res["http_status"] == 200

        # 2. Verify evidence integrity & operator export
        verify_resp = requests.get(f"{base_url}/api/v1/evidence/verify", headers={"X-API-Key": api_key}, timeout=5.0)
        assert verify_resp.status_code == 200
        assert verify_resp.json()["valid"] is True

        export_resp = requests.get(f"{base_url}/api/v1/evidence/export", headers={"X-API-Key": api_key}, timeout=5.0)
        assert export_resp.status_code == 200
        exported = export_resp.json()
        assert exported["integrity"]["valid"] is True
        assert exported["integrity"]["records"] >= 1
        assert api_key not in export_resp.text

        # 3. Unauthorized caller rejected
        bad_client = CyberKavachClient(base_url=base_url, api_key="wrong-key", timeout_seconds=5.0)
        bad_res = bad_client.emit_events(events[:1])
        assert bad_res["status"] == "UNAUTHORIZED"
        assert bad_res["http_status"] in (401, 403)
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)


def test_cyber_kavach_unconfigured_unreachable_and_guptachar_metadata():
    unconf = CyberKavachClient(base_url="", api_key="")
    assert unconf.emit_events([])["status"] == "UNCONFIGURED"

    down = CyberKavachClient(base_url="http://127.0.0.1:1", api_key="k", timeout_seconds=0.3)
    assert down.emit_events([])["status"] == "FAILED"

    ev = build_canonical_security_event(trace_id="GUP-TEST-999", action="query")
    assert ev["metadata"]["classification_route"] == "guptachar"


def test_replay_store_persists_across_subprocess_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    ReplayStore.clear()

    saved = ReplayStore.save(
        input_fingerprint="sha256:restart-durable-001",
        trace_id="SAM-DURABLE-001",
        input_type="manual",
        schema_version="1.0.0",
        result={"trace_id": "SAM-DURABLE-001", "value": 42},
        scope=("samachar", "public"),
    )
    assert saved["trace_id"] == "SAM-DURABLE-001"

    # Spawn fresh subprocess to simulate process restart
    env = dict(os.environ)
    env["OUTPUT_STORAGE_ROOT"] = str(tmp_path)
    code = (
        "from runtime.replay_store import ReplayStore; "
        "rec = ReplayStore.get('sha256:restart-durable-001', scope=('samachar', 'public')); "
        "isolated = ReplayStore.get('sha256:restart-durable-001', scope=('guptachar', 'other')); "
        "assert rec is not None and rec['trace_id'] == 'SAM-DURABLE-001'; "
        "assert isolated is None; "
        "print('SUBPROCESS_DURABLE_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "SUBPROCESS_DURABLE_OK" in proc.stdout


def test_quantum_bridge_bucket_persistence_and_honest_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    monkeypatch.delenv("BUCKET_URL", raising=False)
    OutputStore().write_result(
        {"trace_id": "SAM-QB-BKT-1", "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False}},
        execution_id="exec-1",
        input_fingerprint="sha256:bkt-1",
    )

    req = QuantumBridgeRequest(
        trace_id="SAM-QB-BKT-1",
        workload_type="signal_correlation_maxcut",
        schema_version="1.0.0",
        num_nodes=2,
        edges=[{"u": 0, "v": 1, "weight": 1.0}],
        shots=32,
        classification={"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
        allow_classical_fallback=True,
    )

    from quantum_bridge.qcg_client import QCGUnavailableError

    with patch("quantum_bridge.qcg_client.QCGClient.submit_hybrid", side_effect=QCGUnavailableError("qcg down")):
        code, body = execute_quantum_bridge(req)
    assert code == 200
    assert body["bucket_status"] == "LOCAL_ONLY"
    assert "bucket_artifact_id" not in body

    monkeypatch.setenv("BUCKET_URL", "http://bucket.local:8001")
    with patch("quantum_bridge.qcg_client.QCGClient.submit_hybrid", side_effect=QCGUnavailableError("qcg down")), patch(
        "analysis.bucket_client.BucketClient.store_artifact",
        return_value={"artifact_id": "bkt-art-123", "hash": "sha256:abc"},
    ):
        code2, body2 = execute_quantum_bridge(req)
    assert code2 == 200
    assert body2["bucket_status"] == "PERSISTED"
    assert body2["bucket_artifact_id"] == "bkt-art-123"
    assert body2["bucket_hash"] == "sha256:abc"

    with patch("quantum_bridge.qcg_client.QCGClient.submit_hybrid", side_effect=QCGUnavailableError("qcg down")), patch(
        "analysis.bucket_client.BucketClient.store_artifact",
        side_effect=RuntimeError("bucket offline"),
    ):
        code3, body3 = execute_quantum_bridge(req)
    assert code3 == 200
    assert body3["bucket_status"] == "BUCKET_FAILED"
    assert "bucket_artifact_id" not in body3
