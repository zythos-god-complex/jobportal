import asyncio
import json
from datetime import UTC
from pathlib import Path

import httpx
import pytest
from test_fetch_support import Site, VirtualTime, make_fetcher

from jobportal.errors import (
    BlockedError,
    NetworkError,
    RateLimitedError,
    RobotsDisallowedError,
    ServerError,
)

FIXTURE = Path(__file__).parent / "fixtures" / "fetch" / "workday_challenge_429.html"


@pytest.fixture
def vt() -> VirtualTime:
    return VirtualTime()


@pytest.fixture
def site(vt) -> Site:
    return Site(vt)


# ---- spacing ---------------------------------------------------------------------------------------------------

async def test_default_spacing_one_second(site, vt):
    async with make_fetcher(site, vt) as f:
        for _ in range(3):
            await f.get("https://example.com/api")
    t = site.times(path="/api")
    assert [round(b - a, 6) for a, b in zip(t, t[1:])] == [1.0, 1.0]


async def test_jitter_bounds(site, vt):
    rolls = iter([0.0, 1.0, 0.5, 0.0, 1.0, 0.5, 0.0])
    async with make_fetcher(site, vt, rand=lambda: next(rolls)) as f:
        for _ in range(6):
            await f.get("https://example.com/api")
    t = site.times(path="/api")
    gaps = [b - a for a, b in zip(t, t[1:])]
    assert all(1.0 - 1e-9 <= g <= 1.3 + 1e-9 for g in gaps)
    assert max(gaps) > min(gaps)


@pytest.mark.parametrize(
    "host,gap", [("api.lever.co", 1.0), ("boards-api.greenhouse.io", 1 / 3), ("api.ashbyhq.com", 0.5), ("other.example", 1.0)]
)
async def test_host_profile_spacing(site, vt, host, gap):
    async with make_fetcher(site, vt) as f:
        for _ in range(3):
            await f.get(f"https://{host}/x")
    t = site.times(host=host, path="/x")
    assert [round(b - a, 6) for a, b in zip(t, t[1:])] == [round(gap, 6)] * 2


async def test_hosts_do_not_delay_each_other(site, vt):
    async with make_fetcher(site, vt) as f:
        await asyncio.gather(f.get("https://a.example/x"), f.get("https://b.example/x"))
    # only the first request to each host (its robots.txt) is spaced from the second, never across hosts
    assert site.times(host="a.example", path="/x")[0] - site.times(host="a.example", path="/robots.txt")[0] == 1.0
    assert site.times(host="b.example", path="/x")[0] - site.times(host="b.example", path="/robots.txt")[0] == 1.0


async def test_robots_crawl_delay_larger_than_profile(vt):
    site = Site(vt, robots="User-agent: *\nCrawl-delay: 4\n")
    async with make_fetcher(site, vt) as f:
        await f.get("https://api.lever.co/x")
        await f.get("https://api.lever.co/x")
    t = site.times(path="/x")
    assert t[1] - t[0] == 4.0


async def test_robots_crawl_delay_larger_than_fast_profile(vt):
    site = Site(vt, robots="User-agent: *\nCrawl-delay: 1\n")
    async with make_fetcher(site, vt) as f:
        await f.get("https://boards-api.greenhouse.io/x")
        await f.get("https://boards-api.greenhouse.io/x")
    t = site.times(path="/x")
    assert t[1] - t[0] == pytest.approx(1.0)


# ---- concurrency -------------------------------------------------------------------------------------------------

async def test_global_concurrency_cap(vt):
    site = Site(vt)
    active = peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        for _ in range(5):
            await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, json={})

    f = make_fetcher(site, vt, max_concurrency=3)
    f._client._transport = httpx.MockTransport(lambda r: site(r) if r.url.path == "/robots.txt" else handler(r))
    async with f:
        await asyncio.gather(*(f.get(f"https://h{i}.example/x") for i in range(10)))
    assert peak == 3


async def test_per_host_serialisation(vt):
    site = Site(vt)
    active = peak = 0

    async def handler(request):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        for _ in range(5):
            await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200, json={})

    f = make_fetcher(site, vt)
    f._client._transport = httpx.MockTransport(lambda r: site(r) if r.url.path == "/robots.txt" else handler(r))
    async with f:
        results = await asyncio.gather(*(f.get("https://same.example/x") for _ in range(5)))
    assert peak == 1 and all(r.status == 200 for r in results)


# ---- robots ------------------------------------------------------------------------------------------------------

