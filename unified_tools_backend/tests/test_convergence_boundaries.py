import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call

import jwt
import pytest
from fastapi.testclient import TestClient

import main
from auth.bhiv_auth import get_jwt_secret
from ingestion.large_file_handler import LargeFileHandler
from runtime.output_store import OutputStore
from runtime.svacs_contract_validator import SVACSContractValidator


CANONICAL_TRACE = "SAM-assurance-record"


@pytest.fixture
def payload():
    return {
        "trace_id": CANONICAL_TRACE,
        "source_type": "image",
        "vessel_class": "unknown",
        "confidence_score": 0.0,
        "vision_confidence": None,
        "ocr_results": [{"text": "EXAMPLE", "confidence": 1}],
        "visual_features": ["outline"],
        "dimensions_estimate": {"length_m": None, "beam_m": 12},
        "ais_data": {"mmsi": None, "speed_knots": 0},
        "timestamp_utc": "2026-12-08T00:00:00Z",
    }


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("source_type", ["image"], "source_type"),
        ("vessel_class", {"label": "cargo"}, "vessel_class"),
        ("confidence_score", True, "confidence_score"),
        ("vision_confidence", float("nan"), "vision_confidence"),
        ("ocr_results", [{"text": "Example", "confidence": 1, "extra": True}], "ocr_results[0]"),
        ("visual_features", [False], "visual_features"),
        ("dimensions_estimate", {"length_m": "12", "beam_m": 4}, "dimensions_estimate.length_m"),
        ("ais_data", {"mmsi": 123, "speed_knots": None}, "ais_data.mmsi"),
        ("timestamp_utc", "2026-12-08", "timestamp_utc"),
        ("timestamp_utc", "2026-12-08T08:00:00+05:30", "timestamp_utc"),
    ],
)
def test_svacs_v1_rejects_incompatible_values(payload, field, value, error):
    payload[field] = value
    result = SVACSContractValidator.validate(payload)
    assert result["valid"] is False
    assert result["contract_version"] == "1.0.0"
    assert any(error in message for message in result["errors"])


@pytest.fixture
def image_boundary(monkeypatch, payload):
    vision = Mock()
    vision.process.return_value = {"trace_id": CANONICAL_TRACE}
    monkeypatch.setattr(main, "VisionIntelligenceService", lambda: vision)
    monkeypatch.setattr(main.SVACSIntelligenceMapper, "map", lambda self, _: payload)
    bucket_factory = Mock()
    monkeypatch.setattr(main, "BucketClient", bucket_factory)
    return TestClient(main.app), vision, bucket_factory


def upload_auth_headers():
    token = jwt.encode(
        {
            "user_id": "usr_assurance",
            "email": "assurance@blackholeinfiverse.com",
            "isGuest": False,
            "allowedApps": ["samachar"],
            "lifecycle_status": "ACTIVE",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        get_jwt_secret(),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def post_image(client, filename="sample.png", contents=b"sample"):
    return client.post(
        "/api/v1/intelligence/image",
        files={"image": (filename, contents, "image/png")},
        headers=upload_auth_headers(),
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [("trace_id", "SAM-different-trace"), ("source_type", "manual"), ("visual_features", [42])],
)
def test_image_gate_preserves_trace_and_stops_invalid_publication(image_boundary, payload, field, value):
    client, _, bucket_factory = image_boundary
    payload[field] = value
    response = post_image(client)
    assert response.status_code == 500
    body = response.json()
    assert body["trace_id"] == CANONICAL_TRACE
    assert body["status"] == "FAILED"
    assert body["error"]["code"] == "SVACS_CONTRACT_VALIDATION_FAILED"
    assert body["downstream"]["ready_for_processing"] is False
    bucket_factory.assert_not_called()


def test_image_vision_timeout_is_explicit_and_skips_bucket(image_boundary):
    client, vision, bucket_factory = image_boundary
    vision.process.side_effect = RuntimeError("Vision Runtime timed out")
    response = post_image(client)
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "VISION_RUNTIME_TIMEOUT"
    assert response.json()["downstream"]["ready_for_processing"] is False
    bucket_factory.assert_not_called()


def test_valid_image_mapping_returns_compatibly_without_bucket(image_boundary, payload):
    client, _, bucket_factory = image_boundary
    bucket_factory.side_effect = RuntimeError("Bucket unavailable")
    response = post_image(client)
    assert response.status_code == 200
    assert response.json() == payload
    bucket_factory.assert_called_once_with()


def test_local_output_is_retrievable_in_a_fresh_process(tmp_path):
    result = {"trace_id": CANONICAL_TRACE, "schema_version": "1.0.0", "value": "synthetic"}
    manifest = OutputStore(str(tmp_path)).write_result(result, "EXEC-assurance", "sha256:sample")
    subprocess.run(
        [
            sys.executable, "-c",
            """
import sys
from runtime.output_store import OutputStore

result, manifest = OutputStore(sys.argv[1]).read_by_trace_id(sys.argv[2])
assert result["value"] == "synthetic"
assert manifest["execution_id"] == "EXEC-assurance"
assert manifest["output_sha256"] == sys.argv[3]
""",
            str(tmp_path), CANONICAL_TRACE, manifest["output_sha256"],
        ],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        timeout=15,
    )


def test_bounded_upload_preserves_size_and_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    read = AsyncMock(side_effect=[b"abcd", b"ef", b""])
    upload = Mock(read=read)
    stored = asyncio.run(LargeFileHandler.store_upload(upload, "sample.txt", chunk_size=4))
    assert read.await_args_list == [call(4), call(4), call(4)]
    assert Path(stored.file_path).read_bytes() == b"abcdef"
    assert stored.size_bytes == 6
    assert stored.sha256 == hashlib.sha256(b"abcdef").hexdigest()


@pytest.mark.parametrize(
    ("last_read", "error"), [(b"ef", ValueError), (asyncio.CancelledError(), asyncio.CancelledError)]
)
def test_partial_upload_is_removed_on_failure(tmp_path, monkeypatch, last_read, error):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    upload = Mock(read=AsyncMock(side_effect=[b"abcd", last_read]))
    with pytest.raises(error):
        asyncio.run(LargeFileHandler.store_upload(upload, "sample.txt", chunk_size=4, max_size=5))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("extension", [".dwg", ".dxf", ".tls", ".las"])
def test_specialist_upload_formats_are_explicitly_rejected(image_boundary, extension):
    client, vision, _ = image_boundary
    response = post_image(client, filename=f"sample{extension}")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "SPECIALIST_FORMAT_UNSUPPORTED"
    vision.process.assert_not_called()

    document = client.post(
        "/api/ingest",
        files={"file": (f"sample{extension}", b"sample", "application/octet-stream")},
        headers=upload_auth_headers(),
    )
    assert document.status_code == 415
    assert "specialist ingestion pipeline" in document.text


def test_oversize_image_cleans_up_partial_upload(image_boundary, monkeypatch, tmp_path):
    client, vision, _ = image_boundary
    monkeypatch.setattr(main, "MAX_IMAGE_BYTES", 4)
    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(tmp_path))
    response = post_image(client)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "IMAGE_TOO_LARGE"
    assert list(tmp_path.iterdir()) == []
    vision.process.assert_not_called()
