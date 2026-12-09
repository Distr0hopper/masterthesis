import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.infrastructure.timing import ServerTiming, current_timing


class ServerTimingMiddleware:
    """Adds a ``Server-Timing`` header to every HTTP response: the steps recorded while
    handling it (e.g. ``ffs``, the calls to the format service) and ``total``, the time
    until the response starts. Pure ASGI, so the context variable reaches the endpoint."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        timing = ServerTiming()
        token = current_timing.set(timing)
        started = time.perf_counter()

        async def send_with_timing(message: Message) -> None:
            if message["type"] == "http.response.start":
                timing.add("total", (time.perf_counter() - started) * 1000)
                headers = list(message.get("headers", []))
                headers.append((b"server-timing", timing.header().encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            current_timing.reset(token)
