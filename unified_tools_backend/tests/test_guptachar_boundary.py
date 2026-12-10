"""
test_guptachar_boundary.py — Executable Tests for Samachar / Guptachar Runtime Activation

Covers:
  - Public Samachar query filtering (strips Guptachar before results/signals/summary)
  - Unauthorized (401), invalid token (401), and public-role (403) rejection on Guptachar endpoints
  - Authorized Guptachar ingestion, query, and direct retrieval (classical-only, no quantum)
  - Public direct retrieval (GET /api/intelligence/{trace_id}) blocking restricted Guptachar records (403)
  - Fail-closed classification for missing/invalid/low-truth metadata
  - Append-only audit logging without secret/payload leakage
"""

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from main import app
from runtime.guptachar_boundary import classify_intelligence_record
from runtime.output_store import OutputStore


@pytest.fixture
def client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path))
    return TestClient(app)


def _login(client: TestClient, username: str, password: str) -> str:
    resp = client.post("/api/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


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
    demo_token = _login(client, "demo", "demo123")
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


def test_authorized_guptachar_ingest_query_retrieve_and_public_block(client: TestClient, tmp_path, monkeypatch):
    admin_token = _login(client, "admin", "admin123")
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

    # Public retrieval endpoint MUST block restricted Guptachar records (403)
    class FakeBucket:
        def get_artifact(self, tid):
            stored, _ = OutputStore(str(tmp_path)).read_by_trace_id(tid)
            return stored

    monkeypatch.setattr("main.BucketClient", FakeBucket)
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


def test_fail_closed_classification_metadata():
    assert classify_intelligence_record({})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": "invalid", "truth_level": 3})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": 1})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": "NaN"})["route"] == "guptachar"
    assert classify_intelligence_record({"is_sensitive": False, "truth_level": 2})["route"] == "samachar"