async def test_disallow_raises_and_makes_no_request(vt):
    site = Site(vt, robots="User-agent: *\nDisallow: /private\n")
    async with make_fetcher(site, vt) as f:
        with pytest.raises(RobotsDisallowedError):
            await f.get("https://example.com/private/jobs")
        assert (await f.get("https://example.com/public")).status == 200
    assert "/private/jobs" not in site.paths()


async def test_disallow_considers_query_string(vt):
    site = Site(vt, robots="User-agent: *\nDisallow: /*?q=\n")
    async with make_fetcher(site, vt) as f:
        with pytest.raises(RobotsDisallowedError):
            await f.get("https://example.com/api", params={"q": "x"})
        await f.get("https://example.com/api")


@pytest.mark.parametrize("status", [401, 403, 404, 410])
async def test_robots_4xx_means_unrestricted(vt, status):
    site = Site(vt, robots=status)
    async with make_fetcher(site, vt) as f:
        assert (await f.get("https://example.com/private")).status == 200


@pytest.mark.parametrize("status", [500, 503])
async def test_robots_5xx_disallows_then_recovers(vt, status):
    site = Site(vt, robots=status)
    async with make_fetcher(site, vt) as f:
        with pytest.raises(RobotsDisallowedError, match="unavailable"):
            await f.get("https://example.com/x")
        before = len(site.log)
        with pytest.raises(RobotsDisallowedError):
            await f.get("https://example.com/x")
        assert len(site.log) == before  # not re-fetched inside the short retry window
        vt.now += 61
        site.robots = "User-agent: *\nDisallow:\n"
        assert (await f.get("https://example.com/x")).status == 200


async def test_robots_network_error_disallows(vt):
    site = Site(vt)

    def boom(request):
        raise httpx.ConnectError("down")

    f = make_fetcher(site, vt)
    f._client._transport = httpx.MockTransport(boom)
    async with f:
        with pytest.raises(RobotsDisallowedError):
            await f.get("https://example.com/x")


async def test_robots_cached_24h(site, vt):
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/a")
        vt.now += 24 * 3600 - 10
        await f.get("https://example.com/b")
        assert site.paths().count("/robots.txt") == 1
        vt.now += 11
        await f.get("https://example.com/c")
        assert site.paths().count("/robots.txt") == 2


async def test_robots_cached_per_origin(site, vt):
    async with make_fetcher(site, vt) as f:
        await f.get("https://a.example/x")
        await f.get("https://b.example/x")
    assert site.paths().count("/robots.txt") == 2


async def test_concurrent_first_requests_fetch_robots_once(site, vt):
    async with make_fetcher(site, vt) as f:
        await asyncio.gather(*(f.get("https://example.com/x") for _ in range(4)))
    assert site.paths().count("/robots.txt") == 1


async def test_robots_same_origin_redirect_followed(vt):
    site = Site(vt)

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(301, headers={"location": "/real-robots.txt"})
        if request.url.path == "/real-robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /no\n")
        return httpx.Response(200, json={})

    f = make_fetcher(site, vt)
    f._client._transport = httpx.MockTransport(handler)
    async with f:
        with pytest.raises(RobotsDisallowedError):
            await f.get("https://example.com/no")


async def test_ai_use_allowed(vt):
    site = Site(vt, robots="User-agent: *\nContent-Signal: ai-input=no\n")
    async with make_fetcher(site, vt) as f:
        assert await f.ai_use_allowed("https://example.com/x") is False
    site2 = Site(vt, robots="User-agent: *\nContent-Signal: ai-input=yes\n")
    async with make_fetcher(site2, vt) as f:
        assert await f.ai_use_allowed("https://example.com/x") is True
    site3 = Site(vt, robots=404)
    async with make_fetcher(site3, vt) as f:
        assert await f.ai_use_allowed("https://example.com/x") is True


# ---- request shape -----------------------------------------------------------------------------------------------

async def test_conditional_headers_and_304(site, vt):
    site.handler = lambda r: httpx.Response(304, headers={"etag": '"abc"'})
    async with make_fetcher(site, vt) as f:
        resp = await f.get("https://example.com/list", etag='"abc"', last_modified="Wed, 01 Jan 2025 00:00:00 GMT")
        stats = f.stats()
    req = site.log[-1][1]
    assert req.headers["if-none-match"] == '"abc"'
    assert req.headers["if-modified-since"] == "Wed, 01 Jan 2025 00:00:00 GMT"
    assert resp.status == 304 and resp.not_modified
    assert stats["not_modified"] == 1


async def test_no_conditional_headers_by_default(site, vt):
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/list")
    req = site.log[-1][1]
    assert "if-none-match" not in req.headers and "if-modified-since" not in req.headers


