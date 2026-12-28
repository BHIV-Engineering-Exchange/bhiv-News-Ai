import base64
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from fastapi.testclient import TestClient

from main import app


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@pytest.fixture
def tantra_keys(monkeypatch, tmp_path):
    # Generate real Ed25519 keypair (Sarathi EdDSA)
    ed_priv = ed25519.Ed25519PrivateKey.generate()
    ed_pub = ed_priv.public_key()
    ed_pub_raw = ed_pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    ed_jwk = {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": _b64u(ed_pub_raw),
        "alg": "EdDSA",
        "kid": "test-ed25519-kid",
        "use": "sig",
    }

    # Generate real RSA keypair (Sarathi RS256)
    rsa_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rsa_pub = rsa_priv.public_key()
    rsa_nums = rsa_pub.public_numbers()
    n_bytes = rsa_nums.n.to_bytes((rsa_nums.n.bit_length() + 7) // 8, "big")
    e_bytes = rsa_nums.e.to_bytes((rsa_nums.e.bit_length() + 7) // 8, "big")
    rsa_jwk = {
        "kty": "RSA",
        "n": _b64u(n_bytes),
        "e": _b64u(e_bytes),
        "alg": "RS256",
        "kid": "test-rsa-kid",
        "use": "sig",
    }

    # Generate separate Guptachar RS256 issuer keypair
    gup_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    gup_pub_pem = gup_priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")

    monkeypatch.setenv("TANTRA_SARATHI_JWKS_JSON", json.dumps({"keys": [ed_jwk, rsa_jwk]}))
    monkeypatch.setenv("TANTRA_JWT_ISSUER", "tantra-sarathi")
    monkeypatch.setenv("TANTRA_JWT_AUDIENCE", "tantra-bridge")
    monkeypatch.setenv("TANTRA_JTI_STORE_PATH", str(tmp_path / "jti.db"))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "output"))
    monkeypatch.setenv("GUPTACHAR_JWT_PUBLIC_KEY", gup_pub_pem)
    monkeypatch.setenv("GUPTACHAR_JWT_ISSUER", "guptachar-auth")
    monkeypatch.setenv("GUPTACHAR_JWT_AUDIENCE", "guptachar-api")

    return {
        "ed_priv": ed_priv,
        "rsa_priv": rsa_priv,
        "gup_priv": gup_priv,
        "tmp_path": tmp_path,
    }


def _sign_sarathi(keys, *, alg="EdDSA", trace_id=None, execution_id=None, jti=None, iss="tantra-sarathi", aud="tantra-bridge", exp_delta=300, iat_delta=0, include_cet=True, kid=None):
    trace_id = trace_id or str(uuid.uuid4())
    execution_id = execution_id or str(uuid.uuid4())
    jti = jti or str(uuid.uuid4())
    now = int(datetime.now(timezone.utc).timestamp())
    cet_hash = hashlib.sha256(f"{trace_id}:{execution_id}".encode("utf-8")).hexdigest()
    claims = {
        "trace_id": trace_id,
        "execution_id": execution_id,
        "actor": "tantra-execution",
        "sub": "tantra-execution",
        "roles": ["ecosystem-reader"],
        "iss": iss,
        "aud": aud,
        "jti": jti,
        "iat": now + iat_delta,
        "exp": now + exp_delta,
    }
    if include_cet:
        claims["cet_hash"] = cet_hash

    if alg == "EdDSA":
        token = jwt.encode(claims, keys["ed_priv"], algorithm="EdDSA", headers={"kid": kid or "test-ed25519-kid"})
    elif alg == "RS256":
        token = jwt.encode(claims, keys["rsa_priv"], algorithm="RS256", headers={"kid": kid or "test-rsa-kid"})
    else:
        token = jwt.encode(claims, "hs-secret-key-32-bytes-minimum!!", algorithm="HS256", headers={"kid": "test-ed25519-kid"})
    return token, trace_id, execution_id, cet_hash


