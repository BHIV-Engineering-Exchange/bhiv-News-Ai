"""Tests for VajraClient provenance anchoring, Guptachar non-PII guard, and read-only checks."""

import json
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


def _mint_token(*, is_guest: bool = False) -> str:
    payload = {
        "user_id": "guest_vaj" if is_guest else "usr_vajra_test",
        "email": None if is_guest else "analyst@blackholeinfiverse.com",
        "roles": [] if is_guest else ["analyst"],
        "allowedApps": ["samachar"],
        "isGuest": is_guest,
        "lifecycle_status": "ACTIVE",
    }
    return jwt.encode(payload, "test-vajra-secret-min-32-chars!!", algorithm="HS256")


@pytest.fixture
def vajra_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-vajra-secret-min-32-chars!!")
    monkeypatch.setenv("BHIV_AUTH_STRICT", "false")
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    monkeypatch.delenv("VAJRA_BASE_URL", raising=False)
    monkeypatch.delenv("VAJRA_TANTRA_SECRET", raising=False)
    return TestClient(app), OutputStore()


def test_vajra_fail_closed_and_auth_boundaries(vajra_env):
    client, _ = vajra_env
    guest_headers = {"Authorization": f"Bearer {_mint_token(is_guest=True)}"}
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    # Health allows read access and reports not_configured honestly
    health = client.get("/api/v1/vajra/health", headers=guest_headers)
    assert health.status_code == 200
    assert health.json()["status"] == "not_configured"
    assert health.json()["configured"] is False

    # Guest blocked on write
    guest_post = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "TEST-SAMACHAR-001",
            "actor_id": "usr_1",
            "capability_id": "samachar.feed.read",
            "dataset_id": "SAM-DS-001",
        },
        headers=guest_headers,
    )
    assert guest_post.status_code == 403

    # Fails closed when VAJRA_BASE_URL or VAJRA_TANTRA_SECRET missing
    missing_url = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "TEST-SAMACHAR-001",
            "actor_id": "usr_1",
            "capability_id": "samachar.feed.read",
            "dataset_id": "SAM-DS-001",
        },
        headers=user_headers,
    )
    assert missing_url.status_code == 503
    assert missing_url.json()["error_code"] == "VAJRA_NOT_CONFIGURED"


def test_vajra_blocks_guptachar_without_http_call(vajra_env, monkeypatch):
    client, store = vajra_env
    monkeypatch.setenv("VAJRA_BASE_URL", "https://vajra.test")
    monkeypatch.setenv("VAJRA_TANTRA_SECRET", "test-secret")
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}

    called = []

    class _ExplodingClient:
        def __init__(self, *a, **kw):
            called.append("init")

    monkeypatch.setattr("runtime.vajra_client.httpx.AsyncClient", _ExplodingClient)

    gup_trace = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "GUP-RESTRICTED-01",
            "actor_id": "usr_1",
            "capability_id": "guptachar.query",
            "dataset_id": "SAM-DS-001",
        },
        headers=user_headers,
    )
    assert gup_trace.status_code == 403
    assert gup_trace.json()["error_code"] == "VAJRA_RESTRICTED_BLOCKED"

    store.write_result(
        {
            "trace_id": "SAM-DS-RESTRICTED",
            "schema_version": "1.0.0",
            "classification": {
                "route": "guptachar",
                "sensitivity_level": "restricted",
                "is_sensitive": True,
            },
        },
        execution_id="exec-r1",
        input_fingerprint="sha256:r1",
    )
    gup_dataset = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "TEST-SAMACHAR-002",
            "actor_id": "usr_1",
            "capability_id": "samachar.query",
            "dataset_id": "SAM-DS-RESTRICTED",
        },
        headers=user_headers,
    )
    assert gup_dataset.status_code == 403
    assert called == []


