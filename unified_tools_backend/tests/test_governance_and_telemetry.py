from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi.testclient import TestClient

import main
from auth.bhiv_auth import get_jwt_secret
from database import DatabaseManager
from runtime.replay_store import ReplayStore


def _make_token(*, roles=None, is_guest: bool = False, tenant_id: str = "tenant-a") -> str:
    payload = {
        "user_id": "guest_gup" if is_guest else "usr_gup_01",
        "email": None if is_guest else "analyst@blackholeinfiverse.com",
        "roles": roles or [],
        "tenant_id": tenant_id,
        "isGuest": is_guest,
        "allowedApps": ["samachar"],
        "lifecycle_status": "ACTIVE",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


@pytest.fixture
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "public_output"))
    monkeypatch.setenv("GUPTACHAR_STORAGE_ROOT", str(tmp_path / "guptachar_output"))
    monkeypatch.setenv("REPLAY_STORE_PATH", str(tmp_path / "replay_store.json"))
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "telemetry_test.db"))
    ReplayStore.clear()

    import database
    db_mgr = DatabaseManager(db_path=str(tmp_path / "telemetry_test.db"))
    monkeypatch.setattr(database, "_db_manager", db_mgr)
    monkeypatch.setattr(database, "_db_connection_error", None)
    main.app.dependency_overrides[main.get_db] = lambda: db_mgr
    try:
        yield TestClient(main.app), db_mgr, tmp_path
    finally:
        main.app.dependency_overrides.clear()
        ReplayStore.clear()