def _sign_guptachar(keys, *, sub="agent-1", permissions=None):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": sub,
        "tenant_id": "tenant-a",
        "iss": "guptachar-auth",
        "aud": "guptachar-api",
        "iat": now,
        "exp": now + timedelta(minutes=10),
        "permissions": permissions if permissions is not None else ["guptachar:ingest", "guptachar:query", "guptachar:read:any"],
    }
    return jwt.encode(claims, keys["gup_priv"], algorithm="RS256")


def test_tantra_health_and_capability_discovery(tantra_keys):
    client = TestClient(app)
    h = client.get("/api/v1/tantra/health")
    assert h.status_code == 200
    assert h.json()["status"] == "healthy"
    assert h.json()["capabilities_count"] == 6

    # Default public discovery hides restricted Guptachar capabilities
    caps = client.get("/api/v1/tantra/capabilities")
    assert caps.status_code == 200
    ids = {c["capability_id"] for c in caps.json()["capabilities"]}
    assert "cap-samachar-intelligence-query" in ids
    assert "cap-guptachar-ingest" not in ids

    # Restricted discovery or contract requires Guptachar clearance
    assert client.get("/api/v1/tantra/capabilities?boundary=guptachar").status_code == 403
    assert client.get("/api/v1/tantra/capabilities/cap-guptachar-ingest/contract").status_code == 401

    gup_tok = _sign_guptachar(tantra_keys)
    caps_gup = client.get(
        "/api/v1/tantra/capabilities?boundary=guptachar",
        headers={"X-Guptachar-Authorization": f"Bearer {gup_tok}"},
    )
    assert caps_gup.status_code == 200
    assert {c["capability_id"] for c in caps_gup.json()["capabilities"]} == {
        "cap-guptachar-ingest",
        "cap-guptachar-query",
        "cap-guptachar-retrieve",
    }

    contract_gup = client.get(
        "/api/v1/tantra/capabilities/cap-guptachar-ingest/contract",
        headers={"X-Guptachar-Authorization": f"Bearer {gup_tok}"},
    )
    assert contract_gup.status_code == 200

    contract = client.get("/api/v1/tantra/capabilities/cap-samachar-quantum-bridge/contract")
    assert contract.status_code == 200
    assert contract.json()["access_endpoint"] == "/api/v1/tantra/execute"

    assert client.get("/api/v1/tantra/capabilities/cap-nonexistent/contract").status_code == 404


def test_tantra_auth_security_and_replay_protection(tantra_keys):
    client = TestClient(app)

    # 1. Missing token -> 401
    r = client.post("/api/v1/tantra/execute", json={"workload": "cap-samachar-intelligence-query", "trace_id": "t1", "execution_id": "e1"})
    assert r.status_code == 401

    # 2. Unsupported HS256 -> 401
    tok_hs, t_id, e_id, cet = _sign_sarathi(tantra_keys, alg="HS256")
    r = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok_hs}"},
        json={"workload": "cap-samachar-intelligence-query", "trace_id": t_id, "execution_id": e_id, "cet_hash": cet},
    )
    assert r.status_code == 401

    # 3. Expired, wrong issuer, wrong audience, future iat, unknown kid -> 401
    for kwargs in [
        {"exp_delta": -600},
        {"iss": "evil-issuer"},
        {"aud": "wrong-aud"},
        {"iat_delta": 600},
        {"kid": "unknown-kid"},
    ]:
        tok, t_id, e_id, cet = _sign_sarathi(tantra_keys, **kwargs)
        r = client.post(
            "/api/v1/tantra/execute",
            headers={"Authorization": f"Bearer {tok}"},
            json={"workload": "cap-samachar-intelligence-query", "trace_id": t_id, "execution_id": e_id, "cet_hash": cet},
        )
        assert r.status_code == 401

    # 4. ID mutation / CET hash mismatch -> 400
    tok, t_id, e_id, cet = _sign_sarathi(tantra_keys)
    r = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok}"},
        json={"workload": "cap-samachar-intelligence-query", "trace_id": "mutated-trace", "execution_id": e_id, "cet_hash": cet},
    )
    assert r.status_code == 400

    # 5. Valid EdDSA succeeds once, then JTI replay is rejected -> 401
    tok_ed, t_id, e_id, cet = _sign_sarathi(tantra_keys, alg="EdDSA")
    payload = {"workload": {"capability_id": "cap-samachar-intelligence-query"}, "trace_id": t_id, "execution_id": e_id, "cet_hash": cet}
    r1 = client.post("/api/v1/tantra/execute", headers={"Authorization": f"Bearer {tok_ed}"}, json=payload)
    assert r1.status_code == 200
    assert r1.json()["output"]["access_scope"] == "public_samachar_only"

    r2 = client.post("/api/v1/tantra/execute", headers={"Authorization": f"Bearer {tok_ed}"}, json=payload)
    assert r2.status_code == 401
    assert "replay" in r2.json()["detail"].lower()

    # 6. Valid RS256 also works
    tok_rs, t_id, e_id, cet = _sign_sarathi(tantra_keys, alg="RS256")
    r3 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok_rs}"},
        json={"workload": {"capability_id": "cap-samachar-intelligence-query"}, "trace_id": t_id, "execution_id": e_id, "cet_hash": cet},
    )
    assert r3.status_code == 200


