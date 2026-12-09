"""Exercise running local services with synthetic inputs and print response evidence."""

import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import pytest


MANUAL = "/api/v1/intelligence/manual"
SUBMIT = "/hybrid/submit"
CIRCUIT = {
    "num_qubits": 2,
    "gate_sequence": [{"gate": "h", "qubits": [0]}, {"gate": "cx", "qubits": [0, 1]}],
    "shots": 128,
    "seed": 42,
    "preferred_provider": "aer",
}


def request(service, method, path, *, payload=None, files=None, headers=None):
    key = f"ASSURANCE_{service}_URL"
    base_url = os.getenv(key)
    if not base_url:
        pytest.skip(f"Set {key} to the local {service} service")
    assert urlsplit(base_url).hostname in {"localhost", "127.0.0.1", "::1"}
    with httpx.Client(trust_env=False, timeout=40) as client:
        result = client.request(method, base_url + path, json=payload, files=files, headers=headers)
    body = result.json()
    print(json.dumps({
        "service": service, "method": method, "path": path,
        "request": payload if files is None else {"files": list(files.values())},
        "http_status": result.status_code,
        "request_id": result.headers.get("X-Request-ID"),
        "trace_id": result.headers.get("X-Trace-ID"), "response": body,
    }))
    return result.status_code, body


def test_classical_manual_uses_the_same_trace_on_replay():
    payload = {"content": "A library will open a reading room.", "source": f"synthetic-{uuid4()}"}
    status, first = request("SAMACHAR", "POST", MANUAL, payload=payload)
    repeat_status, repeat = request("SAMACHAR", "POST", MANUAL, payload=payload)
    assert status == repeat_status == 200
    assert first["processing_trace"]["status"] == "SUCCESS"
    assert first["downstream"]["ready_for_processing"] is True
    assert first["provenance"]["vision_runtime_invoked"] is False
    assert first["replay"]["status"] == "MISS"
    assert repeat["replay"]["status"] == "HIT"
    assert repeat["trace_id"] == first["trace_id"]


def test_classical_blank_input_returns_a_traced_failure():
    status, body = request("SAMACHAR", "POST", MANUAL, payload={"content": " "})
    assert status == 400
    assert body["error"]["code"] == "INVALID_MANUAL_INPUT"
    assert body["status"] == "FAILED"
    assert body["trace_id"] and body["downstream"]["ready_for_processing"] is False


def test_samachar_persists_and_retrieves_through_real_bucket():
    filename = "reading-room.txt"
    text = "A public library will open a new reading room on Friday."
    status, uploaded = request("SAMACHAR", "POST", "/api/ingest", files={"file": (filename, text, "text/plain")})
    assert status == 200
    trace_id = uploaded["trace_id"]
    assert uploaded["status"] == "success"
    assert uploaded["bucket_artifact"]["storage_type"] == "append_only"
    artifact_id = uploaded["bucket_artifact"]["artifact_id"]
    status, stored = request("BUCKET", "GET", f"/bucket/artifact/{artifact_id}")
    assert status == 200
    assert stored["artifact"]["trace_id"] == trace_id
    assert stored["artifact"]["payload"]["execution_id"] == uploaded["execution_id"]
    status, retrieved = request("SAMACHAR", "GET", f"/api/intelligence/{trace_id}")
    assert status == 200
    assert retrieved["trace_id"] == trace_id
    assert retrieved["execution_id"] == uploaded["execution_id"]
    assert retrieved["input_fingerprint"] == uploaded["input_fingerprint"]
    assert retrieved["bucket_artifact"]["output_sha256"] == uploaded["bucket_artifact"]["output_sha256"]
    assert retrieved["canonical_intelligence"] == uploaded["canonical_intelligence"]


def marine_request(workload, **flags):
    key = os.getenv("ASSURANCE_MARINE_KEY")
    if not key:
        pytest.skip("Set ASSURANCE_MARINE_KEY to the local runtime's test API key")
    return request("MARINE", "POST", SUBMIT, payload={"workload": workload, **flags}, headers={"X-API-Key": key})


def test_marine_aer_result_identifies_simulator_and_preserves_ids():
    status, body = marine_request(CIRCUIT, requires_entanglement=True)
    assert status == 200
    assert body["status"] == "SUCCESS"
    result = body["response"]
    assert result["classification"] == "QUANTUM_SIMULATED"
    assert result["is_simulator"] is True
    assert result["physical_qpu_execution_verified"] is False
    assert (result["provider_id"], result["backend_name"]) == ("aer", "aer_simulator")
    assert sum(result["measurement_counts"].values()) == CIRCUIT["shots"]
    assert result["measurement_counts"].keys() <= {"00", "11"}
    assert result["result_hash"] == body["evidence"]["result_hash"]
    assert body["evidence"]["execution_id"]
    assert body["invocation_id"] == body["evidence"]["trace_id"] == result["trace_id"]


