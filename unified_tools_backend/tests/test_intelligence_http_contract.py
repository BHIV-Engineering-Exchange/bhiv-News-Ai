import asyncio
import hashlib
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import jwt
import pytest
from fastapi.testclient import TestClient

from main import app
from auth.bhiv_auth import get_jwt_secret
from analysis.manual_intelligence_service import ManualIntelligenceService
from ingestion.large_file_handler import LargeFileHandler
from runtime.replay_store import ReplayStore


MANUAL = "/api/v1/intelligence/manual"
SATELLITE = "/api/v1/intelligence/satellite"
CONTENT = "The Pune library plans to open an additional reading room."


@pytest.fixture(autouse=True)
def contract_signing_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "samachar-contract-fixture-signing-key")


def _assurance_auth_headers():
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


@pytest.fixture
def upload_client(tmp_path, monkeypatch):
    class FixtureBucket:
        def store_artifact(self, payload):
            return {"artifact_id": "fixture"}

    temp = tmp_path / "uploads"
    temp.mkdir()
    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(temp))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "outputs"))
    monkeypatch.setattr("main.BucketClient", FixtureBucket)
    yield TestClient(app, headers=_assurance_auth_headers())
    assert list(temp.iterdir()) == []


@pytest.mark.parametrize(("name", "content", "expected"), [
    ("sample.txt", "A café opens at noon.\r\nVisitors are welcome.", "café opens"),
    ("sample.md", "# Léa's library\r\nReading room opens at noon.", "# Léa's library"),
    ("sample.csv", 'name,notes\r\nLéa,"Reading room\r\nopens at noon"\r\n', "Reading room\r\nopens"),
    ("sample.json", '{"name":"Léa","notes":"Reading room opens at noon."}', '"name": "Léa"'),
])
def test_upload_contract_preserves_content_and_fingerprint(upload_client, monkeypatch, name, content, expected):
    monkeypatch.setattr(LargeFileHandler, "DEFAULT_CHUNK_SIZE", 1)
    raw = content.encode()
    response = upload_client.post("/api/ingest", files={"file": (name, raw, "application/octet-stream")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["size_bytes"] == len(raw)
    assert body["input_fingerprint"] == hashlib.sha256(raw).hexdigest()
    assert expected in body["content"]["text"]
    assert body["canonical_intelligence"]["trace_id"] == body["trace_id"]
    assert body["canonical_intelligence"]["classification"]["route"] == "samachar"


@pytest.mark.parametrize(("name", "raw", "status"), [
    ("sample.txt", b"", 400),
    ("sample.txt", b"\xff", 400),
    ("sample.md", b"\xff", 400),
    ("sample.json", b"{", 400),
    ("sample.csv", b'header\n"unterminated', 400),
    ("sample.pdf", b"invalid", 400),
    ("sample.docx", b"invalid", 400),
    ("sample.txt", b"a" * 33, 413),
])
def test_invalid_uploads_are_rejected_and_cleaned(upload_client, monkeypatch, name, raw, status):
    monkeypatch.setenv("MAX_UPLOAD_SIZE_BYTES", "32")
    response = upload_client.post("/api/ingest", files={"file": (name, raw, "application/octet-stream")})
    assert response.status_code == status, response.text


def test_upload_temp_failure_is_sanitized(upload_client, tmp_path, monkeypatch):
    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(tmp_path / "unavailable"))
    response = upload_client.post("/api/ingest", files={"file": ("sample.txt", b"synthetic", "text/plain")})
    assert response.status_code == 500
    assert response.json()["detail"] == "Failed to store uploaded file"


def test_cancelled_upload_removes_partial_file(tmp_path, monkeypatch):
    from fastapi import UploadFile

    class CancelledUpload(UploadFile):
        async def read(self, size):
            if self.file.tell():
                raise asyncio.CancelledError
            return self.file.read(size)

    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(tmp_path))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(LargeFileHandler.store_upload(CancelledUpload(io.BytesIO(b"synthetic")), "sample.txt"))
    assert list(tmp_path.iterdir()) == []


