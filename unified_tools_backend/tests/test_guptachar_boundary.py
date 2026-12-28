"""
test_guptachar_boundary.py — Executable Tests for Samachar / Guptachar Runtime Activation

Covers:
  - Public Samachar query filtering (strips Guptachar before results/signals/summary)
  - Unauthorized (401), invalid token (401), and insufficient permission (403) rejection
  - Authorized Guptachar ingestion, query, and direct retrieval
  - Public direct retrieval (GET /api/intelligence/{trace_id}) blocking restricted Guptachar records (403)
  - Fail-closed classification for missing/invalid/low-truth metadata
  - Append-only audit logging without secret/payload leakage
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from main import app, create_access_token
from runtime.guptachar_boundary import classify_intelligence_record


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    return TestClient(app)


@pytest.fixture(scope="module")
def issuer_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def issuer_token(issuer_key, monkeypatch):
    public_key = issuer_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    monkeypatch.setenv("GUPTACHAR_JWT_PUBLIC_KEY", public_key.decode())
    monkeypatch.setenv("GUPTACHAR_JWT_ISSUER", "assurance-issuer")
    monkeypatch.setenv("GUPTACHAR_JWT_AUDIENCE", "assurance-audience")

    def issue(subject="operator", permissions=("ingest", "query", "retrieve"), *, signing_key=issuer_key, claim_overrides=None, **overrides):
        claims = {
            "sub": subject,
            "tenant_id": "tenant-a",
            "iss": "assurance-issuer",
            "aud": "assurance-audience",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            "permissions": [f"guptachar:{permission}" for permission in permissions],
            **overrides,
            **(claim_overrides or {}),
        }
        return jwt.encode(claims, signing_key, algorithm="RS256")

    return issue


def test_demo_login_is_opt_in_and_public_only(client, monkeypatch):
    credentials = {"username": "demo", "password": "demo123"}
    monkeypatch.delenv("SAMACHAR_ENABLE_DEMO_LOGIN", raising=False)
    assert client.post("/api/login", json=credentials).status_code == 404
    monkeypatch.setenv("SAMACHAR_ENABLE_DEMO_LOGIN", "true")
    response = client.post("/api/login", json=credentials)
    assert response.status_code == 200
    assert response.json()["role"] == "public"


def test_public_samachar_query_never_exposes_guptachar(client: TestClient):
    resp_post = client.post("/api/v1/intelligence/query", json={"registry": "demo"})
    assert resp_post.status_code == 200
    data = resp_post.json()
    assert data["access_scope"] == "public_samachar_only"
    assert data["route"] == "samachar"
    assert len(data["results"]) >= 1
    for item in data["results"]:
        assert item["route"] == "samachar"
        assert item["is_sensitive"] is False
        assert int(item["truth_level"]) >= 2

    resp_get = client.get("/api/v1/intelligence/query?registry=demo")
    assert resp_get.status_code == 200
    assert resp_get.json()["route"] == "samachar"


def test_guptachar_endpoints_reject_unauth_invalid_and_public_role(client: TestClient):
    # 1. Missing token -> 401
    r1 = client.post("/api/v1/guptachar/query", json={"registry": "demo"})
    assert r1.status_code == 401

    # 2. Invalid token -> 401
    r2 = client.post(
        "/api/v1/guptachar/ingest",
        json={"text": "Classified maritime movement near Sector 9."},
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert r2.status_code == 401

    # 3. Valid public ('demo') JWT -> 403 Forbidden
    demo_token = create_access_token({"sub": "demo", "role": "public"})
    demo_headers = {"Authorization": f"Bearer {demo_token}"}

    r3_ingest = client.post(
        "/api/v1/guptachar/ingest",
        json={"text": "Classified maritime movement near Sector 9."},
        headers=demo_headers,
    )
    assert r3_ingest.status_code == 403

    r3_query = client.post(
        "/api/v1/guptachar/query",
        json={"registry": "demo"},
        headers=demo_headers,
    )
    assert r3_query.status_code == 403

    r3_get = client.get("/api/v1/guptachar/intelligence/GUP-TEST-001", headers=demo_headers)
    assert r3_get.status_code == 403


def test_authorized_guptachar_ingest_query_retrieve_and_public_block(client: TestClient, tmp_path, issuer_token):
    admin_token = issuer_token()
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    secret_text = "CONFIDENTIAL: Unverified naval transponder anomaly at 18.9N 72.8E."
    ingest_resp = client.post(
        "/api/v1/guptachar/ingest",
        json={
            "text": secret_text,
            "source_name": "field_unit_7",
            "source_type": "guptachar_manual",
            "truth_level": 1,
            "geo": "mumbai_coast",
        },
        headers=admin_headers,
    )
    assert ingest_resp.status_code == 200
    body = ingest_resp.json()
    trace_id = body["trace_id"]
    assert body["route"] == "guptachar"
    assert body["sensitivity_level"] == "restricted"
    assert body["classification"]["is_sensitive"] is True

    # Authorized Guptachar retrieval succeeds
    ret_resp = client.get(f"/api/v1/guptachar/intelligence/{trace_id}", headers=admin_headers)
    assert ret_resp.status_code == 200
    ret_data = ret_resp.json()
    assert ret_data["route"] == "guptachar"
    assert ret_data["canonical_intelligence"]["classification"]["sensitivity_level"] == "restricted"

    # Authorized Guptachar query returns mixed/restricted results
    q_resp = client.post(
        "/api/v1/guptachar/query",
        json={"registry": "demo", "restricted_only": True},
        headers=admin_headers,
    )
    assert q_resp.status_code == 200
    q_data = q_resp.json()
    assert q_data["access_scope"] == "guptachar_authorized"
    assert q_data["route"] == "guptachar"
    assert all(item["route"] == "guptachar" for item in q_data["results"])

    assert trace_id in {item["event_id"] for item in q_data["results"]}

    # The fresh record is visible using the metadata supplied during ingestion.
    intake_query = client.post(
        "/api/v1/guptachar/query",
        json={"geo": "mumbai_coast", "restricted_only": True},
        headers=admin_headers,
    )
    assert [item["event_id"] for item in intake_query.json()["results"]] == [trace_id]
    pub_ret = client.get(f"/api/intelligence/{trace_id}")
    assert pub_ret.status_code == 403
    assert "RESTRICTED_RECORD_ACCESS_DENIED" in json.dumps(pub_ret.json())

    # Audit log contains metadata without leaking secret_text or JWT token
    audit_file = tmp_path / "guptachar_audit.jsonl"
    assert audit_file.exists()
    audit_raw = audit_file.read_text(encoding="utf-8")
    assert secret_text not in audit_raw
    assert admin_token not in audit_raw
    events = [json.loads(line) for line in audit_raw.strip().splitlines()]
    assert any(e["action"] == "guptachar_ingest" and e["outcome"] == "ALLOWED" for e in events)
    assert any(e["action"] == "public_retrieve_blocked" and e["outcome"] == "DENIED_403" for e in events)


def test_permissions_and_record_scope(client, issuer_token):
    intake = "/api/v1/guptachar/ingest"
    query = "/api/v1/guptachar/query"
    headers = {"Authorization": f"Bearer {issuer_token(permissions=('ingest',))}"}
    body = {"text": "Synthetic library note", "geo": "scope-fixture"}
    response = client.post(intake, json=body, headers=headers)
    assert response.status_code == 200
    trace = response.json()["trace_id"]
    read = f"/api/v1/guptachar/intelligence/{trace}"
    assert client.get(read, headers=headers).status_code == 403
    other_headers = {"Authorization": f"Bearer {issuer_token(subject='another-operator')}"}
    assert client.get(read, headers=other_headers).status_code == 403
    assert client.post(query, json={"geo": "scope-fixture"}, headers=other_headers).json()["results"] == []
    review_headers = {"Authorization": f"Bearer {issuer_token(subject='reviewer', permissions=('retrieve', 'read:any'))}"}
    assert client.get(read, headers=review_headers).status_code == 200
    other_tenant = {"Authorization": f"Bearer {issuer_token(permissions=('retrieve', 'query', 'read:any'), tenant_id='tenant-b')}"}
    assert client.get(read, headers=other_tenant).status_code == 403
    assert client.post(query, json={"geo": "scope-fixture"}, headers=other_tenant).json()["results"] == []
    wrong_audience = {"Authorization": f"Bearer {issuer_token(aud='another-service')}"}
    assert client.get(read, headers=wrong_audience).status_code == 401


def test_denial_audit_correlates_without_recording_invalid_input(client, issuer_token, tmp_path):
    endpoint = "/api/v1/guptachar/ingest"
    invalid = "synthetic-invalid-credential"
    invalid_response = client.post(endpoint, json={"text": "library"}, headers={"Authorization": f"Bearer {invalid}"})
    assert invalid_response.status_code == 401
    marker = "synthetic-request-content"
    response = client.post(
        endpoint, json={"text": marker, "truth_level": {"sample": marker}},
        headers={"Authorization": f"Bearer {issuer_token()}"},
    )
    assert response.status_code == 422
    assert marker not in response.text
    raw = (tmp_path / "guptachar_audit.jsonl").read_text(encoding="utf-8")
    assert marker not in raw and invalid not in raw
    events = {event["request_id"]: event for event in map(json.loads, raw.splitlines())}
    assert events[invalid_response.headers["x-request-id"]]["outcome"] == "DENIED_401"
    assert events[response.headers["x-request-id"]]["outcome"] == "DENIED_422"


def test_unknown_registry_and_unclassified_legacy_read_are_denied(client, monkeypatch):
    assert client.get("/api/v1/intelligence/query", params={"registry": "unknown"}).status_code == 400

    class FixtureBucket:
        def get_artifact(self, trace_id):
            return {"trace_id": trace_id, "intelligence": {"content": "synthetic legacy data"}}

    monkeypatch.setattr("main.BucketClient", FixtureBucket)
    response = client.get("/api/intelligence/SAM-LEGACY")
    assert response.status_code == 403
    assert "synthetic legacy data" not in response.text


def test_restricted_processing_has_a_separate_replay_scope(client, issuer_token):
    body = {"text": "The synthetic library opens Tuesday.", "source_name": "library"}
    headers = {"Authorization": f"Bearer {issuer_token()}"}
    intake = client.post("/api/v1/guptachar/ingest", json=body, headers=headers)
    assert intake.status_code == 200

    public_token = create_access_token(
        {
            "sub": "public_user",
            "user_id": "public_user",
            "allowedApps": ["samachar"],
            "isGuest": False,
            "lifecycle_status": "ACTIVE",
        }
    )
    public = client.post(
        "/api/v1/intelligence/manual",
        json={"content": body["text"], "source": "library"},
        headers={"Authorization": f"Bearer {public_token}"},
    )
    assert public.status_code == 200
    assert public.json()["replay"]["status"] == "MISS"
    assert public.json()["source"]["submitted_by"] == "library"


def test_fail_closed_classification_metadata():
    assert classify_intelligence_record({})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": "invalid", "truth_level": 3})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": 1})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": "NaN"})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": 2})["route"] == "samachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": 7})["route"] == "guptachar"
    assert classify_intelligence_record({"classification": [], "is_sensitive": False, "truth_level": 2})["route"] == "guptachar"


@pytest.mark.parametrize("case", ["issuer", "expired", "early", "invalid_date"])
def test_restricted_query_requires_valid_issuer_and_lifetime(client, issuer_token, case):
    now = datetime.now(timezone.utc)
    claims = {
        "issuer": {"iss": "unapproved-fixture-issuer"},
        "expired": {"exp": now - timedelta(minutes=5)},
        "early": {"nbf": now + timedelta(minutes=2)},
        "invalid_date": {"nbf": None},
    }
    token = issuer_token(**claims[case])
    response = client.post("/api/v1/guptachar/query", json={}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


@pytest.mark.parametrize("configured_key", [None, "invalid fixture verification key"])
def test_incomplete_issuer_configuration_never_authorizes(client, issuer_token, monkeypatch, configured_key):
    token = issuer_token()
    if configured_key is None:
        monkeypatch.delenv("GUPTACHAR_JWT_PUBLIC_KEY")
    else:
        monkeypatch.setenv("GUPTACHAR_JWT_PUBLIC_KEY", configured_key)
    response = client.post("/api/v1/guptachar/query", json={}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_permissions_claim_must_be_a_list_of_strings(client, issuer_token):
    token = issuer_token(claim_overrides={"permissions": ["guptachar:query", None]})
    response = client.post("/api/v1/guptachar/query", json={}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


def test_valid_claims_require_the_configured_signing_key(client, issuer_token):
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = issuer_token(signing_key=other_key)
    response = client.post("/api/v1/guptachar/query", json={}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_guptachar_accepts_only_rs256(client, issuer_token, issuer_key):
    valid_token = issuer_token()
    claims = jwt.decode(valid_token, issuer_key.public_key(), algorithms=["RS256"], audience="assurance-audience")
    for algorithm, key in [("RS384", issuer_key), ("none", None)]:
        token = jwt.encode(claims, key, algorithm=algorithm)
        response = client.post("/api/v1/guptachar/query", json={}, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