def test_vajra_anchors_provenance_sanitizes_metadata_and_handles_conflict_and_reads(vajra_env, monkeypatch):
    client, store = vajra_env
    manifest = store.write_result(
        {
            "trace_id": "SAM-DS-PUBLIC-10",
            "schema_version": "1.0.0",
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
            },
            "summary": "Public summary",
        },
        execution_id="EXEC-DS-10",
        input_fingerprint="sha256:ds10",
    )

    monkeypatch.setenv("VAJRA_BASE_URL", "https://vajra.test")
    monkeypatch.setenv("VAJRA_TANTRA_SECRET", "vajra-shared-secret-test")
    user_headers = {"Authorization": f"Bearer {_mint_token(is_guest=False)}"}
    guest_headers = {"Authorization": f"Bearer {_mint_token(is_guest=True)}"}

    seen_posts = []
    state = {"anchored": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and str(request.url) == "https://vajra.test/api/vajra/provenance/retrieval":
            assert request.headers.get("authorization") == "Bearer vajra-shared-secret-test"
            body = json.loads(request.content.decode("utf-8"))
            seen_posts.append(body)
            if state["anchored"]:
                return httpx.Response(409, json={"detail": "Duplicate trace_id"})
            state["anchored"] = True
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "trace_id": body["trace_id"],
                    "execution_hash": "sha256:anchored001",
                },
            )
        if request.method == "GET" and str(request.url) == "https://vajra.test/api/tantra/chain-integrity":
            return httpx.Response(200, json={"intact": True, "success": True})
        if request.method == "GET" and str(request.url) == "https://vajra.test/api/tantra/records":
            return httpx.Response(
                200,
                json={
                    "count": 2,
                    "records": [
                        {"trace_id": "other-trace", "execution_hash": "sha256:other"},
                        {"trace_id": "TEST-SAMACHAR-010", "execution_hash": "sha256:anchored001"},
                    ],
                },
            )
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "runtime.vajra_client.httpx.AsyncClient",
        lambda *a, **kw: real_async_client(*a, transport=httpx.MockTransport(handler), **kw),
    )

    resp = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "TEST-SAMACHAR-010",
            "actor_id": "usr_vajra_test",
            "capability_id": "samachar.news_feed.read",
            "dataset_id": "SAM-DS-PUBLIC-10",
            "workflow_id": "TAN-WF-010",
            "record_count": 5,
            "retrieval_outcome": "SUCCESS",
            "metadata": {
                "source_system": "bhiv-samachar",
                "raw_content": "MUST_BE_STRIPPED",
                "email": "user@example.com",
                "unsigned_pqc": "MUST_BE_STRIPPED",
            },
        },
        headers=user_headers,
    )
    assert resp.status_code == 200, resp.text
    res_body = resp.json()
    assert res_body["status"] == "anchored"
    assert res_body["anchor_trace_id"].startswith("SAM-VAJ-")

    sent = seen_posts[0]
    assert sent["content_digest"] == manifest["output_sha256"]
    assert "access_grant_ref" not in sent
    assert sent["metadata"] == {"source_system": "bhiv-samachar"}

    # Duplicate trace_id returns 409 Conflict cleanly
    dup = client.post(
        "/api/v1/vajra/provenance/retrieval",
        json={
            "trace_id": "TEST-SAMACHAR-010",
            "actor_id": "usr_vajra_test",
            "capability_id": "samachar.news_feed.read",
            "dataset_id": "SAM-DS-PUBLIC-10",
        },
        headers=user_headers,
    )
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "VAJRA_TRACE_CONFLICT"

    # Read-only verification endpoints
    integrity = client.get("/api/v1/vajra/chain-integrity", headers=guest_headers)
    assert integrity.status_code == 200
    assert integrity.json()["intact"] is True

    records = client.get("/api/v1/vajra/records?trace_id=TEST-SAMACHAR-010", headers=guest_headers)
    assert records.status_code == 200
    rec_body = records.json()
    assert rec_body["matched"] is True
    assert rec_body["records"][0]["execution_hash"] == "sha256:anchored001"