def test_streamed_request_is_limited_without_content_length(upload_client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_SIZE_BYTES", "32")
    headers = {"Content-Type": "multipart/form-data; boundary=fixture"}
    parts = iter([
        b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="input.txt"\r\n\r\n',
        b"a" * (65 * 1024),
        b"\r\n--fixture--\r\n",
    ])
    response = upload_client.post("/api/ingest", headers=headers, content=parts)
    assert "content-length" not in response.request.headers
    assert response.status_code == 413


def test_upload_runs_nlp_on_all_batches(upload_client, monkeypatch):
    monkeypatch.setattr(ManualIntelligenceService, "NLP_CHUNK_SIZE", 64)
    monkeypatch.setattr(ManualIntelligenceService, "NLP_CHUNK_OVERLAP", 4)
    text = "The library opened a reading room. " * 8 + "The last room opened in Pune."
    response = upload_client.post("/api/ingest", files={"file": ("input.txt", text, "text/plain")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"]["text"] == text
    assert body["canonical_intelligence"]["processing_trace"]["large_text_processing"]["chunk_count"] > 1


def test_docx_uses_bounded_path_extraction(upload_client):
    docx = pytest.importorskip("docx")
    document = docx.Document()
    document.add_paragraph("The Pune library opens on Monday.")
    document.core_properties.title = "Synthetic library report"
    with io.BytesIO() as fixture:
        document.save(fixture)
        response = upload_client.post("/api/ingest", files={"file": ("input.docx", fixture.getvalue())})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"]["text"] == "The Pune library opens on Monday."
    assert body["content"]["metadata"]["title"] == "Synthetic library report"


@pytest.fixture
def client():
    ReplayStore.clear()
    yield TestClient(app, headers=_assurance_auth_headers())
    ReplayStore.clear()


def test_manual_response_and_replay_preserve_submission_provenance(client, caplog):
    caplog.set_level("INFO", logger="uvicorn.error.samachar.ingestion")
    first = client.post(MANUAL, json={"content": CONTENT, "source": "library-a"})
    other = client.post(MANUAL, json={"content": CONTENT, "source": "library-b"})
    repeat = client.post(MANUAL, json={"content": CONTENT, "source": " library-b "})
    assert first.status_code == other.status_code == repeat.status_code == 200
    a, b, cached = first.json(), other.json(), repeat.json()
    assert a["trace_id"] != b["trace_id"]
    assert a["replay"]["status"] == b["replay"]["status"] == "MISS"
    assert cached["replay"]["status"] == "HIT"
    assert cached["trace_id"] == b["trace_id"] == cached["replay"]["original_trace_id"]
    assert a["replay"]["input_fingerprint"] == cached["replay"]["input_fingerprint"]
    assert a["source"]["submitted_by"] == "library-a"
    assert b["source"]["submitted_by"] == cached["source"]["submitted_by"] == "library-b"
    assert b["schema_version"] == "1.0.0"
    assert b["processing_trace"]["status"] == "SUCCESS"
    assert b["provenance"]["vision_runtime_invoked"] is False
    assert b["downstream"]["ready_for_processing"] is True
    assert b["trace_id"] in caplog.text
    assert other.headers["X-Request-ID"] in caplog.text


def test_concurrent_manual_replay_converges_on_the_original_trace(client, monkeypatch):
    service = ManualIntelligenceService()
    process_text = service._process_intelligence_text
    barrier = Barrier(2, timeout=15)

    def process_concurrently(content):
        barrier.wait()
        return process_text(content)

    monkeypatch.setattr(service, "_process_intelligence_text", process_concurrently)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.process, CONTENT, "same-submission")
        second = pool.submit(service.process, CONTENT, "same-submission")
        a, b = first.result(), second.result()
    assert a["trace_id"] == b["trace_id"]
    assert {a["replay"]["status"], b["replay"]["status"]} == {"HIT", "MISS"}


@pytest.mark.parametrize("body", [{}, {"content": None}, {"content": []}, {"content": 12}])
def test_manual_rejects_missing_or_incorrect_required_fields(client, body):
    response = client.post(MANUAL, json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "content"]


def test_manual_rejects_malformed_json(client):
    response = client.post(MANUAL, content=b'{"content":', headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"


def test_manual_rejects_blank_content_with_governed_failure(client, caplog):
    caplog.set_level("INFO", logger="uvicorn.error.samachar.ingestion")
    response = client.post(MANUAL, json={"content": "  "})
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "INVALID_MANUAL_INPUT"
    assert body["processing_trace"]["status"] == "FAILED"
    assert body["downstream"]["ready_for_processing"] is False
    assert body["trace_id"] in caplog.text
    assert response.headers["X-Request-ID"] in caplog.text


def test_satellite_rejects_non_finite_metadata(client):
    response = client.post(
        SATELLITE,
        content=b'{"feed_id":"DEMO","timestamp_utc":"2026-12-09T00:00:00Z","metadata":{"ratio":NaN}}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "INVALID_SATELLITE_INPUT"
    assert body["downstream"]["ready_for_processing"] is False


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid-assurance-token"}])
def test_authenticated_samachar_route_rejects_missing_or_invalid_bearer(headers):
    unauth_client = TestClient(app)
    response = unauth_client.post("/api/news-analysis", json={"url": "https://example.com"}, headers=headers)
    assert response.status_code == 401
    expected_detail = "Invalid authentication token" if headers else "Authentication required"
    assert response.json()["detail"] == expected_detail


def test_ingest_bucket_fallback_respects_env_guard(tmp_path, monkeypatch):
    class FailingBucket:
        def store_artifact(self, metadata):
            raise RuntimeError("Invalid parent_hash")

    temp = tmp_path / "uploads"
    temp.mkdir()
    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(temp))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "outputs"))
    monkeypatch.setattr("main.BucketClient", FailingBucket)
    ingest_client = TestClient(app, headers=_assurance_auth_headers())

    # Default (unset) returns 500 BUCKET_PERSISTENCE_ERROR
    monkeypatch.delenv("SAMACHAR_ALLOW_LOCAL_BUCKET_FALLBACK", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")
    resp_default = ingest_client.post("/api/ingest", files={"file": ("note.txt", b"Hello Samachar", "text/plain")})
    assert resp_default.status_code == 500
    assert resp_default.json()["error"]["code"] == "BUCKET_PERSISTENCE_ERROR"

    # Opt-in in development succeeds with local_fallback metadata
    monkeypatch.setenv("SAMACHAR_ALLOW_LOCAL_BUCKET_FALLBACK", "true")
    resp_dev = ingest_client.post("/api/ingest", files={"file": ("note.txt", b"Hello Samachar", "text/plain")})
    assert resp_dev.status_code == 200, resp_dev.text
    assert resp_dev.json()["bucket_artifact"]["status"] == "local_fallback"

    # Production rejects fallback with the documented flag and with accidental opt-in.
    monkeypatch.setenv("ENVIRONMENT", "production")
    for flag in ("false", "true"):
        monkeypatch.setenv("SAMACHAR_ALLOW_LOCAL_BUCKET_FALLBACK", flag)
        response = ingest_client.post(
            "/api/ingest", files={"file": ("note.txt", b"Hello Samachar", "text/plain")}
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "BUCKET_PERSISTENCE_ERROR"
    assert list(temp.iterdir()) == []
