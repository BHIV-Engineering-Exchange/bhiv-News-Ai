from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

from main import app


def _auth_headers(secret: str) -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": "stt-test-user",
            "user_id": "stt-test-user",
            "email": "stt@local.test",
            "role": "user",
            "allowedApps": ["samachar"],
            "lifecycle_status": "ACTIVE",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def test_stt_health_requires_read_access_and_reports_online(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "stt-test-secret-key-at-least-32-bytes")
    fake_resp = MagicMock(status_code=200, content=b'{"status":"healthy"}')
    fake_resp.json.return_value = {"status": "healthy"}

    fake_client = AsyncMock()
    fake_client.get.return_value = fake_resp
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False
    monkeypatch.setattr("runtime.stt_client.httpx.AsyncClient", lambda **_: fake_client)

    with TestClient(app) as client:
        resp = client.get("/api/v1/stt/health", headers=_auth_headers("stt-test-secret-key-at-least-32-bytes"))
    assert resp.status_code == 200
    assert resp.json()["status"] == "online"


def test_stt_transcribe_enforces_auth_and_validates_format(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "stt-test-secret-key-at-least-32-bytes")
    headers = _auth_headers("stt-test-secret-key-at-least-32-bytes")

    with TestClient(app) as client:
        unauth = client.post("/api/v1/stt/transcribe", files={"audio": ("clip.wav", b"RIFF", "audio/wav")})
        assert unauth.status_code == 401

        bad_ext = client.post(
            "/api/v1/stt/transcribe",
            headers=headers,
            files={"audio": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 415


def test_stt_transcribe_forwards_to_samachar_stt_and_returns_trace(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "stt-test-secret-key-at-least-32-bytes")
    headers = _auth_headers("stt-test-secret-key-at-least-32-bytes")
    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {
        "success": True,
        "text": "Samachar audio test",
        "language": "en",
        "duration": 1.25,
        "segments": [{"id": 0, "start": 0.0, "end": 1.25, "text": "Samachar audio test"}],
    }

    fake_client = AsyncMock()
    fake_client.post.return_value = fake_resp
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = False
    monkeypatch.setattr("runtime.stt_client.httpx.AsyncClient", lambda **_: fake_client)

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/stt/transcribe",
            headers=headers,
            files={"audio": ("browser-recording.webm", b"webm-bytes", "audio/webm;codecs=opus")},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["trace_id"].startswith("SAM-STT-")
    assert body["text"] == "Samachar audio test"
    assert len(body["segments"]) == 1
