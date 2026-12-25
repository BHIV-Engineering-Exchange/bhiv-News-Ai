from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

import database
from main import app


@pytest.fixture(autouse=True)
def reset_db_globals():
    orig_mgr = database._db_manager
    orig_err = database._db_connection_error
    yield
    database._db_manager = orig_mgr
    database._db_connection_error = orig_err


def test_health_reports_sqlite_connected(tmp_path, monkeypatch):
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "local.db"))
    database._db_manager = None
    database._db_connection_error = None
    database.init_db()

    with TestClient(app) as client:
        resp = client.get("/health")      
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["app_status"] == "ok"
    assert body["services"]["database"] == {
        "connected": True,
        "initialized": True,
        "type": "sqlite",
        "error": None,
    }


def test_health_reports_sqlite_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "broken.db"))
    database._db_manager = None
    database._db_connection_error = None
    mgr = database.init_db()
    assert mgr is not None

    def fail_open():
        raise OSError("disk I/O error")

    monkeypatch.setattr(mgr, "_open_sqlite_connection", fail_open)
    monkeypatch.setattr("database.init_db", lambda: mgr)
    with TestClient(app) as client:
        resp = client.get("/health")
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["app_status"] == "ok"
    assert body["services"]["database"]["connected"] is False
    assert body["services"]["database"]["type"] == "sqlite"
    assert "disk I/O error" in body["services"]["database"]["error"]


def test_health_reports_mongodb_connected_with_mock(monkeypatch):
    fake_client = MagicMock()
    fake_client.admin.command.return_value = {"ok": 1}
    fake_mgr = database.DatabaseManager.__new__(database.DatabaseManager)
    fake_mgr.use_sqlite = False
    fake_mgr.client = fake_client
    fake_mgr.db = MagicMock()
    database._db_manager = fake_mgr
    database._db_connection_error = None
    monkeypatch.setattr("database.init_db", lambda: fake_mgr)

    with TestClient(app) as client:
        resp = client.get("/health")
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["services"]["database"]["connected"] is True
    assert body["services"]["database"]["type"] == "mongodb"
    assert body["services"]["database"]["error"] is None


def test_health_reports_mongodb_unavailable_and_redacts_secrets(monkeypatch):
    database._db_manager = None
    database._db_connection_error = (
        "Connection failed for mongodb+srv://secret_user:secret_pass@cluster.example.net/db"
    )
    monkeypatch.setattr("database.init_db", lambda: None)

    with TestClient(app) as client:
        resp = client.get("/health")
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["services"]["database"]["connected"] is False
    assert body["services"]["database"]["type"] == "unavailable"
    assert "secret_user" not in body["services"]["database"]["error"]
    assert "secret_pass" not in body["services"]["database"]["error"]
    assert "<redacted-uri>" in body["services"]["database"]["error"]


def test_health_missing_mongodb_url_falls_back_to_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("MONGODB_URL", "")
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "fallback.db"))
    database._db_manager = None
    database._db_connection_error = None

    with TestClient(app) as client:
        resp = client.get("/health")
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["services"]["database"]["type"] == "sqlite"
    assert body["services"]["database"]["connected"] is True


def test_sqlite_crud_persists_across_manager_restart(tmp_path):
    db_file = str(tmp_path / "persist.db")
    mgr1 = database.DatabaseManager(db_path=db_file)
    assert mgr1.add_scraped_news({
        "id": "sam-db-001",
        "url": "https://example.org/news/1",
        "category": "policy",
        "content": "Synthetic local persistence item",
    })
    assert mgr1.log_api_usage("/health", "local-tester", 200, 0.012)
    mgr1.close()

    mgr2 = database.DatabaseManager(db_path=db_file)
    items = mgr2.get_scraped_news(limit=10)
    assert len(items) == 1
    assert items[0]["id"] == "sam-db-001"
    stats = mgr2.get_api_usage_stats(days=1)
    assert stats["total_requests"] == 1
    assert mgr2.delete_scraped_news("sam-db-001") is True
    assert mgr2.get_scraped_news_count() == 0
    mgr2.close()


def test_readiness_returns_503_when_database_unavailable(monkeypatch):
    database._db_manager = None
    database._db_connection_error = "MongoDB unreachable"
    monkeypatch.setattr("database.init_db", lambda: None)

    with TestClient(app) as client:
        resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "not_ready"
    assert resp.json()["services"]["database"]["connected"] is False


def test_readiness_returns_200_when_sqlite_connected(tmp_path, monkeypatch):
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "ready.db"))
    database._db_manager = None
    database._db_connection_error = None

    with TestClient(app) as client:
        resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ready"
    assert resp.json()["services"]["database"]["connected"] is True