def test_tantra_public_manual_ingest_and_quantum_bridge_fallback(tantra_keys):
    client = TestClient(app)

    # Public manual ingest
    tok1, t1, e1, c1 = _sign_sarathi(tantra_keys)
    r1 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok1}"},
        json={
            "workload": {"capability_id": "cap-samachar-manual-ingest", "text": "Port infrastructure update in Mumbai."},
            "trace_id": t1,
            "execution_id": e1,
            "cet_hash": c1,
        },
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["boundary"] == "samachar"
    assert body1["samachar_trace_id"].startswith("SAM-TNT-")
    assert body1["output_sha256"]

    # Quantum Bridge classical fallback (works without QCG)
    tok2, t2, e2, c2 = _sign_sarathi(tantra_keys)
    r2 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok2}"},
        json={
            "workload": {
                "capability_id": "cap-samachar-quantum-bridge",
                "allow_quantum": True,
                "workload_type": "SAMACHAR_SIGNAL_RANKING",
                "signals": [{"signal_id": "sig-1", "weight": 0.9}],
                "classical_fallback_acceptable": True,
            },
            "trace_id": t2,
            "execution_id": e2,
            "cet_hash": c2,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["classical_first_preserved"] is True

    # Quantum Bridge blocks GUP-* restricted source_trace_id
    tok3, t3, e3, c3 = _sign_sarathi(tantra_keys)
    r3 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok3}"},
        json={
            "workload": {
                "capability_id": "cap-samachar-quantum-bridge",
                "workload_type": "SAMACHAR_SIGNAL_RANKING",
                "source_trace_id": "GUP-12345",
            },
            "trace_id": t3,
            "execution_id": e3,
            "cet_hash": c3,
        },
    )
    assert r3.status_code == 403


