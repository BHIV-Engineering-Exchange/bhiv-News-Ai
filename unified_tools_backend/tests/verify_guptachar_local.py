"""Verify the Guptachar HTTP contract across a local backend restart with synthetic data."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


ISSUER = "local-guptachar-assurance"
AUDIENCE = "local-samachar"
SYNTHETIC_TEXT = "The synthetic library plans to open a reading room on Monday."


@contextmanager
def running_backend(env):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    backend = Path(__file__).resolve().parents[1]
    server_code = "import os,sys,uvicorn; sys.path.insert(0, os.getcwd()); uvicorn.run('main:app', host='127.0.0.1', port=int(sys.argv[1]))"
    server = subprocess.Popen([sys.executable, "-c", server_code, str(port)], cwd=backend, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30) as client:
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError("Local backend exited before reporting healthy")
                try:
                    client.get("/health", timeout=1).raise_for_status()
                    break
                except httpx.TransportError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Local backend did not start")
            yield client
    finally:
        server.terminate()
        server.wait(timeout=10)


def bearer(key, subject, permissions, expires):
    token = jwt.encode({"sub": subject, "iss": ISSUER, "aud": AUDIENCE,
                        "exp": expires, "permissions": permissions}, key, algorithm="RS256")
    return {"Authorization": f"Bearer {token}"}


def record(label, response, expected):
    assert response.status_code == expected, (label, response.status_code, expected)
    request_id = response.headers.get("x-request-id")
    print(json.dumps({"check": label, "http_status": response.status_code, "request_id": request_id}))
    return request_id


def main():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    now = datetime.now(timezone.utc)
    owner = bearer(key, "fixture-owner", ["guptachar:ingest", "guptachar:query", "guptachar:retrieve"], now + timedelta(minutes=5))
    unrelated = bearer(key, "fixture-other", ["guptachar:query", "guptachar:retrieve"], now + timedelta(minutes=5))
    expired = bearer(key, "fixture-owner", ["guptachar:retrieve"], now - timedelta(minutes=5))
    insufficient = bearer(key, "fixture-owner", [], now + timedelta(minutes=5))
    with TemporaryDirectory(prefix="guptachar-http-assurance-") as storage:
        env = {**os.environ, "GUPTACHAR_JWT_PUBLIC_KEY": public_key.decode(),
               "GUPTACHAR_JWT_ISSUER": ISSUER, "GUPTACHAR_JWT_AUDIENCE": AUDIENCE,
               "SAMACHAR_ENABLE_DEMO_LOGIN": "false", "OUTPUT_STORAGE_ROOT": storage,
               "MONGODB_URL": "", "ENABLE_OPENAI": "0", "ENABLE_GROK": "0", "BUCKET_URL": ""}
        with running_backend(env) as client:
            record("demo login disabled", client.post("/api/login", json={"username": "demo", "password": "demo123"}), 404)
            result = client.post("/api/v1/guptachar/ingest", json={"text": SYNTHETIC_TEXT}, headers=owner)
            ingest = record("restricted ingest", result, 200)
            trace = result.json()["trace_id"]
            assert result.json()["classification"]["sensitivity_level"] == "restricted"

        target = f"/api/v1/guptachar/intelligence/{trace}"
        with running_backend(env) as client:
            allowed = record("owner retrieval after restart", client.get(target, headers=owner), 200)
            missing = record("missing identity", client.get(target), 401)
            record("expired identity", client.get(target, headers=expired), 401)
            record("insufficient permission", client.get(target, headers=insufficient), 403)
            other = record("other owner", client.get(target, headers=unrelated), 404)
            record("public trace retrieval", client.get(f"/api/intelligence/{trace}"), 403)
            query = client.get("/api/v1/intelligence/query")
            record("public query", query, 200)
            assert trace not in query.text and SYNTHETIC_TEXT not in query.text

        raw = (Path(storage) / "guptachar_audit.jsonl").read_text(encoding="utf-8")
        assert SYNTHETIC_TEXT not in raw and owner["Authorization"] not in raw
        events = {event["request_id"]: event for event in map(json.loads, raw.splitlines())}
        for request_id, outcome in [(ingest, "ALLOWED"), (allowed, "ALLOWED"), (missing, "DENIED_401"), (other, "DENIED_404")]:
            assert events[request_id]["outcome"] == outcome and events[request_id]["trace_id"] == trace
            assert events[request_id]["timestamp"] and events[request_id]["actor"] and events[request_id]["action"]
        print(json.dumps({"check": "audit correlation and restricted persistence", "trace_id": trace, "result": "PASS"}))


if __name__ == "__main__":
    main()