async def test_compression_and_user_agent_headers(site, vt):
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/x", expect_json=True)
    req = site.log[-1][1]
    assert req.headers["accept-encoding"] == "gzip, deflate, br"
    assert req.headers["user-agent"] == "JobPortalLocal/1.0 (test)"
    assert req.headers["accept"] == "application/json"


async def test_gzip_body_decoded(site, vt):
    import gzip

    body = gzip.compress(json.dumps({"jobs": [1]}).encode())
    site.handler = lambda r: httpx.Response(200, content=body, headers={"content-encoding": "gzip", "content-type": "application/json"})
    async with make_fetcher(site, vt) as f:
        resp = await f.get("https://example.com/x", expect_json=True)
    assert resp.json() == {"jobs": [1]}


async def test_post_json_and_params(site, vt):
    async with make_fetcher(site, vt) as f:
        await f.post("https://example.com/search", json={"q": 1}, params={"page": "2"}, headers={"X-A": "b"})
    req = site.log[-1][1]
    assert req.method == "POST" and req.url.query == b"page=2"
    assert json.loads(req.read()) == {"q": 1}
    assert req.headers["x-a"] == "b"


async def test_no_cookies_persisted(site, vt):
    site.handler = lambda r: httpx.Response(200, json={}, headers={"set-cookie": "sid=1; Path=/"})
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/a")
        await f.get("https://example.com/b")
    assert all("cookie" not in r.headers for _, r in site.log)


async def test_404_passthrough(site, vt):
    site.handler = lambda r: httpx.Response(404, text="nope")
    async with make_fetcher(site, vt) as f:
        resp = await f.get("https://example.com/missing", expect_json=True)
    assert resp.status == 404
    assert site.paths().count("/missing") == 1


# ---- retries -----------------------------------------------------------------------------------------------------

async def test_429_retry_after_seconds_then_success(site, vt):
    answers = iter([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200, json={"ok": 1})])
    site.handler = lambda r: next(answers)
    async with make_fetcher(site, vt) as f:
        resp = await f.get("https://example.com/x")
    t = site.times(path="/x")
    assert resp.status == 200 and t[1] - t[0] == 7.0


async def test_retry_after_http_date(site, vt):
    from datetime import datetime, timedelta
    from email.utils import format_datetime

    when = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    answers = iter([httpx.Response(503, headers={"retry-after": when}), httpx.Response(200, json={})])
    site.handler = lambda r: next(answers)
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/x")
    t = site.times(path="/x")
    assert 28 <= t[1] - t[0] <= 31


async def test_retry_after_capped_at_120(site, vt):
    answers = iter([httpx.Response(429, headers={"retry-after": "9999"}), httpx.Response(200, json={})])
    site.handler = lambda r: next(answers)
    async with make_fetcher(site, vt) as f:
        await f.get("https://example.com/x")
    t = site.times(path="/x")
    assert t[1] - t[0] == 120.0


async def test_429_backoff_sequence_then_rate_limited_error(site, vt):
    site.handler = lambda r: httpx.Response(429, json={})
    async with make_fetcher(site, vt) as f:
        with pytest.raises(RateLimitedError) as ei:
            await f.get("https://example.com/x")
    t = site.times(path="/x")
    assert len(t) == 4
    assert [b - a for a, b in zip(t, t[1:])] == [2.0, 8.0, 30.0]
    assert ei.value.status == 429


async def test_rate_limited_error_carries_retry_after(site, vt):
    site.handler = lambda r: httpx.Response(429, headers={"retry-after": "5"})
    async with make_fetcher(site, vt) as f:
        with pytest.raises(RateLimitedError) as ei:
            await f.get("https://example.com/x")
    assert ei.value.retry_after == 5.0


async def test_5xx_then_success(site, vt):
    answers = iter([httpx.Response(502), httpx.Response(500), httpx.Response(200, json={"ok": 1})])
    site.handler = lambda r: next(answers)
    async with make_fetcher(site, vt) as f:
        resp = await f.get("https://example.com/x")
        assert f.stats()["retries"] == 2
    t = site.times(path="/x")
    assert resp.status == 200 and [b - a for a, b in zip(t, t[1:])] == [2.0, 8.0]


async def test_persistent_5xx_raises_server_error(site, vt):
    site.handler = lambda r: httpx.Response(503, text="down")
    async with make_fetcher(site, vt) as f:
        with pytest.raises(ServerError) as ei:
            await f.get("https://example.com/x")
    assert ei.value.status == 503 and len(site.times(path="/x")) == 4


