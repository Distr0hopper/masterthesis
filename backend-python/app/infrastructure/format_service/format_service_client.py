import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx

from app.config import get_settings
from app.infrastructure.format_service.requests import CompatibilityRequest, FormatInfoRequest
from app.infrastructure.timing import current_timing, record

logger = logging.getLogger("app.infrastructure.format_service.format_service_client")


class OutageMarker:
    """Remembers that the format service was unreachable, so the requests after it don't
    each wait out the timeout as well.

    Only a transport failure counts - refused, timed out, reset: an answer, even a 4xx/5xx
    about one format or ontology, says the service is up. While marked, the client skips
    the call and returns no answer; the first call after `cooldown` seconds tries again
    and either clears the mark or sets it anew.
    """

    def __init__(self, cooldown: float, clock: Callable[[], float] = time.monotonic):
        self.cooldown = cooldown
        self.clock = clock
        self._down_until = 0.0

    def is_down(self) -> bool:
        return self.clock() < self._down_until

    def mark_down(self) -> None:
        self._down_until = self.clock() + self.cooldown

    def mark_up(self) -> None:
        self._down_until = 0.0


#: process-wide, like the compatibility cache: get_client builds a client per request,
#: and an outage seen by one request holds for the next. Created on first use, so the
#: settings are read then and not at import.
_outage: OutageMarker | None = None


def _shared_outage() -> OutageMarker:
    global _outage
    if _outage is None:
        _outage = OutageMarker(get_settings().format_service_outage_cooldown)
    return _outage


#: one HTTP client per process. Creating one builds an SSL context and loads the CA
#: certificates even for a plain http:// URL - ~230 ms for the first in a process, ~20 ms
#: for each after - and a client per call also loses keep-alive. Opened when a worker
#: starts, so no request pays for it, and closed on shutdown (main.lifespan).
_http: httpx.AsyncClient | None = None


def _shared_http() -> httpx.AsyncClient:
    global _http
    if _http is None:
        with record("ffs-client"):
            _http = httpx.AsyncClient(
                timeout=get_settings().format_service_timeout,
                # below uvicorn's 5 s keep-alive, so the format service never closes a
                # connection we are about to reuse - that would count as an outage
                limits=httpx.Limits(keepalive_expiry=2.0),
            )
    return _http


def open_shared_http() -> None:
    _shared_http()


async def close_shared_http() -> None:
    global _http
    if _http is not None:
        await _http.aclose()
        _http = None


class FormatServiceClient:
    """HTTP client for the SOS File Format Service (sos-file-format-service).

    Lookups are best-effort: a format label is display metadata, so an unreachable
    service or an ontology it can't load must never block creating a component - every
    failure is logged and surfaces as a missing label instead. Once the service is
    unreachable, the OutageMarker answers for it without asking until its cooldown is over.
    """

    def __init__(
        self,
        base_url: str,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
        outage: OutageMarker | None = None,
        http: httpx.AsyncClient | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # injectable for tests (httpx.MockTransport)
        self.transport = transport
        # a client of its own never skips a call (cooldown 0); get_client passes the shared one
        self.outage = outage or OutageMarker(cooldown=0)
        # get_client passes the shared one; without it, each call gets a client of its own
        self.http = http

    @staticmethod
    def get_client() -> "FormatServiceClient":
        settings = get_settings()
        return FormatServiceClient(
            settings.format_service_url,
            settings.format_service_timeout,
            outage=_shared_outage(),
            http=_shared_http(),
        )

    async def get_format_label(self, format_identifier: str, schema_url: str) -> str | None:
        async with self._session() as client:
            return await self._fetch_label(client, format_identifier, schema_url)

    async def resolve_labels(self, identifiers: set[str], schema_url: str) -> dict[str, str | None]:
        async with self._session() as client:
            return {
                identifier: await self._fetch_label(client, identifier, schema_url)
                for identifier in sorted(identifiers)
            }

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[httpx.AsyncClient]:
        """The shared client, left open - or one for this call alone, closed after it."""
        if self.http is not None:
            yield self.http
            return
        with record("ffs-client"):
            client = httpx.AsyncClient(timeout=self.timeout, transport=self.transport)
        async with client:
            yield client

    async def _post(self, client: httpx.AsyncClient, path: str, body: dict) -> dict:
        """POST `body` and return the JSON answer - or raise, without a request at all while
        the service is marked down. Every call goes through here, so each one feeds the mark."""
        if self.outage.is_down():
            raise httpx.ConnectError("format service marked down after an earlier failure")
        try:
            with record("ffs"):
                response = await client.post(f"{self.base_url}{path}", json=body)
        except httpx.TransportError:
            self.outage.mark_down()
            raise
        self.outage.mark_up()
        _forward_timing(response)
        response.raise_for_status()
        return response.json()

    async def _fetch_label(self, client: httpx.AsyncClient, format_identifier: str, schema_url: str) -> str | None:
        try:
            request = FormatInfoRequest(format_identifier=format_identifier, ontology_schema_url=schema_url)
            label = (await self._post(client, "/format-info", request.model_dump())).get("label")
        except (httpx.HTTPError, ValueError) as err:
            logger.warning("Could not resolve format label for %s (schema %s): %s", format_identifier, schema_url, err)
            return None
        return label if isinstance(label, str) else None

    async def check_compatibility(self, expected_format: str, actual_format: str, ontology_url: str) -> bool | None:
        """Whether `actual_format` (an output's) satisfies `expected_format` (an input's) -
        i.e. is it the same class, or a subclass/equivalent of it, in the ontology.
        None when the service couldn't answer."""
        try:
            request = CompatibilityRequest(
                expected_format=expected_format, actual_format=actual_format, ontology_schema_url=ontology_url
            )
            async with self._session() as client:
                compatible = (await self._post(client, "/compatibility", request.model_dump())).get("compatible")
        except (httpx.HTTPError, ValueError) as err:
            logger.warning(
                "Could not check compatibility %s -> %s (schema %s): %s",
                actual_format,
                expected_format,
                ontology_url,
                err,
            )
            return None
        return compatible if isinstance(compatible, bool) else None


def _forward_timing(response: httpx.Response) -> None:
    """Adds the steps the format service reports in its own Server-Timing header to the
    current request's timing, prefixed `ffs-` - so one header shows both sides."""
    if (timing := current_timing.get()) is None:
        return
    for entry in response.headers.get("server-timing", "").split(","):
        name, _, params = entry.strip().partition(";")
        for param in params.split(";"):
            key, _, value = param.strip().partition("=")
            if name and key == "dur":
                try:
                    timing.add(f"ffs-{name}", float(value))
                except ValueError:
                    pass
