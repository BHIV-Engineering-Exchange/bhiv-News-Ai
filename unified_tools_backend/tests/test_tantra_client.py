"""Tests for TantraClient, OutputStore correlation mapping, and Guptachar export guard."""

from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
import jwt
import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from main import app  # noqa: E402
from runtime.output_store import OutputStore  # noqa: E402
from runtime.tantra_client import TantraClient  # noqa: E402


def _mint_token(*, is_guest: bool = False, roles=None) -> str:
    payload = {
        "user_id": "guest_tan" if is_guest else "usr_tantra_test",
        "email": None if is_guest else "analyst@blackholeinfiverse.com",
        "roles": roles or ([] if is_guest else ["analyst"]),
        "allowedApps": ["samachar"],
        "isGuest": is_guest,
        "lifecycle_status": "ACTIVE",
    }
    return jwt.encode(payload, "test-tantra-secret-min-32-chars!!", algorithm="HS256")


@pytest.fixture
def tantra_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-tantra-secret-min-32-chars!!")
    monkeypatch.setenv("BHIV_AUTH_STRICT", "false")
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    monkeypatch.delenv("TANTRA_BASE_URL", raising=False)
    monkeypatch.delenv("TANTRA_BUCKET_URL", raising=False)
    store = OutputStore()
    return TestClient(app), store


def _seed_public_record(store: OutputStore, trace_id: str = "SAM-QBG-abc123def456"):
    doc = {
        "trace_id": trace_id,
        "execution_id": "EXEC-QBG-111222333444",
        "schema_version": "1.0.0",
        "classification": {
            "route": "samachar",
            "sensitivity_level": "public",
            "is_sensitive": False,
        },
        "summary": "Public infrastructure resilience summary.",
    }
    store.write_result(
        doc,
        execution_id="EXEC-QBG-111222333444",
        input_fingerprint="sha256:samplefingerprint",
    )
    return doc


def test_tantra_unconfigured_and_auth_boundaries(tantra_env):
    client, _ = tantra_env
    guest_headers = {"Authorization": f"Bearer {_mint_token(is_guest=True)}"}
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    # Health allows read access in Option A guest mode and honestly reports not_configured
    health = client.get("/api/v1/tantra/core-health", headers=guest_headers)
    assert health.status_code == 200
    assert health.json()["status"] == "not_configured"
    assert health.json()["configured"] is False

    # Guest cannot initiate TANTRA write operation
    guest_post = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-QBG-abc123def456"},
        headers=guest_headers,
    )
    assert guest_post.status_code == 403

    # Real user receives honest 503 BLOCKED when TANTRA_BASE_URL is unset
    unconfigured = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-QBG-abc123def456"},
        headers=user_headers,
    )
    assert unconfigured.status_code == 503
    assert unconfigured.json()["error_code"] == "TANTRA_NOT_CONFIGURED"


def test_tantra_blocks_guptachar_records_without_http_call(tantra_env, monkeypatch):
    client, store = tantra_env
    monkeypatch.setenv("TANTRA_BASE_URL", "http://tantra.test:3009")
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    called = []

    class _ExplodingAsyncClient:
        def __init__(self, *args, **kwargs):
            called.append("init")

    monkeypatch.setattr("runtime.tantra_client.httpx.AsyncClient", _ExplodingAsyncClient)

    # 1) GUP- prefix blocked
    gup_resp = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "GUP-RESTRICTED-01"},
        headers=user_headers,
    )
    assert gup_resp.status_code == 403
    assert gup_resp.json()["error_code"] == "TANTRA_RESTRICTED_BLOCKED"

    # 2) Nested classification restriction in OutputStore blocked
    store.write_result(
        {
            "trace_id": "SAM-NESTED-GUP-99",
            "schema_version": "1.0.0",
            "classification": {
                "route": "guptachar",
                "sensitivity_level": "restricted",
                "is_sensitive": True,
            },
        },
        execution_id="exec-gup-99",
        input_fingerprint="sha256:gup99",
    )
    nested_resp = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-NESTED-GUP-99"},
        headers=user_headers,
    )
    assert nested_resp.status_code == 403
    assert called == []


