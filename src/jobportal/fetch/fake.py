"""FakeFetcher for tests: serves saved responses, records calls. No network."""
from __future__ import annotations

import json as _json
from pathlib import Path
from typing import Any, Callable

from ..errors import BlockedError
from .types import HttpResponse


class FakeFetcher:
    """routes: list of (method, url_substring, responder). responder is an HttpResponse, a Path to a fixture file
    (served as 200), a dict/list (served as JSON 200), or a callable(method, url, kwargs) -> HttpResponse.
    First matching route wins. Unmatched requests raise AssertionError (tests must not silently hit anything)."""

    def __init__(self, routes: list[tuple[str, str, Any]] | None = None):
        self.routes = list(routes or [])
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def add(self, method: str, url_part: str, responder: Any) -> "FakeFetcher":
        self.routes.append((method.upper(), url_part, responder))
        return self

    async def request(self, method: str, url: str, **kw: Any) -> HttpResponse:
        method = method.upper()
        self.calls.append((method, url, kw))
        for m, part, resp in self.routes:
            if m in (method, "*") and part in url:
                return self._build(resp, method, url, kw)
        raise AssertionError(f"FakeFetcher: no route for {method} {url}")

    def _build(self, resp: Any, method: str, url: str, kw: dict[str, Any]) -> HttpResponse:
        if callable(resp) and not isinstance(resp, (HttpResponse, Path)):
            resp = resp(method, url, kw)
        if isinstance(resp, HttpResponse):
            if kw.get("expect_json") and resp.status < 400 and resp.content.lstrip()[:1] == b"<":
                raise BlockedError("HTML returned where JSON was expected", url=url, status=resp.status)
            if resp.status in (401, 403):
                raise BlockedError(f"HTTP {resp.status}", url=url, status=resp.status)
            return resp
        if isinstance(resp, Path):
            return HttpResponse(200, url, {"content-type": "application/json" if resp.suffix == ".json" else "text/html"}, resp.read_bytes())
        return HttpResponse(200, url, {"content-type": "application/json"}, _json.dumps(resp).encode())

    async def get(self, url: str, **kw: Any) -> HttpResponse:
        return await self.request("GET", url, **kw)

    async def post(self, url: str, **kw: Any) -> HttpResponse:
        return await self.request("POST", url, **kw)