def test_tantra_guptachar_dual_auth_and_redaction(tantra_keys):
    client = TestClient(app)

    # 1. TANTRA token alone CANNOT access Guptachar -> 401
    tok1, t1, e1, c1 = _sign_sarathi(tantra_keys)
    r1 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok1}"},
        json={
            "workload": {"capability_id": "cap-guptachar-ingest", "text": "TOP SECRET FIELD REPORT"},
            "trace_id": t1,
            "execution_id": e1,
            "cet_hash": c1,
        },
    )
    assert r1.status_code == 401

    # 2. Wrong Guptachar permission -> 403
    tok2, t2, e2, c2 = _sign_sarathi(tantra_keys)
    gup_readonly = _sign_guptachar(tantra_keys, permissions=["guptachar:query"])
    r2 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok2}", "X-Guptachar-Authorization": f"Bearer {gup_readonly}"},
        json={
            "workload": {"capability_id": "cap-guptachar-ingest", "text": "TOP SECRET FIELD REPORT"},
            "trace_id": t2,
            "execution_id": e2,
            "cet_hash": c2,
        },
    )
    assert r2.status_code == 403

    # 3. Valid dual auth -> 200, metadata-only redacted response (no secret text leaked to TANTRA/Bucket)
    tok3, t3, e3, c3 = _sign_sarathi(tantra_keys)
    gup_full = _sign_guptachar(tantra_keys)
    r3 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok3}", "X-Guptachar-Authorization": f"Bearer {gup_full}"},
        json={
            "workload": {"capability_id": "cap-guptachar-ingest", "text": "CLASSIFIED_ALPHA_PAYLOAD", "geo": "Sector-7"},
            "trace_id": t3,
            "execution_id": e3,
            "cet_hash": c3,
        },
    )
    assert r3.status_code == 200
    body3 = r3.json()
    assert body3["boundary"] == "guptachar"
    assert body3["redacted"] is True
    assert "CLASSIFIED_ALPHA_PAYLOAD" not in json.dumps(body3)
    gup_trace_id = body3["samachar_trace_id"]
    assert gup_trace_id.startswith("GUP-")

    # 4. Retrieve own record with least-privilege guptachar:retrieve (without read:any)
    gup_owner_retrieve = _sign_guptachar(tantra_keys, sub="agent-1", permissions=["guptachar:retrieve", "guptachar:query"])
    tok4, t4, e4, c4 = _sign_sarathi(tantra_keys)
    r4 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok4}", "X-Guptachar-Authorization": f"Bearer {gup_owner_retrieve}"},
        json={
            "workload": {"capability_id": "cap-guptachar-retrieve", "target_trace_id": gup_trace_id},
            "trace_id": t4,
            "execution_id": e4,
            "cet_hash": c4,
        },
    )
    assert r4.status_code == 200
    assert r4.json()["redacted"] is True
    assert "CLASSIFIED_ALPHA_PAYLOAD" not in json.dumps(r4.json())

    # 5. Different principal without read:any is denied -> 403
    gup_other = _sign_guptachar(tantra_keys, sub="agent-other", permissions=["guptachar:retrieve"])
    tok5, t5, e5, c5 = _sign_sarathi(tantra_keys)
    r5 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok5}", "X-Guptachar-Authorization": f"Bearer {gup_other}"},
        json={
            "workload": {"capability_id": "cap-guptachar-retrieve", "target_trace_id": gup_trace_id},
            "trace_id": t5,
            "execution_id": e5,
            "cet_hash": c5,
        },
    )
    assert r5.status_code == 403

    # 6. Query via TANTRA also returns redacted metadata only
    tok6, t6, e6, c6 = _sign_sarathi(tantra_keys)
    r6 = client.post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {tok6}", "X-Guptachar-Authorization": f"Bearer {gup_owner_retrieve}"},
        json={
            "workload": {"capability_id": "cap-guptachar-query", "geo": "Sector-7"},
            "trace_id": t6,
            "execution_id": e6,
            "cet_hash": c6,
        },
    )
    assert r6.status_code == 200
    assert r6.json()["output"]["redacted"] is True

    # 7. Durable JTI replay guard survives restart
    from runtime.tantra_participant import JtiReplayGuard
    g1 = JtiReplayGuard(db_path=str(tantra_keys["tmp_path"] / "restart_jti.db"))
    g1.check_and_record("jti-persist-1")
    g2 = JtiReplayGuard(db_path=str(tantra_keys["tmp_path"] / "restart_jti.db"))
    with pytest.raises(Exception) as exc_info:
        g2.check_and_record("jti-persist-1")
    assert getattr(exc_info.value, "status_code", None) == 401

    audit_file = tantra_keys["tmp_path"] / "output" / "guptachar_audit.jsonl"
    assert audit_file.exists()
    audit_lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(audit_lines) >= 5

def test_tantra_quantum_opt_out_skips_canonical_bridge(tantra_keys, monkeypatch):
    def unexpected_bridge():
        pytest.fail("Quantum Bridge started despite an explicit opt-out")

    monkeypatch.setattr("runtime.tantra_participant.QuantumBridgeService", unexpected_bridge)
    token, trace_id, execution_id, cet_hash = _sign_sarathi(tantra_keys)
    response = TestClient(app).post(
        "/api/v1/tantra/execute",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "workload": {"capability_id": "cap-samachar-quantum-bridge", "allow_quantum": False},
            "trace_id": trace_id,
            "execution_id": execution_id,
            "cet_hash": cet_hash,
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Quantum Bridge capability requires allow_quantum=true"
