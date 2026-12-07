"""HTTP abstraction. Adapters depend ONLY on this protocol so tests can inject saved responses."""
from __future__ import annotations

import json as _json
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class HttpResponse:
    status: int
    url: str
    headers: dict[str, str] = field(default_factory=dict)   # lower-cased keys
    content: bytes = b""

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return _json.loads(self.content)

    @property
    def etag(self) -> str | None:
        return self.headers.get("etag")

    @property
    def last_modified(self) -> str | None:
        return self.headers.get("last-modified")

    @property
    def not_modified(self) -> bool:
        return self.status == 304


class Fetcher(Protocol):
    """Polite HTTP client. Implementations enforce robots.txt, per-host rate limits, concurrency caps,
    retry/backoff on 429/5xx, gzip, and conditional requests.

    Contract:
      * 200..299 and 304 return an HttpResponse.
      * 401/403/challenge/CAPTCHA/robots-disallowed raise errors.BlockedError (RobotsDisallowedError for robots).
      * 404 returns the HttpResponse (status 404) - adapters decide what that means.
      * 429/5xx are retried inside the fetcher; if they persist raise RateLimitedError / ServerError.
      * Connection problems raise NetworkError.
      * expect_json=True makes an HTML/challenge body raise BlockedError instead of returning it.
    """

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        headers: dict[str, str] | None = None,
        etag: str | None = None,
        last_modified: str | None = None,
        expect_json: bool = False,
        allow_ai_use: bool = True,
    ) -> HttpResponse: ...

    async def get(self, url: str, **kw: Any) -> HttpResponse: ...

    async def post(self, url: str, **kw: Any) -> HttpResponse: ...
