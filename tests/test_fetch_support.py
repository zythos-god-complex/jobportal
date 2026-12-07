"""Shared helpers for fetch tests: virtual clock and a scripted MockTransport. No real waiting, no network."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from jobportal.fetch.client import PoliteFetcher


class VirtualTime:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


Handler = Callable[[httpx.Request], httpx.Response]

OPEN_ROBOTS = "User-agent: *\nDisallow:\n"


class Site:
    """Records every request (with virtual time) and answers via per-path handlers; robots.txt defaults to open."""

    def __init__(self, vt: VirtualTime, robots: str | int | None = OPEN_ROBOTS) -> None:
        self.vt = vt
        self.robots = robots
        self.handler: Handler = lambda req: httpx.Response(200, json={"ok": True})
        self.log: list[tuple[float, httpx.Request]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.log.append((self.vt.now, request))
        if request.url.path == "/robots.txt":
            if isinstance(self.robots, int):
                return httpx.Response(self.robots)
            return httpx.Response(200, text=self.robots or "")
        return self.handler(request)

    def times(self, host: str | None = None, path: str | None = None) -> list[float]:
        return [t for t, r in self.log if (host is None or r.url.host == host) and (path is None or r.url.path == path)]

    def paths(self) -> list[str]:
        return [r.url.path for _, r in self.log]


def make_fetcher(site: Site, vt: VirtualTime, **kw: Any) -> PoliteFetcher:
    kw.setdefault("rand", lambda: 0.0)
    return PoliteFetcher(
        "JobPortalLocal/1.0 (test)",
        transport=httpx.MockTransport(site),
        clock=vt.clock,
        sleep=vt.sleep,
        **kw,
    )