def test_tantra_initiate_persists_correlation_idempotently_and_retrieves_bucket(tantra_env, monkeypatch):
    client, store = tantra_env
    original = _seed_public_record(store, "SAM-QBG-abc123def456")
    monkeypatch.setenv("TANTRA_BASE_URL", "http://tantra.test:3009")
    monkeypatch.setenv("TANTRA_BUCKET_URL", "http://tantra-bucket.test:3004")
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    seen_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_requests.append((request.method, str(request.url), request.content))
        if request.method == "POST" and str(request.url) == "http://tantra.test:3009/initiate":
            return httpx.Response(
                200,
                json={
                    "status": "initiated",
                    "trace_id": "TAN-TRACE-998877",
                    "execution_id": "TAN-EXEC-554433",
                },
            )
        if request.method == "GET" and str(request.url) == "http://tantra-bucket.test:3004/retrieve/TAN-TRACE-998877/TAN-EXEC-554433":
            return httpx.Response(
                200,
                json={"artifact": {"trace_id": "TAN-TRACE-998877", "result": "ok"}},
            )
        return httpx.Response(404, json={"detail": "not found"})

    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def mock_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("runtime.tantra_client.httpx.AsyncClient", mock_async_client)

    # First initiation hits TANTRA Core /initiate and records correlation
    first = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-QBG-abc123def456", "workload": "samachar-intelligence-handoff"},
        headers=user_headers,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "initiated"
    assert body["idempotent_hit"] is False
    assert body["samachar_trace_id"] == "SAM-QBG-abc123def456"
    assert body["samachar_execution_id"] == "EXEC-QBG-111222333444"
    assert body["tantra_trace_id"] == "TAN-TRACE-998877"
    assert body["tantra_execution_id"] == "TAN-EXEC-554433"
    assert body["correlation_trace_id"].startswith("SAM-TAN-")

    # Original Samachar OutputStore record must remain intact
    preserved, _ = store.read_by_trace_id("SAM-QBG-abc123def456")
    assert preserved == original

    # Sent payload preserved Samachar IDs + fingerprint
    import json
    sent_payload = json.loads(seen_requests[0][2].decode("utf-8"))
    assert sent_payload["samachar_trace_id"] == "SAM-QBG-abc123def456"
    assert sent_payload["samachar_execution_id"] == "EXEC-QBG-111222333444"
    assert sent_payload["input_fingerprint"] == "sha256:samplefingerprint"
    assert sent_payload["source_system"] == "bhiv-samachar"

    # Second identical request hits OutputStore correlation idempotently (no 2nd POST)
    second = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-QBG-abc123def456"},
        headers=user_headers,
    )
    assert second.status_code == 200
    assert second.json()["status"] == "already_initiated"
    assert second.json()["idempotent_hit"] is True
    assert sum(1 for m, _, _ in seen_requests if m == "POST") == 1

    # Correlation retrieval + optional TANTRA Bucket retrieval
    corr = client.get(
        "/api/v1/tantra/correlation/SAM-QBG-abc123def456?include_bucket=true",
        headers=user_headers,
    )
    assert corr.status_code == 200
    corr_body = corr.json()
    assert corr_body["tantra_trace_id"] == "TAN-TRACE-998877"
    assert corr_body["tantra_execution_id"] == "TAN-EXEC-554433"
    assert corr_body["tantra_bucket"]["status"] == "retrieved"
    assert corr_body["tantra_bucket"]["data"]["artifact"]["trace_id"] == "TAN-TRACE-998877"


def test_tantra_upstream_failure_does_not_write_corrupt_correlation(tantra_env, monkeypatch):
    client, store = tantra_env
    _seed_public_record(store, "SAM-QBG-offline-1")
    monkeypatch.setenv("TANTRA_BASE_URL", "http://tantra.test:3009")
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    def fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "runtime.tantra_client.httpx.AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(fail_handler), **kw),
    )

    res = client.post(
        "/api/v1/tantra/initiate",
        json={"samachar_trace_id": "SAM-QBG-offline-1"},
        headers=user_headers,
    )
    assert res.status_code == 503
    assert res.json()["error_code"] == "TANTRA_UNAVAILABLE"

    missing = client.get("/api/v1/tantra/correlation/SAM-QBG-offline-1", headers=user_headers)
    assert missing.status_code == 404
