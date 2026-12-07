"""Scheduler for the single-process app (PLAN.md section 8, "Sleep and wake").

Design choices:
  * Every TICK_SECONDS (30) the loop compares the wall clock with the next due time, so a PC that slept
    notices at the first tick after waking: it sees one overdue run, runs once, and does not replay the
    runs it missed.
  * The next run is due one interval after the previous run STARTED (not finished), so the rhythm stays at
    15 minutes however long a cycle takes. A cycle that overruns its slot makes the due tick find it still
    running: that tick is skipped and logged, and the slot moves forward.
  * The first cycle runs at startup.
"""
from __future__ import annotations

import asyncio
import logging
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

    # -- state for the dashboard

    @property
    def next_run_at(self) -> datetime | None:
        return self._next_run_at

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def request_run_now(self) -> bool:
        """Ask for a cycle as soon as possible. False if one is already running (nothing is queued)."""
        if self.is_running:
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
