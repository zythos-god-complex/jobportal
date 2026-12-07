"""Scheduler for the single-process app (PLAN.md section 8, "Sleep and wake").

Design choices:
  * Every TICK_SECONDS (30) the loop compares the wall clock with the next due time, so a PC that slept
    notices at the first tick after waking: it sees one overdue run, runs once, and does not replay the
    runs it missed.
  * The next run is due one interval after the previous run STARTED (not finished), so the rhythm stays at
    15 minutes however long a cycle takes. A cycle that overruns its slot makes the due tick find it still
    running: that tick is skipped and logged, and the slot moves forward.
  * The first cycle runs at startup.
  * request_run_now() may be called from any thread (the web layer's sync handlers run in worker threads):
    from another thread it hands the request to the scheduler's event loop with call_soon_threadsafe and never
    touches the asyncio.Event itself.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from jobportal.store import utcnow

log = logging.getLogger(__name__)

TICK_SECONDS = 30.0


class Scheduler:
    def __init__(
        self,
        cycle: Callable[[], Awaitable[Any]],
        interval: timedelta = timedelta(minutes=15),
        *,
        clock: Callable[[], datetime] = utcnow,
        tick_seconds: float = TICK_SECONDS,
    ) -> None:
        self._cycle = cycle
        self._interval = interval
        self._clock = clock
        self._tick = tick_seconds
        self._next_run_at: datetime | None = None
        self._task: asyncio.Task[Any] | None = None       # the cycle currently running
        self._loop_task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._run_now = False
        self._loop: asyncio.AbstractEventLoop | None = None     # set by run(): the loop that owns _wake
        self._loop_thread: int | None = None

    # -- state for the dashboard

    @property
    def next_run_at(self) -> datetime | None:
        return self._next_run_at

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def status(self) -> dict[str, Any]:
        """What the Health page shows: {"is_running": bool, "next_run_at": ISO string or None, "interval_minutes"}."""
        nxt = self._next_run_at
        return {"is_running": self.is_running, "next_run_at": nxt.isoformat() if nxt else None,
                "interval_minutes": round(self._interval.total_seconds() / 60, 1)}

    def request_run_now(self, *, queue_if_running: bool = False) -> bool:
        """Ask for a cycle as soon as possible. Thread-safe.

        Normally nothing is queued when a cycle is already running and False is returned. With
        queue_if_running=True the request is kept and a cycle starts right after the running one (used after a
        settings change, whose re-screen the running cycle may have missed). From a thread other than the
        scheduler's loop the request is handed over with call_soon_threadsafe; the return value is then the
        best guess at the time of the call (True = the request was handed over)."""
        loop = self._loop
        if loop is None or threading.get_ident() == self._loop_thread:
            return self._request(queue_if_running)
        if loop.is_closed():
            return False
        if self.is_running and not queue_if_running:
            return False
        try:
            loop.call_soon_threadsafe(self._request, queue_if_running)
        except RuntimeError:           # loop closed between the check and the call
            return False
        return True

    def _request(self, queue_if_running: bool) -> bool:
        """Runs on the scheduler's loop (or before it exists)."""
        if self.is_running and not queue_if_running:
            return False
        self._run_now = True
        self._wake.set()
        return True

    # -- lifecycle

    def start(self) -> asyncio.Task[None]:
        """Run the loop as a background task of the current event loop."""
        self._loop_task = asyncio.create_task(self.run(), name="scheduler")
        return self._loop_task

    async def stop(self, timeout: float = 20.0) -> None:
        """Stop the loop. A cycle in progress gets `timeout` seconds to finish, then it is cancelled."""
        self._stop.set()
        self._wake.set()
        if self._loop_task is not None:
            await asyncio.gather(self._loop_task, return_exceptions=True)
        if self._task is not None and not self._task.done():
            _, pending = await asyncio.wait({self._task}, timeout=timeout)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def run(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._loop_thread = threading.get_ident()
        self._next_run_at = self._clock()          # first cycle at startup
        while not self._stop.is_set():
            self._step(self._clock())
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), self._tick)
            except TimeoutError:
                pass

    # -- one tick (separate so it can be driven directly)

    def _step(self, now: datetime) -> None:
        if self._next_run_at is None:
            self._next_run_at = now
        if self._next_run_at - now > 2 * self._interval:
            log.warning("clock moved backwards; rescheduling the next run")
            self._next_run_at = now + self._interval
        due = now >= self._next_run_at
        if not (due or self._run_now):
            return
        if self.is_running:
            if due:
                log.warning("scheduled run skipped: the previous run is still in progress")
                while self._next_run_at <= now:
                    self._next_run_at += self._interval
            return                                   # a run-now request waits for the next tick
        self._run_now = False
        self._next_run_at = now + self._interval     # one interval after this run STARTED
        self._task = asyncio.create_task(self._guarded(), name="fetch-cycle")

    async def _guarded(self) -> None:
        try:
            await self._cycle()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("fetch cycle raised")
