"""Durations of the steps of one request, for its ``Server-Timing`` response header.

The middleware (app.api.util.server_timing) opens a ServerTiming per request; code below it
records steps with ``record(name)`` without knowing about the request. Outside a request
(jobs, tests without the middleware) recording is a no-op.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar


class ServerTiming:
    """Named durations in milliseconds; a step recorded more than once adds up."""

    def __init__(self) -> None:
        self.durations: dict[str, float] = {}

    def add(self, name: str, ms: float) -> None:
        self.durations[name] = self.durations.get(name, 0.0) + ms

    def header(self) -> str:
        """The header value, e.g. ``ffs;dur=4.2, total;dur=31.0``."""
        return ", ".join(f"{name};dur={ms:.1f}" for name, ms in self.durations.items())


current_timing: ContextVar[ServerTiming | None] = ContextVar("current_timing", default=None)


@contextmanager
def record(name: str) -> Iterator[None]:
    """Adds the duration of the block to the current request's timing as `name`."""
    started = time.perf_counter()
    try:
        yield
    finally:
        if (timing := current_timing.get()) is not None:
            timing.add(name, (time.perf_counter() - started) * 1000)
