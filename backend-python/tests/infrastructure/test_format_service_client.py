"""What goes over the wire to the SOS File Format Service, and what is read back."""

import asyncio
import json

import httpx

from app.infrastructure.format_service.format_service_client import FormatServiceClient, OutageMarker
from app.infrastructure.timing import ServerTiming, current_timing

EO = "https://dfg-sos.github.io/ontologies/eo-formats.owl"
GEOTIFF = "https://dfg-sos.github.io/ontologies/eo-formats#GeoTIFF"
COG = "https://dfg-sos.github.io/ontologies/eo-formats#COG"


def _client(handler) -> FormatServiceClient:
    return FormatServiceClient("http://format/api/v1/", timeout=5, transport=httpx.MockTransport(handler))


def test_a_label_is_looked_up_by_format_and_ontology():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://format/api/v1/format-info"
        assert json.loads(request.content) == {"format_identifier": GEOTIFF, "ontology_schema_url": EO}
        return httpx.Response(200, json={"label": "GeoTIFF", "comment": "ignored"})

    assert asyncio.run(_client(handler).get_format_label(GEOTIFF, EO)) == "GeoTIFF"


def test_compatibility_asks_whether_the_output_satisfies_the_input():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "http://format/api/v1/compatibility"
        assert json.loads(request.content) == {
            "expected_format": GEOTIFF,
            "actual_format": COG,
            "ontology_schema_url": EO,
        }
        return httpx.Response(200, json={"compatible": True, "message": "ignored"})

    assert asyncio.run(_client(handler).check_compatibility(GEOTIFF, COG, EO)) is True


def test_a_failing_service_is_no_answer_not_an_error():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": {"unknown_formats": [GEOTIFF]}})

    client = _client(handler)
    assert asyncio.run(client.get_format_label(GEOTIFF, EO)) is None
    assert asyncio.run(client.check_compatibility(GEOTIFF, COG, EO)) is None


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _counting_client(handler, outage: OutageMarker) -> tuple[FormatServiceClient, list[httpx.Request]]:
    calls: list[httpx.Request] = []

    def counting(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    client = FormatServiceClient(
        "http://format/api/v1", timeout=5, transport=httpx.MockTransport(counting), outage=outage
    )
    return client, calls


def test_after_an_outage_the_service_is_not_asked_until_the_cooldown_is_over():
    clock = _Clock()
    up = False

    def handler(request: httpx.Request) -> httpx.Response:
        if not up:
            raise httpx.ReadTimeout("hangs", request=request)
        return httpx.Response(200, json={"compatible": True, "label": "GeoTIFF"})

    client, calls = _counting_client(handler, OutageMarker(cooldown=30, clock=clock))

    assert asyncio.run(client.check_compatibility(GEOTIFF, COG, EO)) is None
    # marked down: neither kind of request reaches the service
    assert asyncio.run(client.check_compatibility(GEOTIFF, COG, EO)) is None
    assert asyncio.run(client.resolve_labels({GEOTIFF, COG}, EO)) == {GEOTIFF: None, COG: None}
    assert len(calls) == 1

    up = True
    clock.now = 30
    assert asyncio.run(client.check_compatibility(GEOTIFF, COG, EO)) is True
    assert asyncio.run(client.get_format_label(GEOTIFF, EO)) == "GeoTIFF"
    assert len(calls) == 3


def test_a_retry_that_fails_again_marks_the_service_down_anew():
    clock = _Clock()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client, calls = _counting_client(handler, OutageMarker(cooldown=30, clock=clock))
    asyncio.run(client.check_compatibility(GEOTIFF, COG, EO))
    clock.now = 30
    asyncio.run(client.check_compatibility(GEOTIFF, COG, EO))
    clock.now = 59
    asyncio.run(client.check_compatibility(GEOTIFF, COG, EO))
    assert len(calls) == 2


def test_an_error_answer_is_no_outage():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": {"unknown_formats": [GEOTIFF]}})

    client, calls = _counting_client(handler, OutageMarker(cooldown=30, clock=_Clock()))
    asyncio.run(client.check_compatibility(GEOTIFF, COG, EO))
    asyncio.run(client.check_compatibility(GEOTIFF, COG, EO))
    assert len(calls) == 2


def test_the_calls_and_the_services_own_timing_land_in_the_request_timing():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"compatible": True}, headers={"Server-Timing": "resolve;dur=2.5, check;dur=1"})

    async def two_checks() -> ServerTiming:
        timing = ServerTiming()
        token = current_timing.set(timing)
        try:
            for _ in range(2):
                await _client(handler).check_compatibility(GEOTIFF, COG, EO)
        finally:
            current_timing.reset(token)
        return timing

    durations = asyncio.run(two_checks()).durations
    assert {"ffs", "ffs-client"} <= durations.keys()
    # a step recorded twice adds up
    assert durations["ffs-resolve"] == 5.0 and durations["ffs-check"] == 2.0


def test_a_shared_http_client_serves_every_call_and_stays_open():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={"compatible": True, "label": "GeoTIFF"})

    async def run() -> httpx.AsyncClient:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        client = FormatServiceClient("http://format/api/v1", timeout=5, http=http)
        assert await client.check_compatibility(GEOTIFF, COG, EO) is True
        assert await client.get_format_label(GEOTIFF, EO) == "GeoTIFF"
        return http

    http = asyncio.run(run())
    assert calls == ["/api/v1/compatibility", "/api/v1/format-info"]
    assert not http.is_closed
