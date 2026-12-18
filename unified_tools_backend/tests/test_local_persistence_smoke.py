from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
import jwt

import database
from main import app
from runtime.replay_store import ReplayStore


def _mint_real_user_token(secret: str) -> str:
    return jwt.encode(
        {
            "user_id": "usr_smoke_1",
            "email": "smoke@blackholeinfiverse.com",
            "allowedApps": ["samachar"],
            "isGuest": False,
            "lifecycle_status": "ACTIVE",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        secret,
        algorithm="HS256",
    )


def test_sqlite_persistence_across_restarts(tmp_path, monkeypatch):
    db_file = tmp_path / "news_ai_local.db"
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))

    database._db_manager = None
    database._db_connection_error = None
    manager1 = database.init_db()
    assert manager1 is not None
    assert manager1.use_sqlite is True
    assert db_file.is_file()

    saved = manager1.add_scraped_news(
        {
            "id": "smoke-item-1",
            "url": "https://example.com/smoke-1",
            "scrapedAt": "2026-12-07T12:00:00Z",
            "category": "general",
            "content": "Smoke test news article.",
        }
    )
    assert saved is True
    manager1.close()

    # Simulate process restart: reset global singleton and re-initialize from the same file.
    database._db_manager = None
    database._db_connection_error = None
    manager2 = database.init_db()
    assert manager2 is not None
    items = manager2.get_scraped_news()
    assert len(items) == 1
    assert items[0]["id"] == "smoke-item-1"
    assert items[0]["url"] == "https://example.com/smoke-1"
    manager2.close()


def test_health_and_manual_intelligence_without_external_services(tmp_path, monkeypatch):
    db_file = tmp_path / "api_smoke.db"
    replay_file = tmp_path / "replay_store.json"
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.delenv("BUCKET_URL", raising=False)
    monkeypatch.delenv("VISION_RUNTIME_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("REPLAY_STORE_PATH", str(replay_file))
    monkeypatch.setenv("JWT_SECRET", "smoke-bhiv-secret")

    database._db_manager = None
    database._db_connection_error = None
    ReplayStore.clear()

    token = _mint_real_user_token("smoke-bhiv-secret")

    with TestClient(app) as client:
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "healthy"

        manual_payload = {
            "content": "ISRO launched a communication satellite from Sriharikota on December 7, 2026.",
            "source": "operator",
        }
        # Unauthenticated request is rejected
        assert client.post("/api/v1/intelligence/manual", json=manual_payload).status_code == 401

        first_resp = client.post(
            "/api/v1/intelligence/manual",
            json=manual_payload,
            cookies={"blackhole_token": token},
        )
        assert first_resp.status_code == 200
        first_data = first_resp.json()
        assert first_data["replay"]["status"] == "MISS"
        assert first_data["trace_id"].startswith("SAM-")

        # Simulate restart and verify ReplayStore serves a HIT from replay_store.json.
        ReplayStore._records.clear()
        ReplayStore._loaded_path = None

        second_resp = client.post(
            "/api/v1/intelligence/manual",
            json=manual_payload,
            cookies={"blackhole_token": token},
        )
        assert second_resp.status_code == 200
        second_data = second_resp.json()
        assert second_data["replay"]["status"] == "HIT"
        assert second_data["replay"]["original_trace_id"] == first_data["trace_id"]