async def test_429_halves_host_rate_for_an_hour(site, vt):
    answers = iter([httpx.Response(429, headers={"retry-after": "0"})])
    site.handler = lambda r: next(answers, httpx.Response(200, json={}))
    async with make_fetcher(site, vt) as f:
        await f.get("https://boards-api.greenhouse.io/x")
        await f.get("https://boards-api.greenhouse.io/x")
        await f.get("https://boards-api.greenhouse.io/x")
        t = site.times(path="/x")
        assert t[2] - t[1] == pytest.approx(2 / 3)
        vt.now += 3601
        await f.get("https://boards-api.greenhouse.io/x")
        await f.get("https://boards-api.greenhouse.io/x")
    t = site.times(path="/x")
    assert t[-1] - t[-2] == pytest.approx(1 / 3)


async def test_429_slowdown_is_per_host(site, vt):
    answers = iter([httpx.Response(429, headers={"retry-after": "0"})])
    site.handler = lambda r: next(answers, httpx.Response(200, json={})) if r.url.host == "slow.example" else httpx.Response(200, json={})
    async with make_fetcher(site, vt) as f:
        await f.get("https://slow.example/x")
        await f.get("https://fast.example/x")
        await f.get("https://fast.example/x")
    t = site.times(host="fast.example", path="/x")
    assert t[1] - t[0] == 1.0


# ---- network errors ----------------------------------------------------------------------------------------------

async def test_network_error_one_retry_then_raises(site, vt):
    calls = 0

    def handler(request):
        nonlocal calls
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        calls += 1
        raise httpx.ConnectTimeout("slow")

    f = make_fetcher(site, vt)
    f._client._transport = httpx.MockTransport(handler)
    async with f:
        with pytest.raises(NetworkError):
            await f.get("https://example.com/x")
        assert f.stats()["errors"] == 2
    assert calls == 2


async def test_network_error_then_success(vt):
    site = Site(vt)
    state = {"n": 0}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ReadError("reset")
        return httpx.Response(200, json={})

    f = make_fetcher(site, vt)
    f._client._transport = httpx.MockTransport(handler)
    async with f:
        assert (await f.get("https://example.com/x")).status == 200


# ---- blocks ------------------------------------------------------------------------------------------------------

async def test_workday_challenge_blocks_without_retry(site, vt):
    body = FIXTURE.read_bytes()
    site.handler = lambda r: httpx.Response(429, content=body, headers={"content-type": "text/html", "cf-mitigated": "challenge"})
    async with make_fetcher(site, vt) as f:
        with pytest.raises(BlockedError) as ei:
            await f.post("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/ext/jobs", json={}, expect_json=True)
    assert not isinstance(ei.value, RateLimitedError)
    assert ei.value.status == 429
    assert len(site.times(path="/wday/cxs/acme/ext/jobs")) == 1
    assert vt.sleeps.count(2.0) == 0


async def test_challenge_body_without_header_also_blocks(site, vt):
    site.handler = lambda r: httpx.Response(429, content=FIXTURE.read_bytes(), headers={"content-type": "text/html"})
    async with make_fetcher(site, vt) as f:
        with pytest.raises(BlockedError):
            await f.get("https://example.com/x")
    assert len(site.times(path="/x")) == 1


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_status_blocks_no_retry(site, vt, status):
    site.handler = lambda r: httpx.Response(status, text="no")
    async with make_fetcher(site, vt) as f:
        with pytest.raises(BlockedError) as ei:
            await f.get("https://example.com/x")
    assert ei.value.status == status and len(site.times(path="/x")) == 1


async def test_expect_json_with_html_blocks(site, vt):
    site.handler = lambda r: httpx.Response(200, text="<html>login</html>", headers={"content-type": "text/html"})
    async with make_fetcher(site, vt) as f:
        with pytest.raises(BlockedError, match="HTML"):
            await f.get("https://example.com/x", expect_json=True)
        assert (await f.get("https://example.com/x")).status == 200


# ---- stats and lifecycle -----------------------------------------------------------------------------------------

async def test_stats_counters(site, vt):
    site.handler = lambda r: httpx.Response(200, content=b"12345")
    async with make_fetcher(site, vt) as f:
        await f.get("https://a.example/x")
        await f.get("https://a.example/y")
        await f.get("https://b.example/x")
        s = f.stats()
    assert s["requests"] == 5  # 3 pages + 2 robots.txt
    assert s["bytes"] >= 15
    assert s["hosts"]["a.example"]["requests"] == 3
    assert s["hosts"]["b.example"]["requests"] == 2


async def test_aclose_closes_client(site, vt):
    f = make_fetcher(site, vt)
    await f.aclose()
    assert f._client.is_closed