@pytest.mark.parametrize("workload", [
    {"num_qubits": 2},
    {"qubo": {"matrix": [[1, 0], [0, 1]]}},
    {**CIRCUIT, "num_qubits": 0},
])
def test_marine_rejects_untranslatable_workloads(workload):
    status, body = marine_request(workload)
    assert status == 422
    assert body["status"] == "FAILED"
    assert body["response"]["execution_path"] == "BLOCKED"
    assert body["error"]


def test_marine_failed_execution_has_no_usable_result():
    status, body = marine_request({**CIRCUIT, "gate_sequence": [{"gate": "unsupported", "qubits": [0]}]})
    assert status == 503
    assert body["status"] == "FAILED"
    assert body["evidence"]["execution_id"]
    assert body["response"]["execution_path"] == "BLOCKED"
    assert body["response"]["marine_execution_result"]["status"] == "EXECUTION_FAILED"
    assert body["response"]["measurement_counts"] is None
    assert body["response"]["result_hash"] is None


def test_marine_timeout_discards_backend_result():
    key = os.getenv("ASSURANCE_MARINE_KEY")
    if not key:
        pytest.skip("Set ASSURANCE_MARINE_KEY to the local runtime's test API key")
    status, body = request("MARINE_TIMEOUT", "POST", SUBMIT, payload={"workload": CIRCUIT}, headers={"X-API-Key": key})
    assert status == 504
    assert body["status"] == "TIMEOUT"
    assert body["response"]["execution_path"] == "BLOCKED"
    assert body["response"]["measurement_counts"] is None
    assert body["response"]["marine_execution_result"] is None
    assert body["evidence"]["execution_id"]
    assert body["evidence"]["trace_id"] == body["response"]["trace_id"]


def test_marine_reports_unavailable_ibm_without_simulating():
    status, body = marine_request(
        {**CIRCUIT, "preferred_provider": "ibm_runtime"},
        requires_live_hardware=True, classical_fallback_acceptable=False,
    )
    assert status == 503
    assert body["status"] == "FAILED"
    result = body["response"]
    assert result["execution_path"] == "BLOCKED"
    assert result["physical_qpu_execution_verified"] is False
    assert result["backend_name"] is None
    assert result["measurement_counts"] is None
    assert body["evidence"]["execution_id"]


@pytest.mark.parametrize(("allow_fallback", "expected_status", "expected_path"), [
    (True, "SUCCESS", "FALLBACK"),
    (False, "FAILED", "BLOCKED"),
])
def test_qcg_no_suitable_provider_honors_classical_fallback(allow_fallback, expected_status, expected_path):
    status, body = request("QCG", "POST", SUBMIT, payload={
        "workload": {"payload": {"fixture": "reading room"}},
        "workload_type": "QUANTUM", "problem_size": 64,
        "requires_live_hardware": True, "classical_fallback_acceptable": allow_fallback,
    })
    assert status == 200
    assert body["status"] == expected_status
    assert body["response"]["classification"] == "CLASSICAL"
    assert body["response"]["execution_path"] == expected_path
    assert body["evidence"]["trace_id"] == body["invocation_id"]


def test_qcg_hardware_only_workload_blocks_without_physical_provider():
    status, body = request("QCG", "POST", SUBMIT, payload={
        "workload": {"payload": {"fixture": "reading room"}},
        "workload_type": "QUANTUM", "problem_size": 2,
        "requires_live_hardware": True, "classical_fallback_acceptable": False,
    })
    assert status == 200
    assert body["status"] == "FAILED"
    assert body["response"]["execution_path"] == "BLOCKED"


def test_tantra_bridge_requires_a_token():
    status, body = request("TANTRA", "POST", "/execute", payload={})
    assert status == 401
    assert body == {"error": "Unauthorized: Missing token"}


def test_tantra_core_preserves_trace_through_execution_and_storage():
    status, body = request("TANTRA_CORE", "POST", "/initiate", payload={"workload": "verify-test"})
    assert status == 200
    assert body["status"] == "completed"
    trace_id, execution_id = body["trace_id"], body["execution_id"]
    result = body["result"]
    assert (result["trace_id"], result["execution_id"]) == (trace_id, execution_id)
    status, stored = request("TANTRA_BUCKET", "GET", f"/retrieve/{trace_id}/{execution_id}")
    assert status == 200
    assert (stored["trace_id"], stored["execution_id"]) == (trace_id, execution_id)
    assert stored["hash"] == result["artifact_hash"]
    assert stored["result"]["output"] == "Processed verify-test"


def test_insightflow_stores_and_returns_a_synthetic_event_by_trace():
    trace_id = f"insight-assurance-{uuid4()}"
    event = {"trace_id": trace_id, "source": "assurance-harness", "event_type": "synthetic_contract_check"}
    status, receipt = request("INSIGHTFLOW", "POST", "/api/v1/telemetry", payload=event)
    assert status == 201
    assert receipt["received"] is True
    status, stored = request("INSIGHTFLOW", "GET", f"/telemetry/{trace_id}")
    assert status == 200
    assert stored["trace_id"] == trace_id
    assert stored["count"] == 1
    assert {key: stored["events"][0][key] for key in event} == event
