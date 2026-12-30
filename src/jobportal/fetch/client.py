"""PoliteFetcher: the real Fetcher. robots.txt, per-host lanes, concurrency cap, retries, block detection."""
from __future__ import annotations

import asyncio
import http.cookiejar
import random
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..errors import (
    BlockedError,
    FetchError,
    NetworkError,
    RateLimitedError,
    RobotsDisallowedError,
    ServerError,
)
from .challenge import detect_block
from .limiter import HostLimiter, HostProfile
from .robots import (
    MAX_ROBOTS_BYTES,
    ROBOTS_RETRY_SECONDS,
    ROBOTS_TTL_SECONDS,
    RobotsRules,
    parse_robots,
)
from .types import HttpResponse

DEFAULT_USER_AGENT = "JobPortalLocal/1.0 (personal single-user job reader; checks every 15 min)"
BACKOFF_SECONDS = (2.0, 8.0, 30.0)
MAX_WAIT_SECONDS = 120.0  # cap for one Retry-After or Crawl-delay wait
MAX_ROBOTS_REDIRECTS = 5
MAX_REDIRECTS = 4
MAX_RETRY_WAIT_SECONDS = 30.0      # a Retry-After longer than this is not waited for: the request fails fast instead
EXCHANGE_TIMEOUT_SECONDS = 60.0    # hard cap for one HTTP exchange (waiting for a global slot + connect + whole body)
REQUEST_TOTAL_TIMEOUT_SECONDS = 100.0   # hard cap for one request() including redirects, retries and backoff
ROBOTS_LOAD_TIMEOUT_SECONDS = 90.0      # hard cap for waiting on / loading one origin's robots.txt

# Redirects to hosts or paths that look like a login / SSO / authentication service are never followed.
_AUTH_HOST_TOKENS = frozenset({
    "idmsac", "idmsa", "login", "logins", "signin", "sso", "auth", "accounts", "oauth", "oauth2", "idp", "adfs", "okta",
})
_AUTH_PATH_TOKENS = frozenset({
    "login", "signin", "sign-in", "log-in", "sso", "auth", "oauth", "oauth2", "authorize", "saml", "saml2", "adfs", "idp",
})


