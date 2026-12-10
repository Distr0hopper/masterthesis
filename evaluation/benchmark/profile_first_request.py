"""Profiles the first /compatibility request of a fresh backend process, like a newly started
worker in E2 case B, and prints the Server-Timing of three requests in a row. Runs inside the
backend container on registry-server; token and body as compat_probe.py sends them:
  docker compose cp evaluation/benchmark/profile_first_request.py backend:/tmp/
  docker compose cp body.json backend:/tmp/
  docker compose exec -T backend sh -c 'PYTHONPATH=/app python /tmp/profile_first_request.py <token> /tmp/body.json'
"""

import asyncio
import cProfile
import io
import json
import pstats
import sys
import time

t0 = time.perf_counter()
from app.infrastructure.format_service.format_service_client import open_shared_http  # noqa: E402
from app.main import app  # noqa: E402

import httpx  # noqa: E402

print(f"import app: {(time.perf_counter() - t0) * 1000:.0f} ms")

token, body = sys.argv[1], json.load(open(sys.argv[2]))


async def main() -> None:
    open_shared_http()  # what the lifespan does; ASGITransport runs no lifespan
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://x") as client:
        for i in range(3):
            profiler = cProfile.Profile()
            started = time.perf_counter()
            profiler.enable()
            r = await client.post("/compatibility", json=body, headers={"Authorization": f"Bearer {token}"})
            profiler.disable()
            print(f"request {i + 1}: {r.status_code} {(time.perf_counter() - started) * 1000:.0f} ms  {r.headers.get('server-timing')}")
            if i == 0:
                out = io.StringIO()
                pstats.Stats(profiler, stream=out).sort_stats("cumulative").print_stats(45)
                print(out.getvalue())


asyncio.run(main())
