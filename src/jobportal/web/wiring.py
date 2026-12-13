"""Builds the dashboard's Deps from the running application (AppRuntime, Scheduler, event loop).

Threading rules this module enforces for the web layer:
  * Sync dependencies are run by the web layer in worker threads (web.deps.call_maybe_async). Nothing here
    touches an asyncio object from such a thread: the scheduler is asked through Scheduler.request_run_now,
    which hands the request to its own loop with call_soon_threadsafe, and coroutines that belong to the
    scheduler's loop (the AI chain) are run there with run_coroutine_threadsafe.
  * Filter settings are persisted by exactly one function, pipeline.cycle.apply_settings_change. The web route
    never writes them itself.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from typing import Any, TypeVar

from jobportal.pipeline.cycle import AppRuntime, apply_settings_change
from jobportal.pipeline.scheduler import Scheduler
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.store import Repository
from jobportal.web.deps import ConfigInfo, Deps

log = logging.getLogger(__name__)

T = TypeVar("T")


async def run_on_loop(loop: asyncio.AbstractEventLoop, make: Callable[[], Awaitable[T]]) -> T:
    """Await make() on `loop`, from whichever loop (or thread) the caller is on."""
    try:
        running: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        return await make()

    async def _wrapper() -> T:
        return await make()

    return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(_wrapper(), loop))


def build_deps(runtime: AppRuntime, scheduler: Scheduler, loop: asyncio.AbstractEventLoop) -> Deps:
    """`loop` is the event loop that runs the scheduler and the AI worker."""
    cfg = runtime.config
    worker = runtime.ai_worker

    def scheduler_status() -> dict[str, Any]:
        return scheduler.status()

    def request_run_now() -> dict[str, Any]:
        return {"started": scheduler.request_run_now()}

    def apply_settings(repo: Repository, settings: FilterSettings) -> dict[str, Any]:
        """Persist, re-check stored jobs, and start a cycle when role changes or newly shown jobs need one.
        Runs in a worker thread."""
        result = apply_settings_change(repo, settings)
        if result.needs_run:
            # queue_if_running: a cycle already in progress loaded the old settings, so run again right after it.
            scheduler.request_run_now(queue_if_running=True)
        return {**asdict(result), "run_requested": result.needs_run}

    async def ai_chain_status() -> list[dict[str, Any]]:
        return worker.chain.status() if worker is not None else []

    async def retest_ai_entry(entry_key: str) -> dict[str, Any]:
        if worker is None:
            raise KeyError(entry_key)
        return await run_on_loop(loop, lambda: worker.chain.retest(entry_key))

    zytheq = runtime.zytheq

    def zytheq_status() -> dict[str, Any]:
        if zytheq is None:
            return {"enabled": False, "problem": runtime.zytheq_problem, "paused": False}
        return zytheq.status()

    async def zytheq_candidates(force: bool) -> list[dict[str, str]]:
        return await run_on_loop(loop, lambda: zytheq.candidates(force))

    def zytheq_wake() -> None:
        loop.call_soon_threadsafe(zytheq.wake)       # called from a worker thread

    return Deps(
        repo=runtime.repo,
        config=ConfigInfo(companies_csv=cfg.companies_csv, ai_chain_yaml=cfg.ai_chain_path,
                          app_yaml=cfg.root / "config" / "app.yaml"),
        scheduler_status=scheduler_status,
        request_run_now=request_run_now,
        ai_chain_status=ai_chain_status,
        apply_settings_change=apply_settings,
        retest_ai_entry=retest_ai_entry if worker is not None else None,
        zytheq_status=zytheq_status,
        zytheq_candidates=zytheq_candidates if zytheq is not None else None,
        zytheq_wake=zytheq_wake if zytheq is not None else None,
        logos_dir=cfg.db_path.parent / "logos",      # pictures already fetched stay visible when fetching is off
    )