def looks_like_auth_url(url: str) -> bool:
    """True when the URL's host or path looks like a login / authentication / SSO page."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return True
    host_tokens = {t for label in (parts.hostname or "").lower().split(".") for t in (label, *label.split("-"))}
    if host_tokens & _AUTH_HOST_TOKENS:
        return True
    segments = {seg.lower() for seg in parts.path.split("/") if seg}
    return bool(segments & _AUTH_PATH_TOKENS)


class LoginRedirectError(BlockedError):
    """A redirect led to an authentication / login host or path. Not followed; the page needs a login."""


def parse_retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (delta-seconds or HTTP date); None if absent or unparseable."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


class _UndecodableError(NetworkError):
    """The body does not match its Content-Encoding header (seen on a Taleo host). Asked for again uncompressed."""


class _RobotsEntry:
    """Cached robots.txt outcome for one origin. rules=None means the fetch failed (treated as disallow)."""

    def __init__(self, rules: RobotsRules | None, expires_at: float, failure: str = "") -> None:
        self.rules, self.expires_at, self.failure = rules, expires_at, failure


class _NoCookies(http.cookiejar.DefaultCookiePolicy):
    def set_ok(self, cookie: http.cookiejar.Cookie, request: Any) -> bool:
        return False

    def return_ok(self, cookie: http.cookiejar.Cookie, request: Any) -> bool:
        return False


class PoliteFetcher:
    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        *,
        max_concurrency: int = 16,
        profiles: Mapping[str, HostProfile] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rand: Callable[[], float] = random.random,
        timeout: float = 30.0,
    ) -> None:
        self.user_agent = user_agent
        self._clock = clock
        self._limiter = HostLimiter(clock=clock, sleep=sleep, rand=rand, profiles=profiles)
        self._sem = asyncio.Semaphore(max_concurrency)
        self._transport, self._http_timeout, self._max_concurrency = transport, timeout, max_concurrency
        self._client = self._new_client()
        self._retired: list[httpx.AsyncClient] = []   # replaced clients, closed later (kept referenced meanwhile)
        self._reset_tasks: set[asyncio.Task[None]] = set()
        self._robots: dict[str, _RobotsEntry] = {}
        self._robots_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._totals = {"requests": 0, "not_modified": 0, "bytes": 0, "retries": 0, "errors": 0}
        self._hosts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"requests": 0, "not_modified": 0, "bytes": 0, "rate_limited": 0, "errors": 0}
        )

    def _new_client(self) -> httpx.AsyncClient:
        client = httpx.AsyncClient(
            transport=self._transport,
            timeout=self._http_timeout,
            follow_redirects=False,
            headers={"User-Agent": self.user_agent, "Accept-Encoding": "gzip, deflate, br"},
            limits=httpx.Limits(max_connections=self._max_concurrency * 4,
                                max_keepalive_connections=self._max_concurrency * 2, keepalive_expiry=15.0),
        )
        client.cookies.jar.set_policy(_NoCookies())
        return client

    def _reset_client(self, stale: httpx.AsyncClient) -> None:
        """Swap in a fresh HTTP client when `stale` is wedged (its connection pool lost slots to cancelled requests,
        which shows up as PoolTimeout for every later request). The old client is closed after in-flight requests
        have had time to finish. No-op if somebody else already replaced it."""
        if self._client is not stale:
            return
        self._client = self._new_client()
        self._retired.append(stale)

        async def _close_later() -> None:
            await asyncio.sleep(EXCHANGE_TIMEOUT_SECONDS + 5)
            if stale in self._retired:
                self._retired.remove(stale)
                await stale.aclose()

        task = asyncio.get_running_loop().create_task(_close_later())
        self._reset_tasks.add(task)
        task.add_done_callback(self._reset_tasks.discard)

    async def __aenter__(self) -> PoliteFetcher:
        return self

    async def __aexit__(self, et: type[BaseException] | None, ev: BaseException | None, tb: TracebackType | None) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        for task in list(self._reset_tasks):
            task.cancel()
        clients, self._retired = [self._client, *self._retired], []
        for client in clients:
            await client.aclose()

    def stats(self) -> dict[str, Any]:
        """Counters for the run record. requests includes robots.txt fetches; bytes is decoded body size."""
        return {**self._totals, "hosts": {h: dict(s) for h, s in self._hosts.items()}}

    # ---- public API -------------------------------------------------------------------------------------------

    def busy_for(self, host: str) -> float:
        """Seconds until a request to this host (or its provider's shared lane) could start."""
        return self._limiter.busy_for(host)

    async def get(self, url: str, **kw: Any) -> HttpResponse:
        return await self.request("GET", url, **kw)

    async def post(self, url: str, **kw: Any) -> HttpResponse:
        return await self.request("POST", url, **kw)

    async def ai_use_allowed(self, url: str) -> bool:
        """False when the host's robots.txt says ai-input=no (or robots.txt is currently unavailable)."""
        rules = await self._rules_for(url)
        return rules is not None and rules.ai_input_allowed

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
    ) -> HttpResponse:
        try:
            async with asyncio.timeout(REQUEST_TOTAL_TIMEOUT_SECONDS):
                return await self._request(method, url, params=params, json=json, headers=headers, etag=etag,
                                           last_modified=last_modified, expect_json=expect_json)
        except TimeoutError:
            self._totals["errors"] += 1
            raise NetworkError(f"request timed out after {REQUEST_TOTAL_TIMEOUT_SECONDS:.0f}s", url=url) from None

    async def _request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None,
        json: Any | None,
        headers: dict[str, str] | None,
        etag: str | None,
        last_modified: str | None,
        expect_json: bool,
    ) -> HttpResponse:
        full_url = str(httpx.URL(url, params=params))
        await self._check_robots(full_url)
        host = urlsplit(url).hostname or ""
        send_headers = self._request_headers(headers, etag, last_modified, expect_json)
        backoffs = iter(BACKOFF_SECONDS)
        hops = 0
        visited = {full_url}
        while True:
            resp = await self._send(method, url, params=params, json=json, headers=send_headers)
            reason = detect_block(resp.status, resp.headers, resp.content, expect_json=expect_json)
            if reason:
                if resp.status == 429:      # "too many requests" served as a challenge page: slow down for the others
                    self._limiter.penalize(host)
                    self._hosts[host]["rate_limited"] += 1
                raise BlockedError(reason, url=url, status=resp.status)
            target = self._redirect_target(method, url, resp)
            if target is not None:
                hops += 1
                if hops > MAX_REDIRECTS:
                    raise ServerError(f"too many redirects (> {MAX_REDIRECTS})", url=url, status=resp.status)
                if looks_like_auth_url(target):
                    raise LoginRedirectError(
                        f"careers page requires login (redirected to {urlsplit(target).netloc}{urlsplit(target).path})",
                        url=url, status=resp.status)
                if target in visited:
                    raise ServerError("redirect loop", url=url, status=resp.status)
                visited.add(target)
                if resp.status in (301, 302, 303) and method not in ("GET", "HEAD"):
                    method, json = "GET", None
                url, params = target, None
                await self._check_robots(url)  # every hop obeys robots.txt and uses its own host lane
                host = urlsplit(url).hostname or ""
                continue
            if resp.status != 429 and resp.status < 500:
                return resp
            retry_after = parse_retry_after(resp.headers.get("retry-after"))
            if resp.status == 429:
                self._limiter.penalize(host)
                self._hosts[host]["rate_limited"] += 1
            if retry_after is not None and retry_after > MAX_RETRY_WAIT_SECONDS:
                # The host asked for a longer pause than we are willing to wait: do not hit it again in-process.
                self._raise_exhausted(resp, url, retry_after)
            delay = next(backoffs, None)
            if delay is None:
                self._raise_exhausted(resp, url, retry_after)
            self._totals["retries"] += 1
            self._limiter.defer(host, min(retry_after if retry_after is not None else delay, MAX_RETRY_WAIT_SECONDS))

    # ---- internals --------------------------------------------------------------------------------------------

    @staticmethod
    def _redirect_target(method: str, url: str, resp: HttpResponse) -> str | None:
        """Absolute http(s) URL to follow, or None. 307/308 only for GET/HEAD (a body cannot be replayed safely)."""
        location = resp.headers.get("location")
        if resp.status not in (301, 302, 303, 307, 308) or not location:
            return None
        if resp.status in (307, 308) and method not in ("GET", "HEAD"):
            return None
        try:
            target = httpx.URL(url).join(location)
        except httpx.InvalidURL:
            return None
        if target.scheme not in ("http", "https"):
            return None
        if httpx.URL(url).scheme == "https" and target.scheme == "http":
            return None  # never downgrade
        return str(target.copy_with(fragment=None))

    @staticmethod
    def _raise_exhausted(resp: HttpResponse, url: str, retry_after: float | None) -> None:
        if resp.status == 429:
            raise RateLimitedError("HTTP 429 persisted after backoff", retry_after=retry_after, url=url, status=429)
        raise ServerError(f"HTTP {resp.status} persisted after backoff", url=url, status=resp.status)

    @staticmethod
    def _request_headers(
        extra: dict[str, str] | None, etag: str | None, last_modified: str | None, expect_json: bool
    ) -> dict[str, str]:
        out = {"Accept": "application/json" if expect_json else "*/*"}
        if etag:
            out["If-None-Match"] = etag
        if last_modified:
            out["If-Modified-Since"] = last_modified
        out.update(extra or {})
        return out

    async def _send(self, method: str, url: str, **kw: Any) -> HttpResponse:
        """One politeness-controlled HTTP exchange; a single quick retry on connection trouble."""
        try:
            return await self._send_once(method, url, **kw)
        except _UndecodableError:
            kw["headers"] = {**(kw.get("headers") or {}), "Accept-Encoding": "identity"}
            return await self._send_once(method, url, **kw)
        except NetworkError:
            return await self._send_once(method, url, **kw)

    async def _send_once(self, method: str, url: str, **kw: Any) -> HttpResponse:
        host = urlsplit(url).hostname or ""
        stats = self._hosts[host]
        # The host's lane is taken first (bounded wait, no global slot held while waiting for it); the global slot
        # is held only for the exchange itself, which has a hard total timeout.
        async with self._limiter.lane(host):
            try:
                client = self._client
                async with asyncio.timeout(EXCHANGE_TIMEOUT_SECONDS):
                    async with self._sem:
                        self._totals["requests"] += 1
                        stats["requests"] += 1
                        r = await client.request(method, url, **kw)
            except httpx.HTTPError as exc:
                self._totals["errors"] += 1
                stats["errors"] += 1
                if isinstance(exc, httpx.PoolTimeout):
                    self._reset_client(client)
                kind = _UndecodableError if isinstance(exc, httpx.DecodingError) else NetworkError
                raise kind(f"{type(exc).__name__}: {exc}", url=url) from exc
            except TimeoutError:
                self._totals["errors"] += 1
                stats["errors"] += 1
                self._reset_client(client)   # a request cancelled mid-flight can leave a pool slot behind
                raise NetworkError(f"exchange timed out after {EXCHANGE_TIMEOUT_SECONDS:.0f}s", url=url) from None
        resp = HttpResponse(r.status_code, str(r.url), {k.lower(): v for k, v in r.headers.items()}, r.content)
        self._totals["bytes"] += len(resp.content)
        stats["bytes"] += len(resp.content)
        if resp.not_modified:
            self._totals["not_modified"] += 1
            stats["not_modified"] += 1
        return resp

    async def _check_robots(self, url: str) -> None:
        rules = await self._rules_for(url)
        if rules is None:
            entry = self._robots[self._origin(url)]
            raise RobotsDisallowedError(f"robots.txt unavailable ({entry.failure}); treated as disallowed", url=url)
        parts = urlsplit(url)
        if not rules.allowed(parts.path + (f"?{parts.query}" if parts.query else "")):
            raise RobotsDisallowedError("robots.txt disallows this URL", url=url)

    @staticmethod
    def _origin(url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"

    async def _rules_for(self, url: str) -> RobotsRules | None:
        """Cached rules for the URL's origin; None while robots.txt is erroring."""
        origin = self._origin(url)
        entry = self._robots.get(origin)
        if entry is not None and self._clock() < entry.expires_at:
            return entry.rules
        try:
            # one loader per origin; everybody else waits (bounded) for its result instead of loading again
            async with asyncio.timeout(ROBOTS_LOAD_TIMEOUT_SECONDS):
                async with self._robots_locks[origin]:
                    entry = self._robots.get(origin)
                    if entry is None or self._clock() >= entry.expires_at:
                        entry = await self._load_robots(origin)
                        self._robots[origin] = entry
                    return entry.rules
        except TimeoutError:
            entry = self._robots.get(origin)
            if entry is None or self._clock() >= entry.expires_at:
                entry = _RobotsEntry(None, self._clock() + ROBOTS_RETRY_SECONDS, "robots.txt load timed out")
                self._robots[origin] = entry
            return entry.rules

    async def _load_robots(self, origin: str) -> _RobotsEntry:
        host = urlsplit(origin).hostname or ""
        url = f"{origin}/robots.txt"
        retry_at = self._clock() + ROBOTS_RETRY_SECONDS
        try:
            for _ in range(MAX_ROBOTS_REDIRECTS + 1):
                resp = await self._send("GET", url, headers={"Accept": "text/plain"})
                location = resp.headers.get("location")
                if not (300 <= resp.status < 400 and location):
                    break
                nxt = httpx.URL(url).join(location)
                if looks_like_auth_url(str(nxt)):
                    return _RobotsEntry(None, retry_at, "redirected to a login/authentication URL")
                if nxt.scheme not in ("http", "https") or (nxt.scheme == "http" and httpx.URL(url).scheme == "https"):
                    return _RobotsEntry(None, retry_at, "redirected to an insecure or unsupported URL")
                url = str(nxt)  # RFC 9309 2.3.1.2: cross-host redirects are followed; the rules apply to this origin
            else:
                return _RobotsEntry(None, retry_at, "too many redirects")
        except FetchError as exc:   # network trouble, host busy / cooling down, rate limited
            return _RobotsEntry(None, retry_at, exc.reason)
        if resp.status == 429:
            self._limiter.penalize(host)
        if resp.status == 429 or resp.status >= 500 or 300 <= resp.status < 400:
            return _RobotsEntry(None, retry_at, f"HTTP {resp.status}")
        if resp.status >= 400:
            return _RobotsEntry(RobotsRules(), self._clock() + ROBOTS_TTL_SECONDS)
        rules = parse_robots(resp.content[:MAX_ROBOTS_BYTES].decode("utf-8", errors="replace"), self.user_agent)
        if rules.crawl_delay:
            self._limiter.set_crawl_delay(host, min(rules.crawl_delay, MAX_WAIT_SECONDS))
        return _RobotsEntry(rules, self._clock() + ROBOTS_TTL_SECONDS)
