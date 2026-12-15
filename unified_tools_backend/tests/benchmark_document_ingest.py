"""Measure loopback document ingestion. Requires psutil in addition to test dependencies."""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread
import time

import httpx
import psutil


MIB = 1024 * 1024
SERVER = """
import main
import uvicorn
class BenchmarkBucket:
    def store_artifact(self, payload):
        return {'artifact_id': 'local-benchmark-fixture'}
main.BucketClient = BenchmarkBucket
uvicorn.run(main.app, host='127.0.0.1', port=int(__import__('sys').argv[1]), access_log=False)
"""


def wait_for_server(base, server):
    with httpx.Client(trust_env=False, timeout=1) as client:
        for _ in range(120):
            if server.poll() is not None:
                raise RuntimeError("Loopback process exited")
            try:
                client.get(f"{base}/health").raise_for_status()
                return
            except httpx.TransportError:
                time.sleep(0.25)
    raise RuntimeError("Loopback process failed to start")


def sample_file(path, size):
    line = b"The Pune public library opens a reading room on Monday.\n"
    batch = line * 1024
    remaining = size
    digest = hashlib.sha256()
    with path.open("wb") as target:
        while remaining:
            chunk = batch[:remaining]
            target.write(chunk)
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def upload(base, path, expected_hash):
    with httpx.Client(trust_env=False, timeout=180) as client, path.open("rb") as source:
        result = client.post(f"{base}/api/ingest", files={"file": (path.name, source, "text/plain")})
    status = result.status_code
    if status == 200:
        assert result.json()["input_fingerprint"] == expected_hash
        assert result.json()["size_bytes"] == path.stat().st_size
    return {"status": status, "response_bytes": len(result.content), "input_hash_verified": status == 200}


def measure(server, temp, base, path, expected_hash, concurrent):
    process = psutil.Process(server.pid)
    initial = process.memory_info().rss
    peak = initial
    peak_temp = 0
    stopped = Event()

    def sample():
        nonlocal peak, peak_temp
        while not stopped.is_set():
            peak = max(peak, process.memory_info().rss)
            usage = 0
            for entry in temp.iterdir():
                try:
                    usage += entry.stat().st_size
                except FileNotFoundError:
                    continue
            peak_temp = max(peak_temp, usage)
            stopped.wait(0.01)

    monitor = Thread(target=sample)
    start = time.perf_counter()
    monitor.start()
    try:
        with ThreadPoolExecutor(max_workers=concurrent) as pool:
            futures = [pool.submit(upload, base, path, expected_hash) for _ in range(concurrent)]
            results = [future.result() for future in futures]
    finally:
        stopped.set()
        monitor.join()
    clean = not any(temp.iterdir())
    print(json.dumps({"input_bytes": path.stat().st_size, "concurrent": concurrent,
                      "initial_rss_mib": round(initial / MIB, 2), "peak_rss_mib": round(peak / MIB, 2),
                      "peak_upload_temp_bytes": peak_temp, "upload_temp_clean": clean,
                      "elapsed_seconds": round(time.perf_counter() - start, 3), "results": results}), flush=True)
    assert clean
    expected_status = 200 if path.stat().st_size <= MIB else 413
    assert all(item["status"] == expected_status for item in results), results


def main():
    backend = Path(__file__).resolve().parents[1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="samachar-benchmark-") as root:
        workspace = Path(root)
        uploads = workspace / "uploads"
        uploads.mkdir()
        env = {**os.environ, "OUTPUT_STORAGE_ROOT": str(workspace / "output"),
               "SAMACHAR_UPLOAD_TEMP_DIR": str(uploads), "MAX_UPLOAD_SIZE_BYTES": str(MIB),
               "MONGODB_URL": "", "ENABLE_OPENAI": "0", "ENABLE_GROK": "0"}
        server = subprocess.Popen([sys.executable, "-c", SERVER, str(port)], cwd=backend, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_for_server(base, server)
            path = workspace / "synthetic.txt"
            assert upload(base, path, sample_file(path, 4096))["status"] == 200
            for size, concurrency in [(MIB, 1), (10 * MIB, 1), (50 * MIB, 1), (100 * MIB, 1), (MIB // 4, 2)]:
                measure(server, uploads, base, path, sample_file(path, size), concurrency)
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == "__main__":
    main()
