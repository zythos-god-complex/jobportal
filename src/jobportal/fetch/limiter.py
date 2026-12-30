"""Per-host lanes: one request at a time, minimum spacing with jitter, slow-down after 429."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass

from ..errors import RateLimitedError

# Longest a caller may wait for a host's turn (spacing + queue). Longer means: fail fast, never park a worker.
MAX_LANE_WAIT_SECONDS = 45.0
DEFAULT_INTERVAL = 1.0
JITTER = 0.3
SLOWDOWN_SECONDS = 3600.0
SHARED_PAUSE_SECONDS = 300.0   # a shared lane stands still this long after "too many requests" from any of its hosts
BUSY_TEXT = "busy or cooling down"   # in every HostBusyError reason; company_check recognises a pause by it


@dataclass(frozen=True)
class HostProfile:
    min_interval: float  # seconds between request starts


DEFAULT_PROFILES: dict[str, HostProfile] = {
    "api.lever.co": HostProfile(1.0),                 # robots.txt: Crawl-delay 1
    "boards-api.greenhouse.io": HostProfile(1 / 3),   # up to 3 req/s
    "api.ashbyhq.com": HostProfile(1 / 2),            # up to 2 req/s
    "myworkdayjobs.com": HostProfile(3.0),            # every Workday tenant together (see SHARED_LANES)
    "myworkdaysite.com": HostProfile(3.0),
}

# Providers whose tenants each have a host of their own (acme.wd5.myworkdayjobs.com) but sit behind one front
# door that counts a visitor's requests across all of them. Their hosts share ONE lane and one pace. Seen in
# practice: with a lane per tenant, fifty tenants at one request a second each drew "too many requests"
# challenges from Workday until most tenants were refused; with one lane at one request a second 31 of 74 were
# still refused in a day. Hence 3 seconds, and a pause of the whole lane when one of them asks for less.
SHARED_LANES: tuple[str, ...] = ("myworkdayjobs.com", "myworkdaysite.com")


def lane_key(host: str) -> str:
    """The lane a host belongs to: its provider's shared lane, else the host itself."""
    for suffix in SHARED_LANES:
        if host == suffix or host.endswith("." + suffix):
            return suffix
    return host


class HostBusyError(RateLimitedError):
    """The host's lane is booked further ahead than we are willing to wait (cooling down, Retry-After, crawl delay)."""


class _Lane:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()   # held only while a request to this host is in flight, never while sleeping
        self.next_at = 0.0
        self.crawl_delay = 0.0
        self.slow_until = 0.0
        self.paused_until = 0.0


class HostLimiter:
    def __init__(
        self,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]],
        rand: Callable[[], float],
        profiles: Mapping[str, HostProfile] | None = None,
        max_wait: float = MAX_LANE_WAIT_SECONDS,
    ) -> None:
        self._clock, self._sleep, self._rand = clock, sleep, rand
        self._max_wait = max_wait
        self._profiles = dict(DEFAULT_PROFILES if profiles is None else profiles)
        self._lanes: dict[str, _Lane] = {}

    def _lane(self, host: str) -> _Lane:
        return self._lanes.setdefault(lane_key(host), _Lane())

    def interval(self, host: str) -> float:
        """Current minimum gap for the host (or for its provider's shared lane), before jitter."""
        lane = self._lane(host)
        base = self._profiles.get(lane_key(host), HostProfile(DEFAULT_INTERVAL)).min_interval
        gap = max(base, lane.crawl_delay)
        return gap * 2 if self._clock() < lane.slow_until else gap

    @asynccontextmanager
    async def lane(self, host: str) -> AsyncIterator[None]:
        """Hold the host's lane for one request. The start slot is reserved without holding any lock (so sleeping on
        spacing never blocks anybody), and every wait is bounded by max_wait: a host booked further ahead than that
        raises HostBusyError at once. Releases the lane on cancellation."""
        lane = self._lane(host)
        now = self._clock()
        slot = max(lane.next_at, now)
        wait = slot - now
        if wait > self._max_wait:
            raise HostBusyError(f"host {host} {BUSY_TEXT} for another {wait:.0f}s", retry_after=wait)
        lane.next_at = slot + self.interval(host) * (1 + JITTER * self._rand())
        if wait > 0:
            await self._sleep(wait)
        try:
            async with asyncio.timeout(self._max_wait):
                await lane.lock.acquire()
        except TimeoutError:
            raise HostBusyError(f"host {host} {BUSY_TEXT}: lane taken for more than {self._max_wait:.0f}s") from None
        try:
            left = lane.paused_until - self._clock()
            if left > 0:      # the lane was paused while this request waited its turn
                raise HostBusyError(f"host {host} {BUSY_TEXT} for another {left:.0f}s", retry_after=left)
            yield
        finally:
            lane.lock.release()

    def busy_for(self, host: str) -> float:
        """Seconds until a request to this host could start: what is booked ahead, or the rest of a pause."""
        lane, now = self._lane(host), self._clock()
        return max(lane.next_at, lane.paused_until, now) - now

    def set_crawl_delay(self, host: str, seconds: float) -> None:
        self._lane(host).crawl_delay = seconds

    def penalize(self, host: str) -> None:
        """Halve the host's rate for an hour (call after a 429). A lane shared by many companies also stands still
        for a few minutes: whoever is next in it would only draw the same answer."""
        lane, now = self._lane(host), self._clock()
        lane.slow_until = now + SLOWDOWN_SECONDS
        if lane_key(host) in SHARED_LANES:
            lane.paused_until = now + SHARED_PAUSE_SECONDS
            lane.next_at = max(lane.next_at, lane.paused_until)

    def defer(self, host: str, seconds: float) -> None:
        """Do not start another request to this host for at least `seconds`."""
        lane = self._lane(host)
        lane.next_at = max(lane.next_at, self._clock() + seconds)
