"""Every response says in its Server-Timing header how long the backend took."""

import httpx
import pytest

pytestmark = pytest.mark.anyio


async def test_every_response_has_a_total_in_its_server_timing(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")

    name, _, duration = response.headers["server-timing"].partition(";dur=")
    assert name == "total" and float(duration) >= 0