def test_real_telemetry_and_live_feed(isolated_runtime):
    client, db_mgr, _ = isolated_runtime
    standard_token = _make_token(roles=["viewer"])
    headers = {"Authorization": f"Bearer {standard_token}"}

    # Initial telemetry starts at 0 without fake numbers
    initial = client.get("/api/v1/telemetry", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["metrics"]["total_analyses"] == 0

    # Perform an actual API write + scraped news save
    assert db_mgr.add_scraped_news({
        "id": "live-test-1",
        "url": "https://example.com/live-1",
        "category": "technology",
        "content": "Real local telemetry verification item.",
    })
    manual = client.post(
        "/api/v1/intelligence/manual",
        json={"content": "Cargo movement verified at Chennai terminal.", "source": "ops"},
        headers=headers,
    )
    assert manual.status_code == 200

    # Telemetry reflects real recorded call + scraped item + replay entry
    updated = client.get("/api/v1/telemetry", headers=headers)
    assert updated.status_code == 200
    metrics = updated.json()["metrics"]
    assert metrics["total_analyses"] >= 1
    assert metrics["scraped_news_count"] == 1
    assert metrics["replay_store_entries"] == 1
    assert len(updated.json()["recent_activity"]) >= 1

    # Live feed returns real DB item
    feed = client.get("/api/v1/live-feed", headers=headers)
    assert feed.status_code == 200
    ids = {item["id"] for item in feed.json()["items"]}
    assert "live-test-1" in ids


def test_samachar_guptachar_boundary_isolation(isolated_runtime):
    client, _, tmp_path = isolated_runtime
    viewer_headers = {"Authorization": f"Bearer {_make_token(roles=['viewer'])}"}
    guest_headers = {"Authorization": f"Bearer {_make_token(is_guest=True)}"}
    cleared_headers = {"Authorization": f"Bearer {_make_token(roles=['admin'])}"}

    # 1. Unauthenticated, guest, and non-cleared users are blocked from Guptachar
    assert client.post("/api/v1/guptachar/truth-query", json={}).status_code == 401
    guest_resp = client.post("/api/v1/guptachar/truth-query", json={}, headers=guest_headers)
    assert guest_resp.status_code == 403
    assert guest_resp.json()["code"] == "signin_required"

    viewer_resp = client.post(
        "/api/v1/guptachar/truth-ingest",
        json={"summary": "Classified coastal patrol anomaly", "geo": "West Coast"},
        headers=viewer_headers,
    )
    assert viewer_resp.status_code == 403
    assert viewer_resp.json()["code"] == "clearance_required"

    # 2. Cleared user ingests sensitive Guptachar record with TruthIntelligence enrichment
    ingest = client.post(
        "/api/v1/guptachar/truth-ingest",
        json={
            "summary": "Strategic port movement detected",
            "geo": "Arabian Sea",
            "signal_type": "critical",
            "sources": [{"source_id": "SRC-SAT-1", "is_institutional": True}],
            "is_sensitive": True,
        },
        headers=cleared_headers,
    )
    assert ingest.status_code == 200
    body = ingest.json()
    gup_trace_id = body["trace_id"]
    assert body["boundary"] == "guptachar"
    assert body["route"] == "guptachar"
    assert body["public_exposure_allowed"] is False
    assert "truth_classification" in body["truth_intelligence"]

    # Stored strictly in guptachar_output, NOT public_output
    assert (tmp_path / "guptachar_output" / "intelligence" / gup_trace_id / "result.json").is_file()
    assert not (tmp_path / "public_output" / "intelligence" / gup_trace_id).exists()

    # 3. Cleared user can retrieve and query Guptachar records
    retrieved = client.get(f"/api/v1/guptachar/records/{gup_trace_id}", headers=cleared_headers)
    assert retrieved.status_code == 200
    assert retrieved.json()["result"]["trace_id"] == gup_trace_id

    gup_query = client.post(
        "/api/v1/guptachar/truth-query",
        json={"geo": "Arabian Sea"},
        headers=cleared_headers,
    )
    assert gup_query.status_code == 200
    assert gup_query.json()["boundary"] == "guptachar"
    assert any(row["event_id"] == body["event"]["event_id"] for row in gup_query.json()["results"])

    other_tenant = {"Authorization": f"Bearer {_make_token(roles=['admin'], tenant_id='tenant-b')}"}
    assert client.get(f"/api/v1/guptachar/records/{gup_trace_id}", headers=other_tenant).status_code == 403
    other_query = client.post("/api/v1/guptachar/truth-query", json={}, headers=other_tenant)
    assert other_query.status_code == 200
    assert all(row["event_id"] != body["event"]["event_id"] for row in other_query.json()["results"])

    # 4. Public Samachar query, live-feed, and public trace lookup NEVER expose Guptachar data
    sam_query = client.post("/api/v1/samachar/query", json={}, headers=viewer_headers)
    assert sam_query.status_code == 200
    sam_body = sam_query.json()
    assert sam_body["boundary"] == "samachar"
    assert sam_body["public_only"] is True
    assert all(r["route"] == "samachar" and r["is_sensitive"] is False for r in sam_body["results"])
    assert not any(r["event_id"] == body["event"]["event_id"] for r in sam_body["results"])

    public_trace_attempt = client.get(f"/api/v1/quantum/bridge/{gup_trace_id}", headers=viewer_headers)
    assert public_trace_attempt.status_code == 404

    feed = client.get("/api/v1/live-feed", headers=viewer_headers)
    assert feed.status_code == 200
    assert not any(item["id"] == gup_trace_id for item in feed.json()["items"])


def test_patched_live_feed_and_quantum_bridge_block_restricted_records(isolated_runtime):
    """Regression tests for DEF-SEC-01, DEF-SEC-02, and DEF-SEC-04."""
    from runtime.output_store import OutputStore

    client, _, _ = isolated_runtime
    viewer_headers = {"Authorization": f"Bearer {_make_token(roles=['viewer'])}"}
    store = OutputStore()

    # Write a synthetic nested-restricted record and an unclassified record into public OutputStore
    nested_id = "SAM-NESTED-RESTRICTED-01"
    store.write_result(
        {
            "trace_id": nested_id,
            "classification": {
                "route": "guptachar",
                "sensitivity_level": "restricted",
                "is_sensitive": True,
                "truth_level": 2,
            },
            "summary": "SYNTHETIC_NESTED_MUST_NOT_LEAK",
        },
        execution_id="exec-nested-01",
        input_fingerprint="sha256:nested01",
    )
    missing_cls_id = "SAM-MISSING-CLASS-01"
    store.write_result(
        {"trace_id": missing_cls_id, "summary": "SYNTHETIC_UNCLASSIFIED_MUST_NOT_LEAK"},
        execution_id="exec-missing-01",
        input_fingerprint="sha256:missing01",
    )

    # DEF-SEC-01: Neither nested-restricted nor missing-classification appears in /api/v1/live-feed
    feed = client.get("/api/v1/live-feed", headers=viewer_headers)
    assert feed.status_code == 200
    feed_ids = {item["id"] for item in feed.json()["items"]}
    assert nested_id not in feed_ids
    assert missing_cls_id not in feed_ids

    # DEF-SEC-04: Public quantum retrieval blocks GUP- prefix and nested-restricted record
    assert client.get("/api/v1/quantum/bridge/GUP-SYNTHETIC-01", headers=viewer_headers).status_code == 404
    assert client.get(f"/api/v1/quantum/bridge/{nested_id}", headers=viewer_headers).status_code == 404

    # DEF-SEC-02: QuantumBridge POST blocks GUP- and nested-restricted source_trace_id with 403
    qb_gup = client.post(
        "/api/v1/quantum/bridge",
        json={
            "source_trace_id": "GUP-SYNTHETIC-01",
            "workload_type": "SAMACHAR_SIGNAL_RANKING",
            "signals": [
                {"signal_id": "S1", "weight": 0.5},
                {"signal_id": "S2", "weight": 0.5},
            ],
        },
        headers=viewer_headers,
    )
    assert qb_gup.status_code == 403
    assert qb_gup.json()["error"]["code"] == "QUANTUM_BRIDGE_RESTRICTED_BLOCKED"

    qb_nested = client.post(
        "/api/v1/quantum/bridge",
        json={
            "source_trace_id": nested_id,
            "workload_type": "SAMACHAR_SIGNAL_RANKING",
            "signals": [
                {"signal_id": "S1", "weight": 0.5},
                {"signal_id": "S2", "weight": 0.5},
            ],
        },
        headers=viewer_headers,
    )
    assert qb_nested.status_code == 403
    assert qb_nested.json()["error"]["code"] == "QUANTUM_BRIDGE_RESTRICTED_BLOCKED"


def test_guptachar_set_b_enforces_rs256_and_writes_audit_log(isolated_runtime, monkeypatch):
    import json
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    client, _, tmp_path = isolated_runtime
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    monkeypatch.setenv("GUPTACHAR_JWT_PUBLIC_KEY", public_pem)
    monkeypatch.setenv("GUPTACHAR_JWT_ISSUER", "https://auth.bhiv.test")
    monkeypatch.setenv("GUPTACHAR_JWT_AUDIENCE", "guptachar-api")

    now = datetime.now(timezone.utc)
    valid_rs256 = jwt.encode(
        {
            "sub": "gup-rs256-analyst",
            "tenant_id": "tenant-a",
            "iss": "https://auth.bhiv.test",
            "aud": "guptachar-api",
            "permissions": ["guptachar:ingest", "guptachar:query", "guptachar:retrieve"],
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        private_key,
        algorithm="RS256",
    )
    wrong_aud_rs256 = jwt.encode(
        {
            "sub": "gup-rs256-analyst",
            "iss": "https://auth.bhiv.test",
            "aud": "wrong-audience",
            "permissions": ["guptachar:ingest"],
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        private_key,
        algorithm="RS256",
    )
    hs256_only = _make_token(roles=["guptachar_analyst"])

    # 1. Anonymous -> 401
    assert client.post("/api/v1/guptachar/truth-query", json={}).status_code == 401

    # 2. HS256 token rejected when RS256 is configured -> 403
    assert client.post(
        "/api/v1/guptachar/truth-ingest",
        json={"summary": "Test restricted", "geo": "Sector 7"},
        headers={"Authorization": f"Bearer {hs256_only}"},
    ).status_code == 403

    # 3. Wrong audience RS256 rejected -> 403
    assert client.post(
        "/api/v1/guptachar/truth-ingest",
        json={"summary": "Test restricted", "geo": "Sector 7"},
        headers={"Authorization": f"Bearer {wrong_aud_rs256}"},
    ).status_code == 403

    # 4. Valid RS256 succeeds and records metadata-only audit events
    ok = client.post(
        "/api/v1/guptachar/truth-ingest",
        json={"summary": "Sensitive RS256 test", "geo": "Arabian Sea"},
        headers={"Authorization": f"Bearer {valid_rs256}"},
    )
    assert ok.status_code == 200
    trace_id = ok.json()["trace_id"]

    audit_path = tmp_path / "public_output" / "guptachar_audit.jsonl"
    assert audit_path.is_file()
    events = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(e["outcome"] == "DENIED_401" and e["action"] == "governed_guptachar:query" for e in events)
    assert any(e["outcome"] == "DENIED_403" and e["action"] == "governed_guptachar:ingest" for e in events)
    assert any(
        e["outcome"] == "ALLOWED"
        and e["action"] == "governed_guptachar:ingest"
        and e["trace_id"] == trace_id
        and "Sensitive RS256 test" not in json.dumps(e)
        for e in events
    )

