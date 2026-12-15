from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import jwt
import pytest
from fastapi.testclient import TestClient

from main import app
from auth.bhiv_auth import get_jwt_secret
from analysis.manual_intelligence_service import ManualIntelligenceService
from runtime.replay_store import ReplayStore


MANUAL = "/api/v1/intelligence/manual"
SATELLITE = "/api/v1/intelligence/satellite"
CONTENT = "The Pune library plans to open an additional reading room."


@pytest.fixture
def client():
    ReplayStore.clear()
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
    test_client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    yield test_client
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
