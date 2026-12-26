from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
import jwt
import pytest
from unittest.mock import AsyncMock

import database
from main import app


def _mint_token(secret: str, claims: dict, expired: bool = False) -> str:
    now = datetime.now(timezone.utc)
    exp = now - timedelta(minutes=5) if expired else now + timedelta(minutes=15)
    payload = {
        "user_id": "usr_test_1",
        "email": "tester@blackholeinfiverse.com",
        "allowedApps": ["samachar"],
        "isGuest": False,
        "lifecycle_status": "ACTIVE",
        "exp": exp,
        **claims,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def test_health_and_root_are_public(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 200


def test_missing_expired_and_invalid_tokens_return_401(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    with TestClient(app) as client:
        # Missing cookie and Bearer
        resp = client.post("/api/vet", json={"data": {}, "criteria": {}})
        assert resp.status_code == 401

        # Invalid token
        resp_bad = client.post(
            "/api/vet",
            json={"data": {}, "criteria": {}},
            cookies={"blackhole_token": "not-a-valid-jwt"},
        )
        assert resp_bad.status_code == 401

        # Expired token
        expired_tok = _mint_token("test-bhiv-secret", {}, expired=True)
        resp_exp = client.post(
            "/api/vet",
            json={"data": {}, "criteria": {}},
            cookies={"blackhole_token": expired_tok},
        )
        assert resp_exp.status_code == 401


def test_guest_mode_allows_reads_and_blocks_writes_with_signin_required(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    monkeypatch.setenv("BHIV_AUTH_STRICT", "false")
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "guest_test.db"))
    database._db_manager = None
    database._db_connection_error = None

    guest_tok = _mint_token(
        "test-bhiv-secret",
        {"user_id": "guest_abc123", "email": None, "isGuest": True, "allowedApps": ["samachar"]},
    )

    with TestClient(app) as client:
        read_resp = client.get("/api/scraped-news", cookies={"blackhole_token": guest_tok})
        assert read_resp.status_code == 200

        export_resp = client.get("/exports/weekly_report.json", cookies={"blackhole_token": guest_tok})
        assert export_resp.status_code == 200

        write_resp = client.post(
            "/api/v1/intelligence/manual",
            json={"content": "Test news item", "source": "operator"},
            cookies={"blackhole_token": guest_tok},
        )
        assert write_resp.status_code == 403
        body = write_resp.json()
        assert body["code"] == "signin_required"
        assert body["error"] == "Sign in to continue"


def test_real_user_cookie_and_bearer_fallback_succeed(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    token = _mint_token("test-bhiv-secret", {"roles": ["analyst"], "tenant_id": "bhiv-core"})

    with TestClient(app) as client:
        cookie_resp = client.post(
            "/api/validate-url",
            json={"url": "https://example.com/news"},
            cookies={"blackhole_token": token},
        )
        assert cookie_resp.status_code == 200
        assert cookie_resp.json()["success"] is True

        bearer_resp = client.post(
            "/api/validate-url",
            json={"url": "https://example.com/news"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert bearer_resp.status_code == 200
        assert bearer_resp.json()["success"] is True


def test_app_acl_and_lifecycle_revocation_return_403(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    wrong_app_tok = _mint_token("test-bhiv-secret", {"allowedApps": ["gurukul"]})
    suspended_tok = _mint_token("test-bhiv-secret", {"lifecycle_status": "SUSPENDED"})

    with TestClient(app) as client:
        resp_app = client.post(
            "/api/validate-url",
            json={"url": "https://example.com/news"},
            cookies={"blackhole_token": wrong_app_tok},
        )
        assert resp_app.status_code == 403
        assert resp_app.json()["code"] == "app_not_allowed"

        resp_suspended = client.post(
            "/api/validate-url",
            json={"url": "https://example.com/news"},
            cookies={"blackhole_token": suspended_tok},
        )
        assert resp_suspended.status_code == 403
        assert resp_suspended.json()["code"] == "account_inactive"


def test_strict_mode_blocks_unauthenticated_and_guest_reads(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-bhiv-secret")
    monkeypatch.setenv("BHIV_AUTH_STRICT", "true")
    monkeypatch.delenv("MONGODB_URL", raising=False)
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "strict_test.db"))
    database._db_manager = None
    database._db_connection_error = None

    guest_tok = _mint_token(
        "test-bhiv-secret",
        {"user_id": "guest_strict", "isGuest": True},
    )
    real_tok = _mint_token("test-bhiv-secret", {})

    with TestClient(app) as client:
        assert client.get("/api/scraped-news").status_code == 401
        assert client.get("/api/scraped-news", cookies={"blackhole_token": guest_tok}).status_code == 403
        assert client.get("/api/scraped-news", cookies={"blackhole_token": real_tok}).status_code == 200


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/v1/news-feed"),
    ("GET", "/api/v1/news-feed/sources"),
    ("POST", "/api/v1/news-feed/refresh"),
    ("POST", "/api/unified-news-workflow"),
    ("POST", "/api/fast-news-workflow"),
    ("POST", "/api/ingest"),
    ("GET", "/api/v1/stt/health"),
    ("POST", "/api/v1/stt/transcribe"),
    ("POST", "/api/vet"),
    ("POST", "/api/summarize"),
    ("POST", "/api/v1/guptachar/truth-query"),
    ("GET", "/api/v1/guptachar/records/test-trace"),
])
def test_production_route_rejections(monkeypatch, method, path):
    secret = "samachar-auth-fixture-signing-key"
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("BHIV_AUTH_STRICT", "true")
    with TestClient(app) as client:
        assert client.request(method, path).status_code == 401
        for claims in (
            {"allowedApps": ["gurukul"]},
            {"lifecycle_status": "REVOKED"},
            {"isGuest": True},
        ):
            auth = {"Authorization": "Bearer " + _mint_token(secret, claims)}
            assert client.request(method, path, headers=auth).status_code == 403


@pytest.mark.parametrize("strict", ["false", "true"])
def test_feed_guest_boundary_and_real_user_writes(monkeypatch, strict):
    secret = "samachar-auth-fixture-signing-key"
    monkeypatch.setenv("JWT_SECRET", secret)
    monkeypatch.setenv("BHIV_AUTH_STRICT", strict)
    feed = AsyncMock(return_value={"items": []})
    monkeypatch.setattr("news_feed.rss_service.SamacharNewsFeedService.get_feed", feed)
    guest = {"Authorization": "Bearer " + _mint_token(secret, {"isGuest": True})}
    with TestClient(app) as client:
        for path in ("/api/v1/news-feed", "/api/v1/news-feed/sources"):
            assert client.get(path, headers=guest).status_code == (200 if strict == "false" else 403)
        for path in ("/api/v1/news-feed/refresh", "/api/ingest"):
            assert client.post(path, headers=guest).status_code == 403
            assert client.post(path).status_code == 401
    assert feed.await_count == (1 if strict == "false" else 0)


@pytest.mark.parametrize("enabled", ["false", "true"])
def test_production_disables_demo_login_even_with_opt_in(monkeypatch, enabled):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SAMACHAR_ENABLE_DEMO_LOGIN", enabled)
    with TestClient(app) as client:
        response = client.post("/api/login", json={"username": "demo", "password": "unused"})
    assert response.status_code == 404
