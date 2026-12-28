import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
import httpx

ROOT = Path("C:/Blackhole")
OUT = ROOT / "05_Execution_Evidence"
TARGETS = {
    "Samachar": (ROOT / "samachar-weekly/unified_tools_backend", "main:app"),
    "QCG": (ROOT / "QCG", "web_server:app"),
}

async def benchmark(name, folder, app):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}/health"
    env = dict(os.environ, SQLITE_DB_PATH=str(OUT / "samachar-benchmark.db"), JWT_SECRET="weekly-local-benchmark-disposable-key")
    with (OUT / f"{name.lower()}-benchmark-server.log").open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", app, "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
            cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
                for _ in range(120):
                    if server.poll() is not None:
                        raise RuntimeError(f"server exited with code {server.returncode}")
                    try:
                        if (await client.get(url, timeout=1)).status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    await asyncio.sleep(.25)
                else:
                    raise RuntimeError("health never returned 200")
            rows = []
            for size in (100, 500, 1000):
                async with httpx.AsyncClient(
                    timeout=20, trust_env=False,
                    limits=httpx.Limits(max_connections=size, max_keepalive_connections=0),
                ) as client:
                    async def probe(gate):
                        await gate.wait()
                        start = time.perf_counter()
                        try:
                            response = await client.get(url)
                            status = str(response.status_code)
                        except httpx.RequestError as error:
                            status = type(error).__name__
                        return (time.perf_counter()-start)*1000, status

                    gate = asyncio.Event()
                    probes = [asyncio.create_task(probe(gate)) for _ in range(size)]
                    await asyncio.sleep(0)
                    started = time.perf_counter()
                    gate.set()
                    results = await asyncio.gather(*probes)
                    elapsed = time.perf_counter() - started
                timings = sorted(duration for duration, _ in results)
                statuses = Counter(status for _, status in results)
                row = {"concurrency": size, "elapsed_s": round(elapsed, 3), "statuses": dict(statuses),
                       "error_pct": 100 * (size-statuses["200"])/size}
                for percentile in (50, 95, 99):
                    row[f"p{percentile}_ms"] = round(timings[(size*percentile+99)//100-1], 2)
                rows.append(row)
            return rows
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=10)

async def main():
    results = {}
    for name, (folder, app) in TARGETS.items():
        try:
            results[name] = await benchmark(name, folder, app)
        except RuntimeError as exc:
            results[name] = {"blocked": str(exc)}
        (OUT / "weekly-loopback-results.json").write_text(json.dumps(results, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(results, indent=2))

asyncio.run(main())
